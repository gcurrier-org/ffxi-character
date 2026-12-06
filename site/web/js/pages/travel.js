// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, callout, card, badge, srcLine, na } from "../ui.js";
import { loadRef, fetchJSON } from "../lib/data.js";
import { normalizeState } from "../lib/state.js";
import { registeredTravel, registeredMaws, registeredWaypoints } from "../lib/joins.js";
import { findRoutes, buildGraph, INTERFACE_VERSION, provenAccessZones, ACCESS_PROVEN_LABEL, LEVEL_BASED_NOTE, MOUNT_ALLOWED_LABEL, MOUNT_OBSERVED_LABEL, UNCHECKED_REQUIREMENT_LABEL } from "../routing/engine.js";
import { fmtTime, age } from "../lib/format.js";
import { dataTable } from "../table.js";
import { makeTabs, mountTabs } from "../tabs.js";

const TOGGLES = [
  ["useHomePoints", "Use Home Points", true, "Home Point teleports stay in the main results (gil fares included)."],
  ["useSurvivalGuides", "Use Survival Guides", true, "Pays the gil fare, never Tabs, unless a currency toggle allows it."],
  ["unityAccolades", "Unity Accolades", false, "Off: Unity warps appear only under Paid shortcuts."],
  ["waypointCurrency", "Waypoint currency", false, "Off: Kinetic Unit / Bayld warps appear only under Paid shortcuts."],
  ["gilFares", "Gil fares", false, "Outposts, Explorer Moogle and other gil fares (not HP/SG). Off: Paid shortcuts only."],
  ["airshipFerry", "Airship / ferry", false, "Airships, ferries, Manaclipper, Silver Sea. Off: Paid shortcuts only."],
  ["preferMount", "Prefer mount", true, "Ride where mounts are allowed."],
  ["allowUnverified", "Allow unverified", false, "Include routes that depend on things not captured yet."],
];

const STATE_KEYS = ["status", "travel", "spells", "key_items", "currencies", "equipment", "missions", "quests"];

