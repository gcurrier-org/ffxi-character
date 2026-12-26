// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Trusts > Lineups: Custom Lineup Builder (v1.4.0).
// Party list mirrors FFXI in-game order: pinned "You" (slot 1, all 6 roles) + 5 Trust slots in summon order,
// live 6-axis radar + Synergy + Ascension layer + overlay compare (script / generated / saved),
// SQLite custom_lineups CRUD, and explicit Windower "Save as script" with in-UI overwrite confirmation.
import { el } from "../ui.js";
import {
  FFXI_JOB_CODES,
  PLAYER_ROLES,
  defaultPlayerRoleForJob,
  playerRoleProfile,
  scoreLineupRadar,
  slugifyLineupName,
  normalizeLineupSlug,
  findDuplicateTrusts,
  formatWindowerScript,
  parseTrustScript,
  scriptCharacterKey,
} from "../lib/lineup-radar.js";
import { renderLineupRadar } from "../lib/radar-svg.js";

const ROLE_ORDER = [
  "Tank",
  "Healer",
  "Support",
  "Melee Fighter",
  "Ranged Fighter",
  "Offensive Caster",
  "Special",
];

const ORDINALS = ["1st", "2nd", "3rd", "4th", "5th"];

function synergyBadgeEl(synergy, qualitativeBadges = []) {
  const cls = synergy.antiPairs.length
    ? "lr-synergy-badge is-warn"
    : (synergy.totalPositive > 0 ? "lr-synergy-badge is-good" : "lr-synergy-badge");
  return el("div", { class: "lr-badge-row" },
    el("span", { class: cls, title: synergy.title, text: synergy.label }),
    ...qualitativeBadges.map((q) => el("span", {
      class: "lr-qual-badge",
      title: "Qualitative Celestite effect (no confirmed numeric BG-Wiki value)",
      text: q,
    }))
  );
}

