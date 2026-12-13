// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Recipes: every synthesis recipe the Windower Craft addon knows, read from the site's own server (/api/recipes*, backed by
// web/ref/ref.db, built offline by tools/build_refdb.py): one tab per craft plus Multi-Discipline and Special, grouped by
// level, the character's skill against each recipe's level, what the character holds of each ingredient, the result's
// equipment stats, and the //craft make command to copy. 0.8.2: tolerance tiers with success and HQ estimates (the
// Image Support choice shifts only the estimates), the rank cap from skills.json (addon 0.2.4), "Have materials" and the
// "In skill-up range" view. Works offline: nothing here is looked up online.
import { el, initPage, badge, callout, srcLine } from "../ui.js";
import { fetchJSON } from "../lib/data.js";
import { fmtNum } from "../lib/format.js";
import { makeTabs, mountTabs } from "../tabs.js";
import { copyText } from "./trust-lineups.js";
import { craftSkills, craftInfo, ownedCounts, haveOf, crystalHave, levelText, displayName, matches, highlightParts,
  SORTS, DEFAULT_SORT, groupByLevel, haveMaterials, craftCommand, byTab, CLUSTER_SIZE, assess, tierLabel, successText,
  skillupList, cappedText, SUPPORT, DEFAULT_SUPPORT, UNCONFIRMED_NOTE, CRAFT_DELAY_NOTE } from "../lib/recipes.js";

const TIER_CLASS = { easy: "mute", capped: "ok", skillup: "gold", risky: "warn", toofar: "bad", cant: "bad" };
const lsKey = (charKey, what) => `ffxi.recipes.${charKey || "-"}.${what}`;
const readLS = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } };
const writeLS = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };
const SRC_LABEL = { "landsandboat": "LandSandBoat", "bg-wiki": "BG-Wiki", "ffxiclopedia": "FFXIclopedia", "ffxiah": "FFXIAH" };