initPage("travel", async ({ main, data, char, onUpdate }) => {
  let [status, travel, spells, kis, cur, equip, missions, quests] = await Promise.all(STATE_KEYS.map((k) => data.section(k)));
  let bags = await Promise.all(data.entries("bag.").map((e) => data.section(e.key)));
  let zones = null;
  try { zones = await loadRef("zones"); } catch (e) { main.append(callout("warn", "This install is incomplete.", "Re-extract the release zip into the site folder so the reference files are present.")); }
  // Route Navigator's travel datasets: read-only, listed by ref/travel/_manifest.json (kept separate from ref/index.json)
  const ds = {};
  const loaded = [], failed = [];
  let tman = null;
  try { tman = await fetchJSON("/ref/travel/_manifest.json"); } catch (e) { /* not provided yet */ }
  await Promise.all((tman?.datasets || []).map(async (d) => {
    const key = String(d.file || "").replace(/\.json$/, "");
    if (!/^[a-z_]+$/.test(key)) return;
    try { ds[key] = await fetchJSON(`/ref/travel/${d.file}`); loaded.push(key); } catch (e) { failed.push(key); }
  }));
  const catHp = ds.catalog_hp || null, catSg = ds.catalog_sg || null;
  const graph = buildGraph(ds);
  const makeState = () => normalizeState({ status: status.data, travel: travel.data, spells: spells.data, keyItems: kis.data, currencies: cur.data, bags: bags.map((b) => b.data).filter(Boolean), equipment: equip.data,
    missions: missions.data, quests: quests.data, missionsStatus: missions.entry?.status, questsStatus: quests.entry?.status, catalogWp: ds.catalog_wp });
  let state = makeState();

  if (graph.warnings.length) { console.warn("travel data warnings", graph.warnings); main.append(callout("warn", `${graph.warnings.length} travel record(s) ignored.`, graph.warnings.slice(0, 5).join(" · "))); }
  if (failed.length) main.append(callout("warn", "Some travel files could not be read.", failed.join(", ")));
  if (!graph.hasRouting) main.append(callout("info", "Route planning is waiting for travel data.",
    "Zone connections, teleports, airships and the rest come from Route Navigator's datasets, which are not built yet. Until then this page lists your registered Home Points and Survival Guides. Nothing here is invented."));

  // ---- planner shell
  const zn = new Map((zones?.records || []).map((z) => [z.id, z.en]));
  for (const n of graph.nodes.values()) if (typeof n.id === "string") zn.set(n.id, `${zn.get(n.zoneId) || "zone " + n.zoneId} — ${n.label}`);
  const zoneOpts = (zones?.records || []).filter((z) => z.id > 0 && z.id !== 280).sort((a, b) => a.en.localeCompare(b.en));
  const sel = (id, label, def) => el("label", {}, label, el("select", { id }, el("option", { value: "", text: "— choose —" }),
    zoneOpts.map((z) => el("option", { value: String(z.id), selected: z.id === def ? true : null, text: z.en }))));
  const fromSel = sel("route-from", "From", state.zoneId);
  const toSel = sel("route-to", "To", null);
  const toggles = {};
  const ttab = el("table", { class: "data toggle-table" }, el("tbody", {}, TOGGLES.map(([k, label, def, help]) => {
    const cb = el("input", { type: "checkbox", id: `t-${k}`, checked: def ? true : null });
    toggles[k] = cb;
    return el("tr", {}, el("td", {}, cb), el("td", {}, el("label", { for: `t-${k}`, text: label })), el("td", { class: "small", text: help }));
  })));
  const go = el("button", { type: "button", class: "btn primary", id: "route-go", text: "Find routes" });
  const out = el("div", { class: "route-out", id: "route-out" });
  const zoneHint = el("p", { class: "small route-zone-hint" });
  const hint = () => { zoneHint.textContent = state.zoneId == null ? "Current zone not captured yet, so From has no default." : ""; zoneHint.hidden = state.zoneId != null; };
  hint();
  const routeNote = el("p", { class: "small route-refresh-note", role: "status", "aria-live": "polite", hidden: true });
  const routeBody = el("div", { class: "grid cols-2" },
    card("Plan a trip", el("span", { class: "src", text: `engine interface v${INTERFACE_VERSION}` }),
      el("div", { class: "toolbar" }, fromSel, toSel, go),
      zoneHint, routeNote,
      out),
    card("Options", null, ttab, el("p", { class: "small", text: "Never routed: the Jugner Forest [S] Cavernous Maw and Mog Garden. The Auction House is never a step." })));

  // the last trip asked for: a data refresh works it out again with the new data (same From, To and options) and redraws it only if it changed
  let lastRun = null;
  const fromBox = fromSel.querySelector("select");
  let fromTouched = false;   // From still shows the current zone it was given (not your own pick)
  fromBox.addEventListener("change", (e) => { if (e.isTrusted) fromTouched = true; });
  go.addEventListener("click", () => {
    const options = Object.fromEntries(Object.entries(toggles).map(([k, cb]) => [k, cb.checked]));
    const ask = { from: num(fromBox.value), to: num(toSel.querySelector("select").value), options };
    const res = findRoutes(graph, state, ask);
    lastRun = { ask, sig: JSON.stringify(res) };
    routeNote.hidden = true;
    out.replaceChildren(renderResult(res, zn));
  });

  // ---- the other tabs: built from the current data; a data refresh builds them again and redraws only the ones that changed
  const info = () => {
  const reg = registeredTravel(travel.data, catHp, catSg, zones);
  const wpJoin = registeredWaypoints(travel.data?.waypoints, ds.catalog_wp, zones);
  const wpBody = el("div");
  if (!wpJoin.rows) {
    wpBody.append(el("p", { class: "empty", text: "Open a Waypoint list in game to capture." }));
  } else {
    const filter = el("input", { type: "search", placeholder: "Filter waypoints…", "aria-label": "Filter waypoints" });
    const onlyMissing = el("input", { type: "checkbox", id: "miss-wp" });
    const cols = [
      { key: "label", label: "Location" },
      { key: "zoneName", label: "Zone" },
      { key: "registered", label: "Learned", sort: (r) => (r.registered ? 0 : 1), render: (r) => (r.alwaysAvailable ? badge("always available", "ok") : r.registered ? badge("yes", "ok") : badge("not yet", "warn")) },
      { key: "id", label: "Id", render: (r) => el("span", { class: "mono", text: Number.isInteger(r.lsbOffset) ? `offset ${r.lsbOffset}` : r.id }) },
    ];
    const t = dataTable(cols, wpJoin.rows, { initialSort: { key: "zoneName", dir: 1 } });
    filter.addEventListener("input", () => t.setFilter(filter.value));
    onlyMissing.addEventListener("change", () => t.setRows(onlyMissing.checked ? wpJoin.rows.filter((r) => !r.registered) : wpJoin.rows));
    wpBody.append(el("p", { class: "small", text: "Learned = the Waypoint menu offset is in travel.json registeredOffsets, joined to catalog_wp by lsbOffset (not the wp: id number). Auction House offsets 4 and 20 are ignored. An offset not listed is not learned, once the menu has been captured. Lower Jeuno has no offset and is always available." }),
      card("Waypoints", el("span", {}, badge(`${wpJoin.registered} of ${wpJoin.total}`, "gold"), " ", srcLine("travel.json registeredOffsets", wpJoin.capturedAt)),
        el("div", { class: "toolbar" }, filter, el("label", { for: "miss-wp" }, onlyMissing, "Only not learned")), t,
        wpJoin.enigmatic.length ? el("p", { class: "small", text: `Enigmatic devices captured (not used as routes): ${wpJoin.enigmatic.map((r) => r.label || `offset ${r.lsbOffset}`).join(", ")}.` }) : null,
        wpJoin.orphans.length ? el("p", { class: "small", text: `Learned offsets with no catalog row: ${wpJoin.orphans.join(", ")}.` }) : null,
        (wpJoin.manual.add.length || wpJoin.manual.remove.length) ? el("p", { class: "small", text: `Manual overrides — added: ${wpJoin.manual.add.join(", ") || "none"}; removed: ${wpJoin.manual.remove.join(", ") || "none"}.` }) : null));
  }

  const proven = provenAccessZones(graph, state);
  const proofZones = new Set();
  for (const n of graph.nodes.values()) {
    if (n.entryRequires && n.zoneId != null) proofZones.add(n.zoneId);
  }
  const regBody = { hp: el("div"), sg: el("div") };
  const proofNote = () => el("p", { class: "small", text: "A registered Home Point or Survival Guide in a zone counts as proof of entry for that zone's access requirement." });
  for (const [k, title, b] of [["hp", "Home Points", reg.hp], ["sg", "Survival Guides", reg.sg]]) {
    if (!b.rows) { regBody[k].append(card(title, badge(b.status, "mute"), el("p", { class: "empty", text: b.status === "not_received" ? "Not captured yet (open the menu in game, then //ci update)." : "Not available." }))); continue; }
    const filter = el("input", { type: "search", placeholder: `Filter ${title.toLowerCase()}…`, "aria-label": `Filter ${title}` });
    const onlyMissing = el("input", { type: "checkbox", id: `miss-${k}` });
    const cols = [
      { key: "label", label: "Location" },
      { key: "zoneName", label: "Zone", render: (r) => el("span", {}, r.zoneName, r.registered && proven.has(r.zoneId) && proofZones.has(r.zoneId) ? [" ", badge(ACCESS_PROVEN_LABEL, "ok")] : null) },
      { key: "registered", label: "Registered", sort: (r) => (r.registered ? 0 : 1), render: (r) => (r.registered ? badge("yes", "ok") : badge("not yet", "warn")) },
      { key: "id", label: "Id", sort: (r) => (k === "hp" ? r.index : r.offset), render: (r) => el("span", { class: "mono", text: r.id }) },
    ];
    const t = dataTable(cols, b.rows, { initialSort: { key: "zoneName", dir: 1 } });
    filter.addEventListener("input", () => t.setFilter(filter.value));
    onlyMissing.addEventListener("change", () => t.setRows(onlyMissing.checked ? b.rows.filter((r) => !r.registered) : b.rows));
    regBody[k].append(proofNote(), card(title, el("span", {}, badge(`${b.registered} of ${b.total}`, "gold"), " ", srcLine("travel.json", b.capturedAt)),
      el("div", { class: "toolbar" }, filter, el("label", { for: `miss-${k}` }, onlyMissing, "Only not registered")), t,
      b.orphans?.length ? el("p", { class: "small", text: `Registered ids not in the catalog: ${b.orphans.join(", ")}` }) : null));
  }

  // ---- other captured blocks
  const tr = travel.data || {};
  const blk = (b) => (b ? (b.status === "ok" ? badge("captured", "ok") : badge(b.status || "missing", "mute")) : badge("missing", "mute"));
  const maws = state.maws ? [...state.maws].map((z) => zn.get(z) || `Unknown (id ${z})`).join(", ") : null;
  // ---- Cavernous Maws: travel.json maws block joined to catalog_maw
  const mawBody = el("div");
  const rm = registeredMaws(travel.data?.maws, ds.catalog_maw, zones);
  if (!rm.rows) {
    mawBody.append(card("Cavernous Maws", badge(rm.status, "mute"), el("p", { class: "empty", text: rm.status === "missing" && !travel.data ? "travel.json has not been captured yet." : rm.catalog ? "The maws block has not been captured yet (status not_received or missing). Not captured is not the same as none opened." : "Not available." })));
  } else {
    const stateCell = (r) => (r.state === "yes" ? badge("opened", "ok") : r.state === "excluded" ? badge("opened · never used in routes", "warn") : badge("unknown", "mute"));
    const pastTable = dataTable([
      { key: "zoneName", label: "Present-day zone" },
      { key: "pastName", label: "Past-side zone", render: (r) => r.pastName || "—" },
      { key: "state", label: "Opened", sort: (r) => r.rank, render: stateCell },
      { key: "id", label: "Id", render: (r) => el("span", { class: "mono", text: r.id }) },
    ], rm.pastRows, { initialSort: { key: "zoneName", dir: 1 }, empty: "No past-side maws in the catalog." });
    const abyssTable = dataTable([
      { key: "zoneName", label: "Abyssea zone" },
      { key: "fieldName", label: "Field zone", render: (r) => r.fieldName || "—" },
      { key: "state", label: "Opened", sort: (r) => r.rank, render: stateCell },
      { key: "id", label: "Id", render: (r) => el("span", { class: "mono", text: r.id }) },
    ], rm.abyssRows, { initialSort: { key: "zoneName", dir: 1 }, empty: "No Abyssea maws in the catalog." });
    const abyssNote = rm.abysseaCaptured
      ? el("p", { class: "small", text: "Opened = (abysseaOpenedIds ∪ manual.abysseaAdd) − manual.abysseaRemove, joined on maw:abyssea:<zone>. A maw not listed is unknown, not closed." })
      : el("p", { class: "small", text: rm.abysseaListed
        ? "abysseaOpenedIds is null, so every Abyssea maw is unknown (not closed)."
        : "abysseaOpenedIds has not been captured yet. Abyssea maws stay unknown, not closed." });
    const pastHead = el("span", {}, badge(`${rm.opened} opened`, "gold"), " ", srcLine(`travel.json openedZoneIds (${rm.source || "source unknown"})`, rm.capturedAt));
    const abyssHead = rm.abysseaCaptured
      ? el("span", {}, badge(`${rm.abysseaOpened} opened`, "gold"), " ", srcLine("travel.json abysseaOpenedIds", rm.capturedAt))
      : badge("not captured yet", "mute");
    mawBody.append(
      el("p", { class: "small", text: "Past-side (WotG) maws and Abyssea maws use separate id lists. The Jugner Forest [S] maw is listed but never used in routes." }),
      rm.source === "navrouter_import" ? el("p", { class: "small", text: "The past-side list came from the NavRouter import (Nav-Points.lua); where each entry came from is not recorded." }) : null,
      card("Past ↔ present", pastHead,
        el("p", { class: "small", text: "Opened = the maw's present-day zone id is in maws.openedZoneIds (plus manual.add, minus manual.remove). A maw not listed is unknown, not closed." }),
        pastTable,
        rm.orphans.length ? el("p", { class: "small", text: `Opened zone ids with no matching maw in the catalog: ${rm.orphans.map((z) => zn.get(z) || `zone ${z}`).join(", ")}.` }) : null,
        (rm.manual.add.length || rm.manual.remove.length) ? el("p", { class: "small", text: `Manual overrides — added: ${rm.manual.add.join(", ") || "none"}; removed: ${rm.manual.remove.join(", ") || "none"}.` }) : null),
      card("Abyssea", abyssHead, abyssNote, abyssTable,
        rm.abysseaOrphans.length ? el("p", { class: "small", text: `Opened Abyssea zone ids with no matching maw in the catalog: ${rm.abysseaOrphans.map((z) => zn.get(z) || `zone ${z}`).join(", ")}.` }) : null,
        (rm.manual.abysseaAdd.length || rm.manual.abysseaRemove.length) ? el("p", { class: "small", text: `Manual overrides — added: ${rm.manual.abysseaAdd.join(", ") || "none"}; removed: ${rm.manual.abysseaRemove.join(", ") || "none"}.` }) : null));
  }

  const otherBody = el("div");
  otherBody.append(card("Other travel data", srcLine("travel.json", travel.entry?.updatedAt),
    el("dl", { class: "kv" },
      el("dt", { text: "Home Point set" }), el("dd", {}, blk(tr.homePointSet), " ", tr.homePointSet?.zoneId != null ? zn.get(tr.homePointSet.zoneId) || `zone ${tr.homePointSet.zoneId}` : ""),
      el("dt", { text: "Cavernous Maws" }), el("dd", {}, blk(tr.maws), " ", maws ? `past-side open: ${maws} (others: unknown, not closed)` : "", Array.isArray(tr.maws?.abysseaOpenedIds) ? `; Abyssea open: ${(tr.maws.abysseaOpenedIds || []).length}` : " · Abyssea list not captured yet"),
      el("dt", { text: "Unity" }), el("dd", {}, blk(tr.unity)),
      el("dt", { text: "Visited zones" }), el("dd", {}, blk(tr.visitedZones)),
      el("dt", { text: "Travel datasets" }), el("dd", { text: loaded.length ? `${loaded.sort().join(", ")} (generated ${fmtTime(tman?.generatedAt)})` : "none yet (Route Navigator)" }))));
  const counts = {
    "home-points": reg.hp.rows ? `${reg.hp.registered}/${reg.hp.total}` : null,
    "survival-guides": reg.sg.rows ? `${reg.sg.registered}/${reg.sg.total}` : null,
    waypoints: wpJoin.rows ? `${wpJoin.registered}/${wpJoin.total}` : null,
    maws: rm.rows ? (rm.abysseaCaptured ? `${rm.opened}+${rm.abysseaOpened}` : `${rm.opened}`) : null,
  };
  const provenList = [...proven].sort();
  // what each tab is drawn from: same text after a refresh -> that tab is left exactly as it is
  const sigs = {
    "home-points": JSON.stringify([reg.hp, provenList]), "survival-guides": JSON.stringify([reg.sg, provenList]),
    waypoints: JSON.stringify(wpJoin), maws: JSON.stringify(rm), other: JSON.stringify([tr, maws, travel.entry?.updatedAt]),
  };
  const bodies = { "home-points": regBody.hp, "survival-guides": regBody.sg, waypoints: wpBody, maws: mawBody, other: otherBody };
  return { counts, sigs, bodies };
  };
  let I = info();

  const LABELS = { "home-points": "Home Points", "survival-guides": "Survival Guides", waypoints: "Waypoints", maws: "Maws", other: "Other travel data" };
  const strip = makeTabs({ page: "travel", charKey: char.key, label: "Travel sections", tabs: [
    { key: "route", label: "Route", build: () => routeBody },
    ...Object.keys(LABELS).map((k) => ({ key: k, label: LABELS[k], count: I.counts[k] ?? null, build: () => I.bodies[k] })),
  ] });
  mountTabs(main, strip);

  // Partial refresh. The Route tab is never rebuilt: your From, To and option ticks stay as they are (a drop-down you have open is
  // not touched). From follows your current zone only while it still shows the zone it was given. A trip you already worked out is
  // worked out again with the new data and redrawn only if the answer changed. The other tabs are redrawn only when what they
  // show changed; a hidden one is rebuilt when you open it.
  onUpdate(async ({ changed }) => {
    if (![...changed].some((k) => STATE_KEYS.includes(k) || k.startsWith("bag."))) return [];
    if ([...changed].some((k) => k.startsWith("bag.") && !bags.some((b) => b.entry?.key === k))) return false;   // a bag appeared: draw it all
    [status, travel, spells, kis, cur, equip, missions, quests] = await Promise.all(STATE_KEYS.map((k) => data.section(k)));
    bags = await Promise.all(data.entries("bag.").map((e) => data.section(e.key)));
    const oldZone = state.zoneId;
    state = makeState();
    const done = [];
    hint();
    if (!fromTouched && state.zoneId != null && state.zoneId !== oldZone && document.activeElement !== fromBox && fromBox.value === String(oldZone ?? "")) {
      fromBox.value = String(state.zoneId);
      done.push("route From (your current zone)");
    }
    if (lastRun) {
      const res = findRoutes(graph, state, lastRun.ask);
      const sig = JSON.stringify(res);
      if (sig !== lastRun.sig) {
        lastRun.sig = sig;
        const top = strip.panel.scrollTop;
        out.replaceChildren(renderResult(res, zn));
        strip.panel.scrollTop = top;
        const d = new Date();
        routeNote.textContent = `Routes worked out again with new character data (${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}).`;
        routeNote.hidden = false;
        done.push("routes");
      }
    }
    const next = info();
    for (const k of Object.keys(LABELS)) {
      if (next.sigs[k] === I.sigs[k]) continue;
      const how = strip.update(k, { build: () => next.bodies[k], count: next.counts[k] ?? undefined });
      done.push(how === "redrawn" ? LABELS[k] : `${LABELS[k]} (when opened)`);
    }
    I = next;
    return done;
  });
});