export function createCustomLineupBuilder({
  char,
  spec,
  getPool,
  getFeaturesByLower,
  getAscDocs,
  getPlayer,
  getShowAsc,
  onToggleAsc,
  onScriptSaved,
}) {
  const charKey = String(char?.key || char?.name || "").trim().toLowerCase();
  const charDisplay = char?.name || char?.key || "You";
  const charSlug = scriptCharacterKey(char?.name || char?.key);
  const jobsList = spec.jobs.jobs || [];
  const jobByCode = new Map(jobsList.map((j) => [j.job.toLowerCase(), j]));

  let editingId = null;
  let slugTouched = false;
  let savedLineups = [];
  let scriptsList = [];
  let generatedLineups = [];
  const scriptTextCache = new Map();

  const initialJobCode = (() => {
    const m = String(char?.mainJob?.abbr || "rdm").toLowerCase();
    return FFXI_JOB_CODES.includes(m) ? m : "rdm";
  })();

  const form = {
    name: "",
    job: initialJobCode,
    slug: "",
    yourRole: defaultPlayerRoleForJob(jobByCode.get(initialJobCode)),
    trusts: ["", "", "", "", ""],
    notes: "",
  };

  let overlayKey = "";
  let overlayCache = null;
  let pendingOverwrite = null;

  const root = el("section", { class: "cb-section", id: "builder", "aria-label": "Custom Lineup Builder" });

  const headTitle = el("h3", { class: "cb-title", text: "Custom Lineup Builder" });
  const editBadge = el("span", { class: "cb-edit-badge", hidden: true });
  const newBtn = el("button", { type: "button", class: "btn", id: "cb-new-btn", text: "New lineup" });

  const nameInput = el("input", {
    type: "text",
    id: "cb-name",
    class: "cb-input",
    placeholder: "e.g. Escha Zi'Tah Solo",
    maxlength: "80",
    "aria-label": "Lineup name",
  });
  const jobSelect = el("select", { id: "cb-job", "aria-label": "Main job" },
    FFXI_JOB_CODES.map((jc) => el("option", { value: jc, text: jc.toUpperCase() }))
  );
  jobSelect.value = form.job;

  const slugInput = el("input", {
    type: "text",
    id: "cb-slug",
    class: "cb-input cb-mono",
    placeholder: "escha-zitah",
    maxlength: "64",
    "aria-label": "Script slug",
  });
  const fnamePreview = el("span", { class: "small cb-fname-preview", id: "cb-fname-preview" });
  const notesInput = el("input", {
    type: "text",
    id: "cb-notes",
    class: "cb-input",
    placeholder: "Optional notes (fight, food, strategy…)",
    maxlength: "500",
    "aria-label": "Lineup notes",
  });

  const yourRoleSel = el("select", { id: "cb-your-role", "aria-label": "Your role" },
    PLAYER_ROLES.map((r) => el("option", { value: r.id, text: r.label }))
  );
  yourRoleSel.value = form.yourRole;

  const youJobBadge = el("span", { class: "cb-you-job", id: "cb-you-job", text: form.job.toUpperCase() });
  const youRow = el("div", { class: "cb-party-row cb-party-you", "data-party-slot": "you" },
    el("span", { class: "cb-slot-num cb-slot-you", text: "You" }),
    el("div", { class: "cb-you-id" },
      el("strong", { text: charDisplay }),
      " ",
      youJobBadge,
      el("span", { class: "small cb-you-hint", text: "Party slot 1 (does not use a trust slot)" })
    ),
    el("label", { class: "cb-role-wrap" },
      el("span", { class: "small", text: "Your role" }),
      yourRoleSel
    )
  );

  const slotsHost = el("div", { class: "cb-slots", id: "cb-slots" });
  const dupWarn = el("p", { class: "small cb-warn", id: "cb-dup-warn", role: "alert", hidden: true });

  const saveDraftBtn = el("button", { type: "button", class: "btn btn-primary", id: "cb-save-draft", text: "Save draft" });
  const saveScriptBtn = el("button", { type: "button", class: "btn", id: "cb-save-script", text: "Save as script" });
  const copyScriptBtn = el("button", { type: "button", class: "btn", id: "cb-copy-script", text: "Copy script" });
  const statusEl = el("span", { class: "small cb-status", id: "cb-status", role: "status", "aria-live": "polite" });

  const overwriteMsg = el("span", { class: "cb-overwrite-msg", id: "cb-overwrite-msg" });
  const overwriteConfirmBtn = el("button", { type: "button", class: "btn btn-warn", id: "cb-overwrite-confirm", text: "Confirm overwrite" });
  const overwriteCancelBtn = el("button", { type: "button", class: "btn", id: "cb-overwrite-cancel", text: "Cancel" });
  const overwriteBar = el("div", { class: "cb-overwrite-bar", id: "cb-overwrite-bar", role: "alert", hidden: true },
    overwriteMsg,
    el("div", { class: "btn-row" }, overwriteConfirmBtn, overwriteCancelBtn)
  );

  const ascToggle = el("input", { type: "checkbox", id: "cb-asc-toggle" });
  ascToggle.checked = Boolean(getShowAsc());
  const overlaySel = el("select", { id: "cb-overlay-select", "aria-label": "Overlay lineup on radar" });
  const radarHost = el("div", { class: "cb-radar-host", id: "cb-radar-host" });
  const scriptPre = el("pre", { class: "lineup-script cb-script-pre", id: "cb-script-pre" });

  const savedHost = el("div", { class: "cb-saved-list", id: "cb-saved-list" });
  const savedCountEl = el("span", { class: "small cb-saved-count", id: "cb-saved-count" });

  function setStatus(msg, isError = false) {
    statusEl.textContent = msg;
    statusEl.className = isError ? "small cb-status is-err" : "small cb-status";
  }

  function hideOverwriteBar() {
    pendingOverwrite = null;
    overwriteBar.hidden = true;
  }

  function updateFilenamePreview() {
    const raw = slugInput.value.trim();
    const norm = raw ? normalizeLineupSlug(raw, charSlug || charKey, form.job) : "my-lineup";
    const slug = norm || "my-lineup";
    const fn = (charSlug || "character") + "-" + form.job + "-" + slug + ".txt";
    fnamePreview.textContent = "File: " + fn;
  }

  function updateEditBadge() {
    if (editingId !== null) {
      editBadge.textContent = "Editing saved lineup #" + editingId;
      editBadge.hidden = false;
      saveDraftBtn.textContent = "Update draft";
    } else {
      editBadge.textContent = "";
      editBadge.hidden = true;
      saveDraftBtn.textContent = "Save draft";
    }
  }

  function groupedLearnedTrusts() {
    const pool = getPool();
    const byRole = new Map();
    for (const r of pool) {
      const role = r.role || "Special";
      if (!byRole.has(role)) byRole.set(role, []);
      byRole.get(role).push(r);
    }
    const ordered = [];
    for (const role of ROLE_ORDER) {
      if (byRole.has(role)) {
        ordered.push([role, [...byRole.get(role)].sort((a, b) => a.name.localeCompare(b.name))]);
        byRole.delete(role);
      }
    }
    for (const [role, list] of [...byRole.entries()].sort((a, b) => a[0].localeCompare(b[0]))) {
      ordered.push([role, [...list].sort((a, b) => a.name.localeCompare(b.name))]);
    }
    return ordered;
  }

  function renderSlots() {
    const groups = groupedLearnedTrusts();
    const featuresByLower = getFeaturesByLower();
    const dups = findDuplicateTrusts(form.trusts);
    const dupSet = new Set(dups.map((d) => d.toLowerCase()));

    if (dups.length) {
      dupWarn.textContent = "Duplicate trust selected: " + dups.join(", ") + ". Pick 5 distinct trusts before saving.";
      dupWarn.hidden = false;
    } else {
      dupWarn.textContent = "";
      dupWarn.hidden = true;
    }

    const poolNames = new Set(getPool().map((r) => r.name.toLowerCase()));
    const rows = form.trusts.map((val, idx) => {
      const otherPicked = new Set(
        form.trusts.filter((t, j) => j !== idx && t).map((t) => t.toLowerCase())
      );

      const sel = el("select", {
        class: dupSet.has(val.toLowerCase()) ? "cb-slot-select is-dup" : "cb-slot-select",
        id: "cb-slot-" + (idx + 1),
        "data-slot": String(idx + 1),
        "aria-label": "Trust slot " + (idx + 1) + " (" + ORDINALS[idx] + " called)",
      });
      sel.append(el("option", { value: "", text: "— Choose " + ORDINALS[idx] + " trust —" }));

      if (val && !poolNames.has(val.toLowerCase())) {
        sel.append(el("option", { value: val, text: val + " (unlearned / unknown)" }));
      }

      for (const [role, list] of groups) {
        const og = el("optgroup", { label: role });
        for (const r of list) {
          const opt = el("option", {
            value: r.name,
            text: r.name + " (" + r.mainJob + "/" + r.subJob + ")",
          });
          if (otherPicked.has(r.name.toLowerCase()) && val.toLowerCase() !== r.name.toLowerCase()) {
            opt.disabled = true;
            opt.textContent = r.name + " (already picked)";
          }
          og.append(opt);
        }
        sel.append(og);
      }
      sel.value = val;

      sel.addEventListener("change", () => {
        form.trusts[idx] = sel.value;
        hideOverwriteBar();
        renderSlots();
        renderRadarAndPreview();
      });

      const rec = val ? featuresByLower.get(val.toLowerCase()) : null;
      const roleClass = rec ? "role-" + String(rec.role).toLowerCase().replace(/[^a-z]+/g, "-") : "";

      const upBtn = el("button", {
        type: "button",
        class: "btn cb-move-btn",
        "data-move": "up",
        "data-slot": String(idx + 1),
        "aria-label": "Move slot " + (idx + 1) + " up",
        title: "Call earlier",
        text: "↑",
      });
      upBtn.disabled = idx === 0;
      upBtn.addEventListener("click", () => {
        if (idx === 0) return;
        [form.trusts[idx - 1], form.trusts[idx]] = [form.trusts[idx], form.trusts[idx - 1]];
        renderSlots();
        renderRadarAndPreview();
      });

      const downBtn = el("button", {
        type: "button",
        class: "btn cb-move-btn",
        "data-move": "down",
        "data-slot": String(idx + 1),
        "aria-label": "Move slot " + (idx + 1) + " down",
        title: "Call later",
        text: "↓",
      });
      downBtn.disabled = idx === 4;
      downBtn.addEventListener("click", () => {
        if (idx === 4) return;
        [form.trusts[idx + 1], form.trusts[idx]] = [form.trusts[idx], form.trusts[idx + 1]];
        renderSlots();
        renderRadarAndPreview();
      });

      return el("div", { class: ("cb-party-row " + roleClass).trim(), "data-party-slot": String(idx + 1) },
        el("span", { class: "cb-slot-num", title: "Summon order: " + ORDINALS[idx] + " called" },
          String(idx + 1),
          el("span", { class: "cb-slot-ord", text: ORDINALS[idx] })
        ),
        sel,
        el("div", { class: "cb-move-group" }, upBtn, downBtn)
      );
    });

    slotsHost.replaceChildren(...rows);
  }

  function scoreRecords(trustNames, jobCode, roleId = null) {
    const featuresByLower = getFeaturesByLower();
    const recs = (trustNames || [])
      .map((n) => (n ? featuresByLower.get(String(n).toLowerCase()) : null))
      .filter(Boolean);
    const baseJob = jobByCode.get(String(jobCode || form.job).toLowerCase()) || null;
    const effProfile = roleId ? playerRoleProfile(roleId, baseJob) : baseJob;
    const { aepDoc, celestiteDoc } = getAscDocs();
    return scoreLineupRadar(recs, {
      jobProfile: effProfile,
      jobCode: String(jobCode || form.job).toUpperCase(),
      player: getPlayer(),
      synergySpec: spec.synergy,
      factors: spec.factors,
      aepDoc,
      celestiteDoc,
    });
  }

  async function resolveOverlay() {
    if (!overlayKey) {
      overlayCache = null;
      return;
    }
    const showAsc = Boolean(getShowAsc());
    const pickLayer = (res) => (showAsc && res.ascension.available ? res.ascension.scores : res.base);

    if (overlayKey.startsWith("gen:")) {
      const idx = Number(overlayKey.slice(4));
      const g = generatedLineups[idx];
      if (!g) { overlayCache = null; return; }
      const res = scoreRecords(g.trusts, g.job || form.job, null);
      overlayCache = { label: g.label, scores: pickLayer(res) };
      return;
    }

    if (overlayKey.startsWith("saved:")) {
      const id = Number(overlayKey.slice(6));
      const s = savedLineups.find((x) => x.id === id);
      if (!s) { overlayCache = null; return; }
      const res = scoreRecords(s.trusts, s.job, s.your_role);
      overlayCache = { label: s.name, scores: pickLayer(res) };
      return;
    }

    if (overlayKey.startsWith("script:")) {
      const fname = overlayKey.slice(7);
      let text = scriptTextCache.get(fname);
      if (text === undefined) {
        try {
          const qs = charSlug
            ? "name=" + encodeURIComponent(fname) + "&character=" + encodeURIComponent(charSlug)
            : "name=" + encodeURIComponent(fname);
          const resp = await fetch("/api/scripts/file?" + qs, { cache: "no-store", headers: { Accept: "application/json" } });
          if (!resp.ok) { overlayCache = null; return; }
          const doc = await resp.json();
          text = doc.text || "";
          scriptTextCache.set(fname, text);
        } catch (e) {
          overlayCache = null;
          return;
        }
      }
      const parsed = parseTrustScript(text);
      const res = scoreRecords(parsed.trusts, form.job, null);
      overlayCache = { label: fname, scores: pickLayer(res) };
    }
  }

  function renderRadarAndPreview() {
    const radarRes = scoreRecords(form.trusts, form.job, form.yourRole);
    const showAsc = Boolean(getShowAsc());
    const overlayScores = overlayCache ? overlayCache.scores : null;
    const overlayLabel = overlayCache ? overlayCache.label : "";

    const radarEl = renderLineupRadar(radarRes, {
      showAscension: showAsc,
      overlayScores,
      overlayLabel,
      title: "6-axis radar chart for custom lineup (" + form.yourRole + ")",
    });

    const filledCount = form.trusts.filter(Boolean).length;
    const summaryNote = el("p", {
      class: "small cb-radar-note",
      text: filledCount === 5
        ? "Scoring You (" + form.yourRole + ", " + form.job.toUpperCase() + ") + 5 trusts in summon order."
        : "Pick " + (5 - filledCount) + " more trust" + (5 - filledCount === 1 ? "" : "s") + " to complete your 5-trust lineup (" + filledCount + "/5 filled).",
    });

    const overlayNote = overlayLabel
      ? el("p", { class: "small cb-overlay-note", id: "cb-overlay-note", text: "Dashed overlay: " + overlayLabel })
      : null;

    radarHost.replaceChildren(
      synergyBadgeEl(radarRes.synergy, radarRes.ascension.qualitativeBadges),
      radarEl,
      summaryNote,
      overlayNote
    );

    const scriptTxt = formatWindowerScript(form.trusts);
    scriptPre.textContent = scriptTxt || "// Select trusts on the left to preview the Windower exec script.";
    updateFilenamePreview();
  }

  function rebuildOverlayOptions() {
    const prev = overlayKey;
    const opts = [el("option", { value: "", text: "No overlay" })];

    if (scriptsList.length) {
      const og = el("optgroup", { label: "Windower scripts" });
      for (const f of scriptsList) {
        og.append(el("option", { value: "script:" + f.name, text: f.name + " (" + f.job + ")" }));
      }
      opts.push(og);
    }

    if (generatedLineups.length) {
      const og = el("optgroup", { label: "Generated lineups" });
      generatedLineups.forEach((g, idx) => {
        og.append(el("option", { value: "gen:" + idx, text: g.label }));
      });
      opts.push(og);
    }

    if (savedLineups.length) {
      const og = el("optgroup", { label: "Saved custom lineups" });
      for (const s of savedLineups) {
        og.append(el("option", { value: "saved:" + s.id, text: s.name + " (" + s.job.toUpperCase() + " · " + s.your_role + ")" }));
      }
      opts.push(og);
    }

    overlaySel.replaceChildren(...opts);
    const stillValid = [...overlaySel.options].some((o) => o.value === prev);
    overlayKey = stillValid ? prev : "";
    overlaySel.value = overlayKey;
  }

  function renderSavedList() {
    savedCountEl.textContent = savedLineups.length
      ? savedLineups.length + " saved " + (savedLineups.length === 1 ? "lineup" : "lineups")
      : "No saved custom lineups yet.";

    if (!savedLineups.length) {
      savedHost.replaceChildren(el("p", { class: "small cb-saved-empty", text: "Build a 5-trust lineup above and click Save draft to store it in your local character database." }));
      return;
    }

    const cards = savedLineups.map((item) => {
      const fname = (charSlug || charKey) + "-" + item.job + "-" + item.slug + ".txt";
      const editBtn = el("button", { type: "button", class: "btn", "data-act": "edit", text: "Edit" });
      editBtn.addEventListener("click", () => {
        editingId = item.id;
        slugTouched = true;
        form.name = item.name;
        form.job = item.job;
        form.slug = item.slug;
        form.yourRole = item.your_role;
        form.trusts = [...item.trusts.slice(0, 5), "", "", "", "", ""].slice(0, 5);
        form.notes = item.notes || "";
        nameInput.value = form.name;
        jobSelect.value = form.job;
        slugInput.value = form.slug;
        yourRoleSel.value = form.yourRole;
        youJobBadge.textContent = form.job.toUpperCase();
        notesInput.value = form.notes;
        hideOverwriteBar();
        updateEditBadge();
        renderSlots();
        renderRadarAndPreview();
        setStatus("Loaded \"" + item.name + "\" into builder.");
        nameInput.focus();
      });

      const overlayBtn = el("button", { type: "button", class: "btn", "data-act": "overlay", text: "Overlay" });
      overlayBtn.addEventListener("click", async () => {
        overlayKey = "saved:" + item.id;
        overlaySel.value = overlayKey;
        await resolveOverlay();
        renderRadarAndPreview();
      });

      const delBtn = el("button", { type: "button", class: "btn", "data-act": "delete", text: "Delete" });
      delBtn.addEventListener("click", async () => {
        try {
          const resp = await fetch("/api/custom-lineups/" + encodeURIComponent(charKey) + "/" + item.id, {
            method: "DELETE",
            headers: { "X-FFXI-Site": "1" },
          });
          if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            setStatus(err.error || "Could not delete lineup.", true);
            return;
          }
          if (editingId === item.id) {
            editingId = null;
            updateEditBadge();
          }
          if (overlayKey === "saved:" + item.id) {
            overlayKey = "";
            overlayCache = null;
          }
          await fetchSavedLineups();
          setStatus("Deleted \"" + item.name + "\".");
        } catch (e) {
          setStatus("Could not delete lineup.", true);
        }
      });

      return el("article", { class: "cb-saved-card", "data-saved-id": String(item.id) },
        el("div", { class: "cb-saved-head" },
          el("div", {},
            el("strong", { text: item.name }),
            " ",
            el("span", { class: "cb-saved-meta", text: item.job.toUpperCase() + " · You: " + item.your_role }),
            el("div", { class: "small cb-mono cb-saved-fname", text: fname })
          ),
          el("div", { class: "btn-row" }, editBtn, overlayBtn, delBtn)
        ),
        el("ol", { class: "cb-saved-trusts" },
          item.trusts.map((t) => el("li", { text: t }))
        ),
        item.notes ? el("p", { class: "small cb-saved-notes", text: item.notes }) : null
      );
    });

    savedHost.replaceChildren(...cards);
  }

  async function fetchSavedLineups() {
    if (!charKey) return;
    try {
      const resp = await fetch("/api/custom-lineups/" + encodeURIComponent(charKey), {
        cache: "no-store",
        headers: { Accept: "application/json" },
      });
      if (!resp.ok) return;
      const doc = await resp.json();
      savedLineups = Array.isArray(doc.lineups) ? doc.lineups : [];
      rebuildOverlayOptions();
      renderSavedList();
      await resolveOverlay();
      renderRadarAndPreview();
    } catch (e) { /* offline */ }
  }

  function validateForm() {
    const name = nameInput.value.trim();
    const slug = normalizeLineupSlug(slugInput.value, charSlug || charKey, form.job);
    const trusts = form.trusts.map((t) => String(t || "").trim());
    if (!name) return { err: "Enter a lineup name first." };
    if (!slug || !/^[a-z0-9][a-z0-9-]{0,63}$/.test(slug)) {
      return { err: "Slug must be lowercase letters, numbers, and hyphens (e.g. escha-zitah)." };
    }
    if (trusts.some((t) => !t)) return { err: "Pick all 5 trusts in summon order before saving." };
    const dups = findDuplicateTrusts(trusts);
    if (dups.length) return { err: "Remove duplicate trust: " + dups.join(", ") + "." };
    return {
      payload: {
        name,
        job: form.job,
        slug,
        your_role: form.yourRole,
        trusts,
        notes: notesInput.value.trim(),
      },
    };
  }

  async function submitSaveScript(payload, overwrite = false) {
    hideOverwriteBar();
    try {
      const resp = await fetch("/api/scripts/save", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-FFXI-Site": "1" },
        body: JSON.stringify({
          character: charSlug || charKey,
          job: payload.job,
          slug: payload.slug,
          trusts: payload.trusts,
          overwrite,
        }),
      });
      const doc = await resp.json().catch(() => ({}));
      if (resp.status === 409 && doc.exists) {
        pendingOverwrite = payload;
        overwriteMsg.textContent = doc.name + " already exists in your scripts folder. Overwrite it?";
        overwriteBar.hidden = false;
        setStatus("File already exists — confirm overwrite below.", true);
        return;
      }
      if (!resp.ok) {
        setStatus(doc.error || "Could not save Windower script.", true);
        return;
      }
      scriptTextCache.delete(doc.name);
      setStatus("Saved " + doc.name + " to your scripts folder.");
      if (onScriptSaved) await onScriptSaved(doc.name);
    } catch (e) {
      setStatus("Could not reach server to save script.", true);
    }
  }

  nameInput.addEventListener("input", () => {
    form.name = nameInput.value;
    if (!slugTouched) {
      form.slug = slugifyLineupName(form.name);
      slugInput.value = form.slug;
    }
    hideOverwriteBar();
    updateFilenamePreview();
  });

  slugInput.addEventListener("input", () => {
    slugTouched = true;
    form.slug = slugInput.value.trim().toLowerCase();
    hideOverwriteBar();
    updateFilenamePreview();
  });

  jobSelect.addEventListener("change", () => {
    form.job = jobSelect.value;
    youJobBadge.textContent = form.job.toUpperCase();
    hideOverwriteBar();
    updateFilenamePreview();
    renderRadarAndPreview();
  });

  yourRoleSel.addEventListener("change", () => {
    form.yourRole = yourRoleSel.value;
    renderRadarAndPreview();
  });

  notesInput.addEventListener("input", () => {
    form.notes = notesInput.value;
  });

  ascToggle.addEventListener("change", () => {
    if (onToggleAsc) onToggleAsc(ascToggle.checked);
    resolveOverlay().then(renderRadarAndPreview);
  });

  overlaySel.addEventListener("change", async () => {
    overlayKey = overlaySel.value;
    await resolveOverlay();
    renderRadarAndPreview();
  });

  newBtn.addEventListener("click", () => {
    editingId = null;
    slugTouched = false;
    form.name = "";
    form.slug = "";
    form.notes = "";
    form.trusts = ["", "", "", "", ""];
    nameInput.value = "";
    slugInput.value = "";
    notesInput.value = "";
    hideOverwriteBar();
    updateEditBadge();
    renderSlots();
    renderRadarAndPreview();
    setStatus("Started a blank lineup.");
  });

  saveDraftBtn.addEventListener("click", async () => {
    hideOverwriteBar();
    const { payload, err } = validateForm();
    if (err) { setStatus(err, true); return; }
    const isUpdate = editingId !== null;
    const url = isUpdate
      ? "/api/custom-lineups/" + encodeURIComponent(charKey) + "/" + editingId
      : "/api/custom-lineups/" + encodeURIComponent(charKey);
    try {
      const resp = await fetch(url, {
        method: isUpdate ? "PUT" : "POST",
        headers: { "Content-Type": "application/json", "X-FFXI-Site": "1" },
        body: JSON.stringify(payload),
      });
      const doc = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setStatus(doc.error || "Could not save custom lineup.", true);
        return;
      }
      if (doc.lineup && doc.lineup.id) editingId = doc.lineup.id;
      updateEditBadge();
      await fetchSavedLineups();
      setStatus(isUpdate ? "Updated \"" + payload.name + "\"." : "Saved \"" + payload.name + "\" to your database.");
    } catch (e) {
      setStatus("Could not reach server to save lineup.", true);
    }
  });

  saveScriptBtn.addEventListener("click", async () => {
    const { payload, err } = validateForm();
    if (err) { setStatus(err, true); return; }
    await submitSaveScript(payload, false);
  });

  overwriteConfirmBtn.addEventListener("click", async () => {
    if (!pendingOverwrite) return;
    await submitSaveScript(pendingOverwrite, true);
  });

  overwriteCancelBtn.addEventListener("click", () => {
    hideOverwriteBar();
    setStatus("Overwrite cancelled.");
  });

  copyScriptBtn.addEventListener("click", async () => {
    const txt = formatWindowerScript(form.trusts);
    if (!txt) { setStatus("Pick trusts first.", true); return; }
    try {
      await navigator.clipboard.writeText(txt);
      setStatus("Copied Windower script to clipboard.");
    } catch (e) {
      setStatus("Clipboard blocked; copy from the preview box.", true);
    }
  });

  const leftCol = el("div", { class: "cb-col-left" },
    el("div", { class: "cb-meta-grid" },
      el("label", { class: "cb-field cb-field-name" }, el("span", { text: "Lineup name" }), nameInput),
      el("label", { class: "cb-field cb-field-job" }, el("span", { text: "Job" }), jobSelect),
      el("label", { class: "cb-field cb-field-slug" }, el("span", { text: "Filename slug" }), slugInput, fnamePreview),
      el("label", { class: "cb-field cb-field-notes" }, el("span", { text: "Notes (optional)" }), notesInput)
    ),
    el("div", { class: "cb-party-list", "aria-label": "Party list in summon order" },
      el("div", { class: "cb-party-head" },
        el("strong", { text: "Party list (summon order)" }),
        el("span", { class: "small", text: "You stay in slot 1; trusts are called top to bottom (1st → 5th)." })
      ),
      youRow,
      slotsHost,
      dupWarn
    ),
    el("div", { class: "cb-actions" },
      el("div", { class: "btn-row" }, saveDraftBtn, saveScriptBtn, copyScriptBtn),
      statusEl
    ),
    overwriteBar
  );

  const rightCol = el("div", { class: "cb-col-right" },
    el("div", { class: "cb-radar-controls" },
      el("label", { class: "lr-toggle-lbl" }, ascToggle, el("span", { text: "Show Ascension / Celestite" })),
      el("label", { class: "cb-overlay-lbl" }, el("span", { class: "small", text: "Compare overlay" }), overlaySel)
    ),
    radarHost,
    el("div", { class: "cb-preview-wrap" },
      el("span", { class: "small cb-preview-lbl", text: "Windower exec script preview (wait 6 between trusts)" }),
      scriptPre
    )
  );

  root.append(
    el("div", { class: "cb-head" },
      el("div", { class: "cb-head-left" }, headTitle, editBadge),
      newBtn
    ),
    el("p", {
      class: "small cb-sub",
      text: "Build your own 5-trust party in summon order, preview the live 6-axis radar against scripts or generated lineups, save drafts in SQLite, and export directly to your Windower scripts folder.",
    }),
    el("div", { class: "cb-grid" }, leftCol, rightCol),
    el("div", { class: "cb-saved-section" },
      el("div", { class: "cb-saved-title-row" },
        el("h4", { text: "Saved custom lineups" }),
        savedCountEl
      ),
      savedHost
    )
  );

  updateEditBadge();
  updateFilenamePreview();
  rebuildOverlayOptions();
  renderSlots();
  renderRadarAndPreview();
  fetchSavedLineups();

  return {
    element: root,
    refreshPool() {
      renderSlots();
      renderRadarAndPreview();
    },
    setShowAsc(on) {
      ascToggle.checked = Boolean(on);
      resolveOverlay().then(renderRadarAndPreview);
    },
    setScriptsList(files) {
      scriptsList = Array.isArray(files) ? files : [];
      rebuildOverlayOptions();
      resolveOverlay().then(renderRadarAndPreview);
    },
    setGeneratedLineups(list) {
      generatedLineups = Array.isArray(list) ? list : [];
      rebuildOverlayOptions();
      resolveOverlay().then(renderRadarAndPreview);
    },
    loadFromLineup({ name = "", job = "", trusts = [], yourRole = null }) {
      editingId = null;
      slugTouched = false;
      form.name = name || "";
      form.slug = slugifyLineupName(form.name);
      if (job && FFXI_JOB_CODES.includes(job.toLowerCase())) {
        form.job = job.toLowerCase();
      }
      if (yourRole && PLAYER_ROLES.some((r) => r.id === yourRole)) {
        form.yourRole = yourRole;
      } else {
        form.yourRole = defaultPlayerRoleForJob(jobByCode.get(form.job));
      }
      form.trusts = [...(trusts || []).slice(0, 5), "", "", "", "", ""].slice(0, 5);
      form.notes = "";
      nameInput.value = form.name;
      slugInput.value = form.slug;
      jobSelect.value = form.job;
      yourRoleSel.value = form.yourRole;
      youJobBadge.textContent = form.job.toUpperCase();
      notesInput.value = "";
      hideOverwriteBar();
      updateEditBadge();
      renderSlots();
      renderRadarAndPreview();
      setStatus("Loaded lineup into builder.");
      root.scrollIntoView({ behavior: "smooth", block: "start" });
    },
  };
}