initPage("recipes", async ({ main, data, char, onUpdate }) => {
  let ref;
  try { ref = await fetchJSON("/api/recipes"); }
  catch (e) { main.append(callout("warn", "The recipe database is missing.", "Re-extract the release zip into the site folder so web/ref/ref.db is present.")); return; }
  const records = ref.records || [];
  const tabs = ref.tabs || [];
  const byKey = new Map(records.map((r) => [r.key, r]));
  // details (reasons, credits, the result item's stats) come one recipe at a time and are kept for this page view
  const details = new Map();
  const loadDetail = (key) => {
    if (!details.has(key)) details.set(key, fetchJSON("/api/recipes/detail?key=" + encodeURIComponent(key)).then((d) => { details.set(key, d); return d; },
      () => { details.delete(key); return null; }));
    return details.get(key);
  };

  // character data: crafting skills and every bag (for ingredient counts)
  const readChar = async () => {
    const sk = await data.section("skills");
    const ents = data.entries("bag.");
    const bags = await Promise.all(ents.map((e) => data.section(e.key)));
    return { skills: craftSkills(sk.data), info: craftInfo(sk.data), skillsEntry: sk.entry, owned: bags.some((b) => b.data) ? ownedCounts(bags.map((b) => b.data).filter(Boolean)) : null };
  };
  let ch = await readChar();

  const metrics = () => {
    const confirmed = records.filter((r) => !(r.unconfirmed || []).length).length;
    const rankOf = (k) => ch.info?.get(k)?.rankName;
    const crafts = ch.skills ? [...ch.skills].filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1])
      .map(([k, v]) => `${k} ${v}${rankOf(k) ? ` (${rankOf(k)})` : ""}`).join(" · ") : "";
    const ranked = ch.info && [...ch.info.values()].some((x) => x.rank != null);
    return el("div", { class: "metrics compact" },
      m(fmtNum(records.length), "Recipes", "from the Craft addon's list"),
      m(fmtNum(confirmed), "Levels confirmed", `${fmtNum(records.length - confirmed)} with something unconfirmed`),
      m(crafts || (ch.skills ? "none yet" : "—"), "Crafting skills", ch.skills ? (ranked ? "from skills.json, with ranks" : "from skills.json; rank not captured yet") : "skills not captured yet"),
      m(ch.owned ? "yes" : "—", "Ingredient counts", ch.owned ? "from every bag captured" : "bags not captured yet"));
  };
  let metricsEl = metrics();
  main.append(metricsEl);

  // toolbar: global search, crystal, sort, have materials, skill-up range, image support
  const gsearch = el("input", { type: "search", id: "recipe-search", placeholder: "Search recipes, ingredients, crystals…", "aria-label": "Search every recipe" });
  const crystals = [...new Set(records.map((r) => r.crystal))].sort();
  const crystalSel = el("select", { id: "recipe-crystal", "aria-label": "Crystal" }, el("option", { value: "", text: "Any crystal" }), crystals.map((c) => el("option", { value: c, text: c })));
  const sortSel = el("select", { id: "recipe-sort", "aria-label": "Sort" }, Object.entries(SORTS).map(([k, s]) => el("option", { value: k, text: s.label, selected: k === DEFAULT_SORT ? "" : null })));
  sortSel.value = DEFAULT_SORT;
  const matsBox = el("input", { type: "checkbox", id: "recipe-materials" });
  const matsLbl = el("label", { class: "small", for: "recipe-materials" }, matsBox, " Have materials");
  matsLbl.title = "Every ingredient and the crystal are in your bags (clusters count as 12). Skill does not factor in.";
  const skillBox = el("input", { type: "checkbox", id: "recipe-skillup" });
  const skillLbl = el("label", { class: "small", for: "recipe-skillup" }, skillBox, " In skill-up range");
  skillLbl.title = "Recipes 10 below to 5 above your skill in this tab's craft (+1 to +5 first), with materials at the top. Crafts at their rank cap are left out.";
  const supportSel = el("select", { id: "recipe-support", "aria-label": "Image support", title: "Synthesis image support shifts only the success and HQ estimates, never the tier or the skill-ups." },
    Object.entries(SUPPORT).map(([k, v]) => el("option", { value: k, text: `Image support: ${v.label}` })));
  const storedSupport = readLS(lsKey(char.key, "support"), DEFAULT_SUPPORT);
  supportSel.value = SUPPORT[storedSupport] ? storedSupport : DEFAULT_SUPPORT;
  main.append(el("div", { class: "toolbar" }, gsearch, crystalSel, sortSel, matsLbl, skillLbl, supportSel));
  const gout = el("div", { class: "card results-box hidden", id: "recipe-results" });
  main.append(gout);

  const selected = new Map();   // tab id -> recipe key shown in that tab's detail pane
  const listScroll = new Map();   // tab id -> list scrollTop, kept across live redraws
  const groups = byTab(records, tabs);
  // tolerance per recipe for the current skills and support choice (cleared when either changes)
  let assessed = new Map();
  const assessOf = (r) => { if (!assessed.has(r.key)) assessed.set(r.key, assess(r, ch.skills, ch.info, supportSel.value)); return assessed.get(r.key); };
  const hasMats = (r) => haveMaterials(r, ch.owned);
  const filtered = (list) => list.filter((r) => (!crystalSel.value || r.crystal === crystalSel.value) && (!matsBox.checked || hasMats(r)));
  const visible = (list) => filtered(list).sort(SORTS[sortSel.value]?.cmp || SORTS[DEFAULT_SORT].cmp);
  const skillRows = (list, tabId) => skillupList(filtered(list), tabId, assessOf, hasMats);

  const strip = makeTabs({ page: "recipes", charKey: char.key, label: "Crafts", tabs: tabs.map((t) => ({ key: t.id, label: t.en, count: 0, build: () => tabView(t.id) })) });
  // the panel takes the height the strip gives it (not only a maximum), so the list and the details each scroll on their own
  strip.panel.classList.add("recipes-panel");
  const fitHeight = () => { if (strip.panel.style.height !== strip.panel.style.maxHeight) strip.panel.style.height = strip.panel.style.maxHeight; };
  new MutationObserver(fitHeight).observe(strip.panel, { attributes: true, attributeFilter: ["style"] });
  mountTabs(main, strip);
  const srcEl = el("p", { class: "small" }, srcLine(ch.skillsEntry ? "windower-api" : "none", ch.skillsEntry?.updatedAt, "skills; recipes from ref.db"));
  main.append(srcEl);
  // credits for the tiers, estimates and rank caps (ref.db, from tools/craft_rules.json)
  if ((ref.ruleSources || []).length) {
    main.append(el("details", { class: "small recipe-rule-src", id: "recipe-rule-sources" },
      el("summary", { text: "Tiers, estimates and rank caps: sources" }),
      el("p", { text: "Success and HQ figures are estimates. Tier and skill-ups use your skill without image support or gear." }),
      el("ul", {}, ref.ruleSources.map((x) => el("li", {}, x.title || x.id, x.credit ? ` — ${x.credit}` : "", x.url ? [" · ", el("span", { class: "mono", text: x.url })] : "",
        x.retrieved ? ` (checked ${x.retrieved})` : "")))));
  }

  function counts() {
    for (const t of tabs) strip.setCount(t.id, skillBox.checked ? skillRows(groups.get(t.id) || [], t.id).length : filtered(groups.get(t.id) || []).length);
  }
  counts();

  // ---- one tab: list on the left (grouped by level by default), details on the right (each scrolls on its own)
  function tabView(tabId) {
    const list = skillBox.checked ? null : visible(groups.get(tabId) || []);
    const listEl = el("div", { class: "recipe-list", role: "listbox", "aria-label": "Recipes", id: `recipe-list-${tabId}` });
    const detailEl = el("div", { class: "recipe-detail", id: `recipe-detail-${tabId}`, "aria-live": "polite" });
    const filter = el("input", { type: "search", placeholder: "Filter this tab…", "aria-label": "Filter this tab", id: `recipe-filter-${tabId}` });
    const rows = [];
    const heads = [];
    const row = (r) => {
      const b = el("button", { type: "button", class: "recipe-item", role: "option", "data-key": r.key, "aria-selected": "false" },
        el("span", { class: "recipe-name" }, displayName(r)), el("span", { class: "recipe-meta" }, levelSummary(r)));
      b.addEventListener("click", () => show(r, true));
      const x = { r, b };
      rows.push(x);
      return x;
    };
    if (skillBox.checked) {
      const sk = skillRows(groups.get(tabId) || [], tabId);
      for (const [band, label] of [[1, "Skill-up range (+1 to +5)"], [2, "Capped skill-up (−10 to 0)"]]) {
        const recs = sk.filter((x) => x.band === band).map((x) => x.r);
        if (!recs.length) continue;
        const h = el("div", { class: "recipe-group-head", role: "presentation", "data-band": String(band) }, label, el("span", { class: "count", text: String(recs.length) }));
        const members = recs.map(row);
        heads.push({ h, members });
        listEl.append(h, ...members.map((x) => x.b));
      }
    } else if (SORTS[sortSel.value]?.grouped) {
      for (const g of groupByLevel(list)) {
        const h = el("div", { class: "recipe-group-head", role: "presentation", "data-level": g.level == null ? "unconfirmed" : String(g.level) },
          g.label, el("span", { class: "count", text: String(g.records.length) }));
        const members = g.records.map(row);
        heads.push({ h, members });
        listEl.append(h, ...members.map((x) => x.b));
      }
    } else listEl.append(...list.map(row).map((x) => x.b));
    if (!rows.length) listEl.append(el("p", { class: "empty", text: skillBox.checked ? (ch.skills ? "No recipe in skill-up range here." : "Skills not captured yet.")
      : matsBox.checked ? "Nothing here with every material in your bags." : "No recipes match." }));
    const applyFilter = () => {
      const q = filter.value.trim();
      for (const x of rows) {
        x.b.hidden = !matches(x.r, q);
        x.b.querySelector(".recipe-name").replaceChildren(...marked(displayName(x.r), q));
      }
      for (const g of heads) {             // empty groups are hidden; the count shows what the filter leaves
        const n = g.members.filter((x) => !x.b.hidden).length;
        g.h.hidden = n === 0;
        g.h.querySelector(".count").textContent = String(n);
      }
    };
    filter.addEventListener("input", applyFilter);
    listEl.addEventListener("scroll", () => listScroll.set(tabId, listEl.scrollTop), { passive: true });
    function show(r, user) {
      selected.set(tabId, r.key);
      for (const x of rows) x.b.setAttribute("aria-selected", String(x.r === r));
      const q = () => gsearch.value.trim() || filter.value.trim();
      const d = details.get(r.key);
      const top = user ? 0 : detailEl.scrollTop;
      if (d && !(d instanceof Promise)) detailEl.replaceChildren(detail(r, d, q()));
      else {
        detailEl.replaceChildren(detail(r, null, q()));
        loadDetail(r.key).then((full) => {
          if (selected.get(tabId) !== r.key || !detailEl.isConnected) return;
          if (full) detailEl.replaceChildren(detail(r, full, q()));
          else { const w = detailEl.querySelector(".recipe-loading"); if (w) w.textContent = "The sources and notes for this recipe could not be read."; }
        });
      }
      detailEl.scrollTop = top;
    }
    const pick = rows.find((x) => x.r.key === selected.get(tabId)) || rows[0];
    if (pick) show(pick.r, false);
    else detailEl.append(el("p", { class: "empty", text: "Pick a recipe." }));
    const view = el("div", { class: "recipe-split" }, el("div", { class: "recipe-left" }, filter, listEl), detailEl);
    view.showKey = (key) => { const x = rows.find((y) => y.r.key === key); if (x) { show(x.r, true); x.b.scrollIntoView({ block: "nearest" }); } };
    // a live redraw puts the list back where it was (the new list is attached right after this returns)
    const keep = listScroll.get(tabId);
    if (keep) requestAnimationFrame(() => { if (listEl.isConnected) listEl.scrollTop = keep; });
    return view;
  }

  function levelSummary(r) {
    const cs = r.crafts || [];
    if (!cs.length) return [badge("level unconfirmed", "mute")];
    const a = assessOf(r);
    const out = cs.slice(0, 3).map((c, i) => {
      const l = a?.lines[i];
      const b = badge(c.level == null ? `${c.craft} ?` : `${c.craft} ${c.level}`, !l || l.d == null ? "mute" : l.capped && !a.cantAttempt ? "mute" : TIER_CLASS[l.tier?.id] || "mute");
      const t = l && tierLabel(l);
      if (t) b.title = t;
      return b;
    });
    if (ch.owned && hasMats(r)) out.push(badge("materials", "ok"));
    const st = successText(a);
    if (st) { const b = badge(st, a.cantAttempt ? "bad" : "mute"); b.classList.add("recipe-success"); b.title = a.cantAttempt ? "A craft is more than 27 levels above your skill" : "Success estimate"; out.push(b); }
    return out;
  }

  // one line per craft: tier, skill against level, rank cap; then the success and HQ estimates
  function tolerance(r, a) {
    if (!a) return el("div", { class: "recipe-levels" }, (r.crafts || []).map((c) => el("div", { class: "recipe-level unknown-skill" },
      badge("skill not captured", "mute"), " ", levelText({ craft: c.craft, level: Number.isInteger(c.level) ? c.level : null, skill: null,
        range: (r.unconfirmed || []).find((u) => u.field === `level:${c.craft}` && Array.isArray(u.range))?.range || null }))));
    const lines = a.lines.map((l) => {
      const range = (r.unconfirmed || []).find((u) => u.field === `level:${l.craft}` && Array.isArray(u.range))?.range || null;
      const t = tierLabel(l);
      const cls = l.d == null ? "mute" : l.capped && l.tier?.id !== "cant" ? "mute" : TIER_CLASS[l.tier?.id] || "mute";
      const tb = badge(t || "level unconfirmed", cls);
      tb.classList.add("tier");
      if (l.tier) tb.dataset.tier = l.capped && l.tier.id !== "cant" ? "rankcap" : l.tier.id;
      const rank = l.info?.rankName ? ` · ${l.info.rankName}` : "";
      const d = l.d == null ? "" : ` (${l.d > 0 ? "+" : l.d < 0 ? "−" : ""}${Math.abs(l.d)})`;
      return el("div", { class: "recipe-level" },
        el("div", {}, tb, " ", levelText({ craft: l.craft, level: l.level, skill: l.skill, range }), d, rank),
        l.capped && l.d != null && l.tier?.id !== "cant" ? el("div", { class: "small rank-cap", text: cappedText(l.info) + "." })
          : l.tier && l.tier.skillups ? el("div", { class: "small tier-note", text: l.tier.skillups }) : null);
    });
    const sup = SUPPORT[supportSel.value] || SUPPORT[DEFAULT_SUPPORT];
    let est = null;
    if (a.complete) {
      const parts = a.cantAttempt ? ["Can't attempt: every craft must be within 27 levels."]
        : [`Success ~${a.success}% (estimate)`, a.hq ? a.hq.label : null, sup.bonus ? `with image support ${sup.label}` : null].filter(Boolean);
      est = el("div", { class: "recipe-estimate" }, el("p", { class: "small", text: parts.join(" · ") + (a.cantAttempt ? "" : ".") }),
        a.lines.length > 1 && !a.cantAttempt ? el("p", { class: "small", text: "Several crafts: break rates add up, the skill-up tier is per craft, HQ follows the lowest craft." }) : null,
        a.unconfirmedRange ? el("p", { class: "small estimate-note", text: UNCONFIRMED_NOTE }) : null);
      if (a.unconfirmedRange) est.title = UNCONFIRMED_NOTE;
    }
    return el("div", { class: "recipe-levels" }, lines.length ? lines : el("p", { class: "small", text: "Craft and level unconfirmed." }), est);
  }

  function detail(r, d, q) {
    const cmd = craftCommand(r);
    const status = el("span", { class: "small copy-status", role: "status" });
    const copyBtn = el("button", { type: "button", class: "btn", "data-act": "copy-craft", text: "Copy" });
    copyBtn.addEventListener("click", async () => {
      status.textContent = "";
      const ok = await copyText(cmd);
      status.textContent = ok ? `Copied: ${cmd}` : "Copy failed; select the command and copy it.";
    });
    const crystal = crystalHave(r, ch.owned);
    const ingRows = (r.ingredients || []).map((i) => {
      const have = haveOf(i.ids, ch.owned);
      return el("tr", {},
        el("td", { class: "num" }, `${i.qty} ×`),
        el("td", {}, ...marked(i.name, q), !i.ids?.length ? [" ", badge("no item id", "mute")] : null),
        el("td", { class: "num" }, have == null ? "—" : have >= i.qty ? badge(`have ${fmtNum(have)}`, "ok") : badge(`have ${fmtNum(have)}`, have ? "warn" : "mute")));
    });
    const crystalCell = crystal == null ? "—" : badge(`have ${fmtNum(crystal.crystals)}${crystal.clusters ? ` + ${crystal.clusters} cluster${crystal.clusters > 1 ? "s" : ""} (${CLUSTER_SIZE} each)` : ""}`, crystal.total ? "ok" : "mute");
    return el("div", { class: "recipe-card", "data-key": r.key, "data-loaded": d ? "1" : "0" },
      el("h3", {}, ...marked(displayName(r), q)),
      el("p", { class: "small" }, r.id ? `Result item id ${r.id}` : r.ids ? `Result item ids ${r.ids.join(", ")}` : "Result item id unknown",
        r.yield ? ` · makes ${r.yield}` : ""),
      (r.crafts || []).length ? tolerance(r, assessOf(r)) : el("div", { class: "recipe-levels" }, el("p", { class: "small", text: "Craft and level unconfirmed." })),
      el("table", { class: "recipe-ings" },
        el("thead", {}, el("tr", {}, el("th", { class: "num", text: "Qty" }), el("th", { text: "Ingredient" }), el("th", { class: "num", text: "In bags" }))),
        el("tbody", {},
          el("tr", { class: "crystal-row" }, el("td", { class: "num", text: "1 ×" }), el("td", {}, ...marked(r.crystal, q)), el("td", { class: "num" }, crystalCell)),
          ingRows)),
      r.keyItem ? el("p", { class: "small" }, `Needs the key item ${r.keyItem.name || "id " + r.keyItem.id}.`) : null,
      el("div", { class: "craft-cmd" }, el("code", { text: cmd }), copyBtn, status),
      el("p", { class: "small craft-delay", title: "From the Craft addon v1.1.3 (craft.lua)" }, CRAFT_DELAY_NOTE),
      d ? equipment(d) : null,
      r.note ? el("p", { class: "small", text: r.note }) : null,
      !d ? el("p", { class: "small recipe-loading", text: "Loading the sources and notes for this recipe…" }) : null,
      d && d.differs.length ? el("div", { class: "recipe-differs" }, el("strong", { text: "Sources differ" }),
        el("ul", {}, d.differs.map((x) => el("li", {}, x.text, x.src ? ` (${srcName(x.src)})` : "")))) : null,
      d && d.unconfirmed.length ? el("div", { class: "recipe-unconfirmed" }, el("strong", { text: "Unconfirmed" }),
        el("ul", {}, d.unconfirmed.map((u) => el("li", {}, `${fieldLabel(u.field)}: ${u.reason}`)))) : null,
      r.tabFrom ? el("p", { class: "small", text: `Listed here because ${r.tabFrom}; the craft for this recipe is unconfirmed.` }) : null,
      d ? el("p", { class: "src" }, "recipe: Craft addon list (from BG-Wiki) · ", d.unconfirmed.length ? "checked against: " : "craft and level: ",
        d.src.map(srcName).join(", ") || "no source has this recipe", d.results.some((x) => x.equipment) ? " · item stats: Windower res" : "") : null);
  }

  // the result's stats when it is a weapon or armor (Windower res items.lua and item_descriptions.lua, offline)
  function equipment(d) {
    const eq = (d.results || []).filter((x) => x.equipment);
    if (!eq.length) return null;
    return eq.map((it) => {
      const rowsEq = [
        ["Level", it.level != null ? String(it.level) : null],
        ["Item level", it.itemLevel ? String(it.itemLevel) : null],
        ["Superior level", it.superiorLevel ? String(it.superiorLevel) : null],
        ["Jobs", it.allJobs ? "All jobs" : (it.jobs || []).join(" ") || null],
        [(it.slots || []).length > 1 ? "Slots" : "Slot", (it.slots || []).join(", ") || null],
        ["Races", it.allRaces ? "All races" : (it.races || []).join(", ") || null],
        ["Skill", it.skill],
      ].filter(([, v]) => v);
      return el("div", { class: "recipe-equip", "data-item": String(it.id) },
        el("strong", { text: `${it.category}: ${it.name}` }),
        el("table", { class: "recipe-equip-stats" }, el("tbody", {}, rowsEq.map(([k, v]) => el("tr", {}, el("th", { text: k }), el("td", { text: v }))))),
        it.description ? el("p", { class: "recipe-equip-desc", text: it.description }) : null);
    });
  }

  function srcName(id) {
    const [kind, page] = String(id).split(/:(.*)/s);
    const base = SRC_LABEL[kind] || kind;
    return page ? `${base}: ${page}` : base;
  }

  // ---- global search: matches from every tab in a box above the tabs; a click opens the recipe in its tab
  const tabName = new Map(tabs.map((t) => [t.id, t.en]));
  let searchSeq = 0;
  async function runSearch() {
    const q = gsearch.value.trim();
    const seq = ++searchSeq;
    gout.classList.toggle("hidden", !q);
    if (!q) { gout.replaceChildren(); strip.refit(); return; }
    let res;
    try { res = await fetchJSON("/api/recipes/search?q=" + encodeURIComponent(q)); }
    catch (e) { res = null; }
    if (seq !== searchSeq) return;                  // a newer search is on its way
    if (!res) { gout.replaceChildren(el("p", { class: "empty", text: "Search is not available: the recipe database could not be read." })); return; }
    const where = new Map(res.results.map((x) => [x.key, x.where]));
    const hits = visible(res.results.map((x) => byKey.get(x.key)).filter(Boolean));
    const shown = hits.slice(0, 200);
    gout.replaceChildren(el("h3", { text: `Search results (${fmtNum(hits.length)})` }),
      hits.length ? el("ul", { class: "recipe-results" }, shown.map((r) => {
        const a = el("button", { type: "button", class: "linkish", "data-key": r.key }, ...marked(displayName(r), q));
        a.addEventListener("click", () => open(r));
        return el("li", {}, a, el("span", { class: "small" }, ` · ${tabName.get(r.tab)} · `, ...marked(where.get(r.key) || "", q)));
      })) : el("p", { class: "empty", text: "Nothing matches." }),
      hits.length > shown.length ? el("p", { class: "small", text: `First ${shown.length} shown; type more to narrow it down.` }) : null);
    requestAnimationFrame(() => strip.refit());
  }
  function open(r) {
    selected.set(r.tab, r.key);
    strip.select(r.tab, true);
    const node = strip.panel.firstElementChild;
    if (node?.showKey) node.showKey(r.key);
  }
  gsearch.addEventListener("input", runSearch);

  const redrawLists = () => {
    counts();
    const done = [];
    for (const t of tabs) if (strip.update(t.id, { build: () => tabView(t.id) }) === "redrawn") done.push(t.en);
    if (gsearch.value.trim()) runSearch();
    return done;
  };
  [crystalSel, sortSel, matsBox, skillBox].forEach((x) => x.addEventListener("change", redrawLists));
  supportSel.addEventListener("change", () => {
    writeLS(lsKey(char.key, "support"), supportSel.value);
    assessed = new Map();
    redrawLists();
  });

  // Partial refresh: new skills or bag contents redraw the level marks and ingredient counts in place (the open tab now,
  // the others when opened); the selected recipe, filters, scroll and focus stay. The recipe list itself never changes here.
  onUpdate(async ({ changed }) => {
    const mine = [...changed].filter((k) => k === "skills" || k.startsWith("bag."));
    if (!mine.length) return [];
    ch = await readChar();
    assessed = new Map();
    const nm = metrics();
    metricsEl.replaceWith(nm);
    metricsEl = nm;
    redrawLists();
    return [mine.includes("skills") ? "skill levels" : null, mine.some((k) => k.startsWith("bag.")) ? "ingredient counts" : null].filter(Boolean);
  });
});

function marked(text, q) {
  return highlightParts(text, q).map((p) => (p.hit ? el("mark", { text: p.text }) : p.text));
}

const FIELD = { crafts: "Craft and level", result: "Result item" };
function fieldLabel(f) {
  if (FIELD[f]) return FIELD[f];
  if (f.startsWith("level:")) return `${f.slice(6)} level`;
  if (f.startsWith("ingredient:")) return `Ingredient ${f.slice(11)}`;
  return f;
}

function m(val, label, detail) {
  return el("div", { class: "metric" }, el("div", { class: "metric-val", text: String(val) }), el("div", { class: "metric-label", text: label }), el("div", { class: "metric-detail", text: detail || "" }));
}