function num(v) { return v === "" ? null : /^\d+$/.test(v) ? Number(v) : v; }

const METHOD_LABEL = { walk: "walk", maw: "Cavernous Maw", hp_teleport: "Home Point", sg: "Survival Guide", waypoint: "Waypoint", proto_waypoint: "Proto-Waypoint",
  unity: "Unity warp", outpost: "outpost teleport", airship: "airship", ferry: "ferry", manaclipper: "Manaclipper", barge: "barge", npc: "NPC", cast: "spell", item: "item" };

const CURRENCY_LABEL = { valor_points: "Tabs", kinetic_units: "Kinetic Units", cruor: "Cruor", unity_accolades: "Unity Accolades", bayld: "Bayld", imperial_standing: "Imperial Standing" };

function paySummary(pay) {
  if (!pay) return "";
  const bits = [];
  if (typeof pay.gil === "number" && (pay.gil > 0 || !pay.currency)) bits.push(`${pay.gil} gil`);
  else if (pay.gil === null || pay.unknownGil) bits.push("unknown gil amount");
  for (const [k, v] of Object.entries(pay.currency || {})) {
    const name = CURRENCY_LABEL[k] || k;
    bits.push(v == null ? `unknown amount of ${name}` : `${v} ${name}`);
  }
  return bits.length ? " · " + bits.join(", ") : "";
}

function renderResult(res, zn) {
  const name = (id) => (typeof id === "number" ? zn.get(id) || `zone ${id}` : String(id));
  if (!res.ok) {
    const w = (res.excluded || []).length ? el("ul", { class: "traits" }, res.excluded.map((x) => el("li", { text: `${x.edgeId}: ${x.why}` }))) : null;
    return el("div", {}, el("p", { class: "msg err", text: res.reason || "No route." }), w);
  }
  const routeCard = (r, i, paid) => el("div", { class: "card" },
    el("div", { class: "card-head" }, el("h3", { text: `${paid ? "Paid shortcut" : "Route"} ${i + 1}` }),
      el("span", { class: "src", text: `${r.totalCost.steps} step${r.totalCost.steps === 1 ? "" : "s"}${paySummary(r.totalCost)}` })),
    el("div", { class: "chips" }, r.unverified.length && !r.steps.every((st) => st.requirementUnchecked) ? badge("unverified: needs things not captured yet", "warn") : null,
      r.steps.some((st) => st.requirementUnchecked) ? badge(UNCHECKED_REQUIREMENT_LABEL, "warn") : null,
      r.unconfirmedData?.length ? badge(`uses unconfirmed data (${r.unconfirmedData.length} step${r.unconfirmedData.length > 1 ? "s" : ""})`, "warn") : null),
    el("ol", { class: "traits" }, r.steps.map((s) => el("li", {}, `${name(s.from)} → ${name(s.to)} (${METHOD_LABEL[s.method] || s.method}${s.label ? ": " + s.label : ""}${s.via ? ", via " + s.via : ""})`,
      paySummary(s.pay),
      s.accessProven ? [" ", badge(ACCESS_PROVEN_LABEL, "ok")] : null,
      s.levelBased ? [" ", badge(LEVEL_BASED_NOTE, "warn")] : null,
      s.requirementUnchecked ? [" ", badge(UNCHECKED_REQUIREMENT_LABEL, "warn")] : null,
      s.mountNote ? s.mountNote.map((mn) => [" ", badge(MOUNT_ALLOWED_LABEL, "ok"), mn.mountObservedAt ? [" ", badge(MOUNT_OBSERVED_LABEL, "mute")] : null]) : null,
      s.oneWay ? [" ", badge("one-way", "warn")] : null,
      ["exit_only", "one_way_drop", "map_link"].includes(s.kind) ? [" ", badge(s.kind.replace(/_/g, " "), "warn")] : null,
      s.requirementsMet === "unknown" && !s.requirementUnchecked ? [" ", badge("requirement not verified", "warn")] : null))));
  const why = (res.excluded || []).length ? el("details", {}, el("summary", { class: "small", text: `${res.excluded.length} warp option(s) not usable right now` }),
    el("ul", { class: "traits" }, res.excluded.map((x) => el("li", { text: `${x.edgeId}: ${x.why}` })))) : null;
  return el("div", {}, res.routes.map((r, i) => routeCard(r, i, false)),
    res.alternatives.length ? [el("h3", { text: "Paid shortcuts" }), res.alternatives.map((r, i) => routeCard(r, i, true))] : null,
    res.reason ? el("p", { class: "small", text: res.reason }) : null, why);
}
