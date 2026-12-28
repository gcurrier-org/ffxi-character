// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
// Hotbars page: XIVHotbar2 grid viewer and surgical editor (v1.6.2).
import { el, initPage, badge, callout } from "../ui.js";
import { fetchJSON, loadRef } from "../lib/data.js";
import {
  FFXI_JOBS,
  JOB_ID_BY_CODE,
  WEAPON_SECTIONS,
  ACTION_TYPES,
  ACTION_TYPE_LABELS,
  TARGET_LABELS,
  isRealJobFile,
  normalizeJobLevels,
  iconCategories,
  iconCategoryOf,
  filterIcons,
  filesUsingBar,
  barFilesLabel,
  generalTabEnv,
  changedDirtyFiles,
  WEAPON_SKILL_ID_BY_SECTION,
  TARGET_OPTIONS,
  defaultTargetFor,
  stanceOptionsFor,
  defaultCharOptions,
  normalizeCharOptions,
  buildRefMaps,
  resolveIconRelPath,
  spellAccess,
  jaAccess,
  effectiveSubLevel,
  formatItemCommand,
  resolveHotbarGrid,
  analyzeWarnings,
} from "../lib/hotbars.js";

const GITHUB_URL = "https://github.com/Technyze/XIVHotbar2";
const POLL_MS = 3000;
const LS_OPTS = (key) => "ffxi.hotbars.opts." + key;

function loadCharOptions(key) {
  try {
    const raw = localStorage.getItem(LS_OPTS(key));
    return raw ? normalizeCharOptions(JSON.parse(raw)) : defaultCharOptions();
  } catch (e) {
    return defaultCharOptions();
  }
}

function saveCharOptions(key, opts) {
  try {
    localStorage.setItem(LS_OPTS(key), JSON.stringify(normalizeCharOptions(opts)));
  } catch (e) { /* ignore storage off */ }
}

async function apiWrite(url, method, body) {
  const res = await fetch(url, {
    method,
    headers: {
      "Content-Type": "application/json",
      "X-FFXI-Site": "1",
      Accept: "application/json",
    },
    body: JSON.stringify(body),
  });
  let doc = null;
  try { doc = await res.json(); } catch (e) { doc = null; }
  return { ok: res.ok, status: res.status, doc };
}

function deepClone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

/** Convert an uploaded local image File to a 40x40 PNG data URL via browser canvas (keeping transparency). */
function convertImageTo40Png(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read image file."));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error("File is not a readable image."));
      img.onload = () => {
        const size = 40;
        const canvas = document.createElement("canvas");
        canvas.width = size;
        canvas.height = size;
        const ctx = canvas.getContext("2d");
        ctx.clearRect(0, 0, size, size);
        const scale = Math.min(size / img.width, size / img.height);
        const w = Math.max(1, Math.round(img.width * scale));
        const h = Math.max(1, Math.round(img.height * scale));
        const x = Math.floor((size - w) / 2);
        const y = Math.floor((size - h) / 2);
        ctx.imageSmoothingEnabled = true;
        ctx.drawImage(img, x, y, w, h);
        resolve(canvas.toDataURL("image/png"));
      };
      img.src = String(reader.result || "");
    };
    reader.readAsDataURL(file);
  });
}


function iconUrl(relPath) {
  return "/api/hotbars/icon?path=" + encodeURIComponent(relPath);
}

initPage("hotbars", async ({ main, char, data, manifest }) => {
  if (!char) {
    main.append(callout("info", "No character selected", "Select a character on the Characters page first."));
    return;
  }

  // Load reference data + character DB data in parallel
  const bagKeys = (manifest && Array.isArray(manifest.files) ? manifest.files : [])
    .map((f) => f && f.key)
    .filter((k) => typeof k === "string" && (k.startsWith("bag.") || k.startsWith("bags.")));

  const [
    refSpells,
    refJa,
    refWs,
    refTrusts,
    secStatus,
    secSpells,
    secAbilities,
    secWs,
    secTrusts,
    bagResults,
  ] = await Promise.all([
    loadRef("spells").catch(() => ({ records: [] })),
    loadRef("job_abilities").catch(() => ({ records: [] })),
    loadRef("weapon_skills").catch(() => ({ records: [] })),
    loadRef("trusts").catch(() => ({ records: [] })),
    data.section("status"),
    data.section("spells"),
    data.section("abilities"),
    data.section("weaponskills"),
    data.section("trusts"),
    Promise.all(bagKeys.map((k) => data.section(k).then((r) => ({ key: k, data: r.data })))),
  ]);

  const refMaps = buildRefMaps({
    spells: refSpells.records || [],
    jobAbilities: refJa.records || [],
    weaponSkills: refWs.records || [],
    trusts: refTrusts.records || [],
  });

  const statusData = secStatus.data || {};
  const jobLevels = normalizeJobLevels(statusData);
  // abilities captures only the last-played main/sub jobs; abilities are judged by level otherwise.
  const abilitiesData = secAbilities.data || {};
  const capMainSrc = (abilitiesData.mainJob && abilitiesData.mainJob.abbr) ? abilitiesData.mainJob : statusData.mainJob;
  const capSubSrc = abilitiesData.mainJob ? abilitiesData.subJob : statusData.subJob;
  const capturedMainJob = capMainSrc && capMainSrc.abbr ? String(capMainSrc.abbr).toUpperCase() : "";
  const capturedSubJob = capSubSrc && capSubSrc.abbr ? String(capSubSrc.abbr).toUpperCase() : "";

  const learnedSpells = new Set(
    [
      ...(Array.isArray(secSpells.data && secSpells.data.spellIds) ? secSpells.data.spellIds : []),
      ...(Array.isArray(secTrusts.data && secTrusts.data.trustIds) ? secTrusts.data.trustIds : []),
    ].map(Number)
  );
  const learnedAbilities = new Set(
    (Array.isArray(secAbilities.data && secAbilities.data.jobAbilityIds) ? secAbilities.data.jobAbilityIds : []).map(Number)
  );
  const learnedWs = new Set();
  for (const wt of (secWs.data && Array.isArray(secWs.data.weaponTypes) ? secWs.data.weaponTypes : [])) {
    for (const id of (Array.isArray(wt.weaponSkillIds) ? wt.weaponSkillIds : [])) {
      learnedWs.add(Number(id));
    }
  }

  // Unique bag items (full Windower en names)
  const bagItemsMap = new Map();
  for (const br of bagResults) {
    const bagName = (br.data && br.data.bag && br.data.bag.name) || br.key.replace(/^bags?\./, "");
    for (const it of (br.data && Array.isArray(br.data.items) ? br.data.items : [])) {
      if (!it || !it.name) continue;
      const k = it.name.toLowerCase();
      if (!bagItemsMap.has(k)) {
        bagItemsMap.set(k, { id: it.id, name: it.name, count: Number(it.count) || 1, bags: [bagName] });
      } else {
        const cur = bagItemsMap.get(k);
        cur.count += Number(it.count) || 1;
        if (!cur.bags.includes(bagName)) cur.bags.push(bagName);
      }
    }
  }
  const bagItems = [...bagItemsMap.values()].sort((a, b) => a.name.localeCompare(b.name));

  // Page state
  const state = {
    serverData: null,
    baseFiles: {}, // filename -> clean disk snapshot from last load/save/rebase
    draftFiles: {}, // filename -> { filename, isGeneral, sha256, readOnly, unrecognized, sections: [...] }
    dirtyFiles: new Set(),
    env: "battle",
    mainJob: (statusData.mainJob && statusData.mainJob.abbr ? statusData.mainJob.abbr.toUpperCase() : "WAR"),
    subJob: (statusData.subJob && statusData.subJob.abbr ? statusData.subJob.abbr.toUpperCase() : ""),
    weapon: "",
    stance: "",
    selected: { env: "battle", bar: 1, slot: 1 },
    editLayerFile: null,
    editLayerSection: null,
    pickerTab: "spells",
    pickerQuery: "",
    iconFilter: "",
    iconCategory: "*",
    fileTab: "job", // "job" | "general"
    unlockedSlots: new Set(), // General tab: job buttons unlocked for overriding
    unlockedBars: new Set(),
    options: loadCharOptions(char.key),
    showOptions: false,
    showFolders: false,
    syncFingerprint: "",
    lastSeenFingerprint: "",
    lastKnownSync: { files: {}, settingsSig: "", iconsSig: "" },
    overwriteOk: {}, // filename -> disk sha256 the user chose to overwrite with the editor version
    conflictChoice: null, // { files: [...] } plain either/or prompt
    savingInProgress: false,
    editorDraft: null, // { key: "file::section::env::bar::slot", file, dirtyFields: { type?, action?, target?, title?, icon? } }
    weaponAutoApplied: false,
    diskChangedBanner: false,
    statusMsg: null, // { kind, text }
    modal: null,
  };

  function findFileKey(wantName) {
    const low = String(wantName || "").toLowerCase();
    return Object.keys(state.draftFiles).find((k) => k.toLowerCase() === low) || null;
  }

  function getGeneralFile() {
    const k = findFileKey("General.lua");
    return k ? state.draftFiles[k] : null;
  }

  function getJobFile() {
    const k = findFileKey(state.mainJob + ".lua");
    return k ? state.draftFiles[k] : null;
  }

  function _tagOrigLines(info) {
    const cloned = deepClone(info);
    for (const sec of cloned.sections || []) {
      for (const ent of sec.entries || []) {
        ent.origLine = ent.line;
      }
    }
    return cloned;
  }

  function _maybeApplyEquippedWeapon(doc) {
    if (state.weaponAutoApplied) return;
    if (!doc || !doc.config || !doc.config.valid || !doc.characterDirExists || !doc.files || !Object.keys(doc.files).length) return;
    state.weaponAutoApplied = true;
    if (state.weapon) return;
    const settings = doc && doc.settings;
    const eq = doc && doc.equippedWeapon;
    if (!settings || !settings.enableWeaponSwitching || !eq || !eq.weapon) return;
    if (String(eq.job || "").toUpperCase() !== state.mainJob) return;
    const jf = getJobFile();
    if (!jf || !Array.isArray(jf.sections)) return;
    if (jf.sections.some((s) => s && s.name === eq.weapon)) {
      state.weapon = eq.weapon;
    }
  }

  function initDraftsFromServer(doc) {
    state.serverData = doc;
    state.baseFiles = {};
    state.draftFiles = {};
    state.dirtyFiles.clear();
    state.diskChangedBanner = false;
    const sync = doc.sync || {};
    const fp = sync.fingerprint || "";
    state.syncFingerprint = fp;
    state.lastSeenFingerprint = fp;
    state.lastKnownSync = {
      files: { ...(sync.files || {}) },
      settingsSig: sync.settingsSig || "",
      iconsSig: sync.iconsSig || "",
    };
    state.overwriteOk = {};
    const files = doc.files || {};
    for (const [fn, info] of Object.entries(files)) {
      state.baseFiles[fn] = _tagOrigLines(info);
      state.draftFiles[fn] = _tagOrigLines(info);
    }
    // If current mainJob has no file yet, pick the first available job file if any
    if (!getJobFile()) {
      const firstJob = Object.keys(state.draftFiles).find((fn) => isRealJobFile(fn));
      if (firstJob) state.mainJob = firstJob.replace(/\.lua$/i, "").toUpperCase();
    }
    _maybeApplyEquippedWeapon(doc);
    // Validate stance for current main/sub
    const st = stanceOptionsFor(state.mainJob, state.subJob, getJobFile());
    if (!st.options.includes(state.stance)) state.stance = "";
  }

  async function loadFromServer() {
    const doc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
    initDraftsFromServer(doc);
    renderAll();
  }

  function setStatus(kind, text) {
    state.statusMsg = text ? { kind, text } : null;
    renderAll();
  }

  function getOrCreateSection(fileObj, secName) {
    if (!fileObj.sections) fileObj.sections = [];
    let sec = fileObj.sections.find((s) => s.name === secName);
    if (!sec) {
      sec = { name: secName, openLine: null, closeLine: null, quote: "'", entries: [] };
      fileObj.sections.push(sec);
    }
    return sec;
  }

  function slotEntriesInSection(sec, env, bar, slot) {
    if (!sec || !Array.isArray(sec.entries)) return [];
    const out = [];
    for (let i = 0; i < sec.entries.length; i++) {
      const e = sec.entries[i];
      if (e.env === env && e.bar === bar && e.slot === slot) {
        out.push({ entry: e, index: i });
      }
    }
    return out;
  }

  function replaceSlotStackInSection(fileObj, secName, env, bar, slot, newEntries) {
    const sec = getOrCreateSection(fileObj, secName);
    // Find first existing index for this slot so replacements stay in place
    let firstIdx = -1;
    const kept = [];
    for (let i = 0; i < sec.entries.length; i++) {
      const e = sec.entries[i];
      if (e.env === env && e.bar === bar && e.slot === slot) {
        if (firstIdx === -1) firstIdx = kept.length;
      } else {
        kept.push(e);
      }
    }
    const normalized = newEntries.map((e) => ({
      ...e,
      env,
      envRaw: e.envRaw || env,
      bar,
      slot,
      slotKey: (e.envRaw || env) + " " + bar + " " + slot,
      section: secName,
    }));
    if (firstIdx === -1) {
      kept.push(...normalized);
    } else {
      kept.splice(firstIdx, 0, ...normalized);
    }
    sec.entries = kept;
    state.dirtyFiles.add(fileObj.filename);
    state.editorDraft = null;
  }

  // Job tab: a job button placed on a slot that General.lua fills is saved but hidden in game.
  function hiddenUnderGeneralWarning(fileObj, env, bar, slot) {
    if (!fileObj || fileObj.isGeneral || String(fileObj.filename).toLowerCase() === "general.lua") return "";
    const gf = getGeneralFile();
    if (!gf) return "";
    const root = (gf.sections || []).find((x) => x.name === "Root");
    if (!root) return "";
    const hit = (root.entries || []).some((e) => e && e.env === env && Number(e.bar) === Number(bar) && Number(e.slot) === Number(slot));
    return hit ? "General.lua defines " + env + " bar " + bar + " slot " + slot + ", so this " + fileObj.filename + " button is hidden in game (job files cannot override General)." : "";
  }

  function moveOrSwapSlot(targetEnv, targetBar, targetSlot, swapMode) {
    const src = state.selected;
    if (src.env === targetEnv && src.bar === targetBar && src.slot === targetSlot) return;
    const fileObj = state.draftFiles[state.editLayerFile];
    if (!fileObj || fileObj.readOnly) return;
    const sec = (fileObj.sections || []).find((s) => s.name === state.editLayerSection);
    if (!sec) return;
    const srcItems = slotEntriesInSection(sec, src.env, src.bar, src.slot).map((x) => deepClone(x.entry));
    if (!srcItems.length) return;
    const dstItems = slotEntriesInSection(sec, targetEnv, targetBar, targetSlot).map((x) => deepClone(x.entry));

    // Clear src, write to dst
    replaceSlotStackInSection(fileObj, sec.name, src.env, src.bar, src.slot, swapMode ? dstItems.map((e) => ({ ...e, envRaw: src.env })) : []);
    replaceSlotStackInSection(fileObj, sec.name, targetEnv, targetBar, targetSlot, srcItems.map((e) => ({ ...e, envRaw: targetEnv })));
    state.env = targetEnv;
    state.selected = { env: targetEnv, bar: targetBar, slot: targetSlot };
    const base = (swapMode ? "Swapped " : "Moved ") + src.env + " " + src.bar + "-" + src.slot + " -> " + targetEnv + " " + targetBar + "-" + targetSlot + " (unsaved).";
    const warn = hiddenUnderGeneralWarning(fileObj, targetEnv, targetBar, targetSlot);
    const warnSrc = swapMode ? hiddenUnderGeneralWarning(fileObj, src.env, src.bar, src.slot) : "";
    setStatus(warn || warnSrc ? "warn" : "info", base + (warn ? " " + warn : "") + (warnSrc ? " " + warnSrc : ""));
  }

  function sameFileHashes(a, b) {
    const ka = Object.keys(a || {});
    const kb = Object.keys(b || {});
    if (ka.length !== kb.length) return false;
    for (const k of ka) {
      if ((a[k] || "") !== (b[k] || "")) return false;
    }
    return true;
  }

  function _diskShaToken(diskHashes, fn) {
    return Object.prototype.hasOwnProperty.call(diskHashes || {}, fn) ? (diskHashes[fn] || "") : "__DELETED__";
  }

  function hasUnackedDirtyConflict(diskHashes) {
    return [...state.dirtyFiles].some((fn) => {
      const baseSha = (state.baseFiles[fn] && state.baseFiles[fn].sha256) || "";
      const diskSha = _diskShaToken(diskHashes, fn);
      if (diskSha === baseSha) return false;
      if (Object.prototype.hasOwnProperty.call(state.overwriteOk, fn) && state.overwriteOk[fn] === diskSha) {
        return false;
      }
      return true;
    });
  }

  // Merge non-dirty server updates (icons, settings, scripts, clean files) without disturbing dirty drafts;
  // also re-checks unacked dirty-file changes so creating a job file or merging never swallows a pending conflict.
  function mergeCleanFromServerDoc(doc) {
    if (!doc) return;
    if (state.serverData) {
      state.serverData.settings = doc.settings;
      state.serverData.customIcons = doc.customIcons;
      state.serverData.customIconFolders = doc.customIconFolders;
      state.serverData.scripts = doc.scripts;
      state.serverData.sync = doc.sync;
      state.serverData.equippedWeapon = doc.equippedWeapon;
      state.serverData.files = doc.files;
    } else {
      state.serverData = doc;
    }
    const diskFiles = doc.files || {};
    for (const [fn, info] of Object.entries(diskFiles)) {
      if (!state.dirtyFiles.has(fn)) {
        state.baseFiles[fn] = _tagOrigLines(info);
        state.draftFiles[fn] = _tagOrigLines(info);
      }
    }
    for (const fn of Object.keys(state.draftFiles)) {
      if (!state.dirtyFiles.has(fn) && !(fn in diskFiles)) {
        delete state.baseFiles[fn];
        delete state.draftFiles[fn];
      }
    }
    const sync = doc.sync || {};
    const fp = sync.fingerprint || "";
    const diskHashes = sync.files || {};
    state.syncFingerprint = fp;
    state.lastSeenFingerprint = fp;
    state.lastKnownSync = {
      files: { ...diskHashes },
      settingsSig: sync.settingsSig || "",
      iconsSig: sync.iconsSig || "",
    };
    state.diskChangedBanner = hasUnackedDirtyConflict(diskHashes);
  }

  function renderAllPreservingFocus() {
    const active = document.activeElement;
    const activeTag = active ? active.tagName : null;
    const activeLabel = (active && (activeTag === "INPUT" || activeTag === "SELECT" || activeTag === "TEXTAREA") && main.contains(active))
      ? active.getAttribute("aria-label")
      : null;
    let selStart = null;
    let selEnd = null;
    if (activeLabel && typeof active.selectionStart === "number") {
      selStart = active.selectionStart;
      selEnd = active.selectionEnd;
    }
    renderAll();
    if (activeLabel) {
      const elFocus = main.querySelector(activeTag.toLowerCase() + '[aria-label="' + activeLabel + '"]');
      if (elFocus) {
        elFocus.focus({ preventScroll: true });
        if (selStart !== null && typeof elFocus.setSelectionRange === "function") {
          try { elFocus.setSelectionRange(selStart, selEnd); } catch (e) { /* unsupported on input type */ }
        }
      }
    }
  }

  // Drop the editor's unsaved edits for the given files and take the disk versions.
  function loadDiskVersions(files, freshDoc) {
    const diskFiles = (freshDoc && freshDoc.files) || (state.serverData && state.serverData.files) || {};
    for (const fn of files) {
      state.dirtyFiles.delete(fn);
      delete state.overwriteOk[fn];
      if (diskFiles[fn]) {
        state.baseFiles[fn] = _tagOrigLines(diskFiles[fn]);
        state.draftFiles[fn] = _tagOrigLines(diskFiles[fn]);
      } else {
        delete state.baseFiles[fn];
        delete state.draftFiles[fn];
      }
      if (state.editorDraft && state.editorDraft.file === fn) state.editorDraft = null;
    }
  }

  function buildConflictBannerNode() {
    if (!state.diskChangedBanner) return null;
    const diskHashes = (state.lastKnownSync && state.lastKnownSync.files) || {};
    const changed = changedDirtyFiles([...state.dirtyFiles], state.baseFiles, diskHashes).filter((fn) => state.overwriteOk[fn] !== _diskShaToken(diskHashes, fn));
    const names = changed.length ? changed.join(", ") : "A hotbar file";
    return el("div", { class: "callout warn htb-banner", role: "alertdialog", "aria-label": "Hotbar file changed on disk" },
      el("div", {},
        el("strong", { text: "Hotbar file changed on disk" }),
        el("p", { text: names + " changed outside the editor (for example by XIVHotbar2 in game) while you have unsaved edits. Choose one: keep the editor's version and overwrite the file, or load the disk file and drop the editor's unsaved edits." })
      ),
      el("div", { class: "htb-btn-row" },
        el("button", {
          type: "button",
          class: "btn htb-btn-primary",
          text: "Keep editor version (overwrite file)",
          onclick: () => {
            for (const fn of changed) state.overwriteOk[fn] = _diskShaToken(diskHashes, fn);
            state.diskChangedBanner = false;
            renderConflictBanner();
            openSaveModal();
          },
        }),
        el("button", {
          type: "button",
          class: "btn",
          text: "Load disk file (drop my edits)",
          onclick: async () => {
            let freshDoc = null;
            try { freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key)); } catch (e) { freshDoc = null; }
            if (freshDoc) mergeCleanFromServerDoc(freshDoc);
            loadDiskVersions(changed, freshDoc);
            state.diskChangedBanner = false;
            setStatus("info", "Loaded the disk version of " + names + "; the editor's unsaved edits to it were dropped.");
          },
        })
      )
    );
  }

  function renderConflictBanner() {
    const host = main.querySelector("#htb-conflict-host");
    if (!host) {
      renderAllPreservingFocus();
      return;
    }
    const node = buildConflictBannerNode();
    if (node) host.replaceChildren(node);
    else host.replaceChildren();
  }

  // Live sync watcher (handles each fingerprint once; per-dirty-file conflict ack; non-disruptive banner & quiet merges)
  let pollTimer = null;
  async function checkLiveSync() {
    if (document.hidden || state.savingInProgress || !state.serverData || !state.serverData.config || !state.serverData.config.valid) return;
    try {
      const st = await fetchJSON("/api/hotbars/state?character=" + encodeURIComponent(char.key));
      if (!st || !st.fingerprint) return;
      if (st.fingerprint === state.lastSeenFingerprint) return;

      const diskHashes = st.files || {};
      const prevSync = state.lastKnownSync || { files: {}, settingsSig: "", iconsSig: "" };
      const unackedDirtyChanged = hasUnackedDirtyConflict(diskHashes);

      const nonDirtyChanged =
        (st.settingsSig || "") !== (prevSync.settingsSig || "") ||
        (st.iconsSig || "") !== (prevSync.iconsSig || "") ||
        Object.keys({ ...prevSync.files, ...diskHashes }).some(
          (fn) => !state.dirtyFiles.has(fn) && (diskHashes[fn] || "") !== (prevSync.files[fn] || "")
        );

      state.lastSeenFingerprint = st.fingerprint;
      state.lastKnownSync = {
        files: { ...diskHashes },
        settingsSig: st.settingsSig || "",
        iconsSig: st.iconsSig || "",
      };

      if (state.dirtyFiles.size === 0) {
        const freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
        const draftFile = state.editorDraft && state.editorDraft.file;
        const draftFileChanged = Boolean(
          draftFile && _diskShaToken(diskHashes, draftFile) !== _diskShaToken(prevSync.files, draftFile)
        );
        initDraftsFromServer(freshDoc);
        if (draftFileChanged) {
          state.statusMsg = {
            kind: "warn",
            text: draftFile + " changed on disk while you have uncommitted Slot Editor edits. Review your form before clicking Update slot.",
          };
        } else {
          state.statusMsg = { kind: "info", text: "Hotbar files updated on disk — refreshed automatically." };
        }
        renderAllPreservingFocus();
        return;
      }

      if (nonDirtyChanged) {
        // Quietly absorb icons, settings.xml, scripts, or non-dirty .lua changes without losing unsaved edits or typed input
        const freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
        const draftFile = state.editorDraft && state.editorDraft.file;
        const draftFileChanged = Boolean(
          draftFile && !state.dirtyFiles.has(draftFile) && _diskShaToken(diskHashes, draftFile) !== _diskShaToken(prevSync.files, draftFile)
        );
        mergeCleanFromServerDoc(freshDoc);
        if (draftFileChanged) {
          state.statusMsg = {
            kind: "warn",
            text: draftFile + " changed on disk while you have uncommitted Slot Editor edits. Review your form before clicking Update slot.",
          };
        }
        if (!state.modal) {
          renderAllPreservingFocus();
        }
      }

      if (unackedDirtyChanged && !state.diskChangedBanner) {
        state.diskChangedBanner = true;
        renderConflictBanner();
      }
    } catch (e) { /* ignore transient poll errors */ }
  }
  pollTimer = setInterval(checkLiveSync, POLL_MS);
  window.addEventListener("beforeunload", () => { if (pollTimer) clearInterval(pollTimer); });

  // Build Missing Addon screen
  function renderMissingAddon(cfg) {
    const cardEl = el("section", { class: "card htb-setup-card" },
      el("h2", { text: "XIVHotbar2 Not Found" }),
      el("p", { text: "XIVHotbar2 needs to be installed in Windower 4 before you can use the Hotbars editor. The rest of FFXI Character Info works normally without it." }),
      el("div", { class: "callout info" },
        el("strong", { text: "Install note" }),
        el("p", { text: "When you download the zip from GitHub, it unpacks as XIVHotbar2-main. Rename that folder to XIVHotbar2 inside Windower4\\addons\\." })
      ),
      el("div", { class: "htb-btn-row" },
        el("a", {
          class: "btn htb-btn-primary",
          href: GITHUB_URL,
          target: "_blank",
          rel: "noopener noreferrer",
          text: "Open XIVHotbar2 on GitHub",
        }),
        el("button", {
          type: "button",
          class: "btn",
          text: "Check again",
          onclick: async () => {
            await loadFromServer();
          },
        })
      ),
      renderFolderSettingsForm(cfg)
    );
    main.replaceChildren(cardEl);
  }

  function renderFolderSettingsForm(cfg) {
    const inputHtb = el("input", {
      type: "text",
      class: "htb-input",
      placeholder: "Auto-detect beside CharacterInfo (leave blank) or paste XIVHotbar2 folder path",
      value: (cfg && cfg.configured ? cfg.hotbarsDir : "") || "",
      "aria-label": "XIVHotbar2 folder path",
    });
    const inputScr = el("input", {
      type: "text",
      class: "htb-input",
      placeholder: "Windower4\\scripts folder path (optional, for script picker)",
      value: (cfg && cfg.scriptsDir) || "",
      "aria-label": "Windower scripts folder path",
    });
    const msgEl = el("p", { class: "htb-help" });
    const saveBtn = el("button", {
      type: "button",
      class: "btn",
      text: "Save folders",
      onclick: async () => {
        const r1 = await apiWrite("/api/hotbars/config", "PUT", { hotbars_dir: inputHtb.value.trim() });
        if (!r1.ok) {
          msgEl.textContent = "Hotbars folder error: " + ((r1.doc && r1.doc.error) || r1.status);
          return;
        }
        if (inputScr.value.trim() !== ((cfg && cfg.scriptsDir) || "")) {
          const r2 = await apiWrite("/api/scripts/config", "PUT", { scripts_dir: inputScr.value.trim() });
          if (!r2.ok) {
            msgEl.textContent = "Scripts folder error: " + ((r2.doc && r2.doc.error) || r2.status);
            return;
          }
        }
        state.showFolders = false;
        await loadFromServer();
      },
    });
    const clearBtn = el("button", {
      type: "button",
      class: "btn",
      text: "Reset to auto-detect",
      onclick: async () => {
        inputHtb.value = "";
        await apiWrite("/api/hotbars/config", "PUT", { hotbars_dir: "" });
        state.showFolders = false;
        await loadFromServer();
      },
    });

    return el("div", { class: "htb-folder-box" },
      el("h3", { text: "Folder Settings" }),
      el("p", { class: "htb-help", text: cfg && cfg.valid ? ("Using XIVHotbar2 at: " + cfg.hotbarsDir + " (" + cfg.source + ")") : "Auto-detection looks for XIVHotbar2 beside CharacterInfo / Windower4." }),
      el("label", { class: "htb-field" }, el("span", { text: "XIVHotbar2 folder (hotbarsDir)" }), inputHtb),
      el("label", { class: "htb-field" }, el("span", { text: "Windower scripts folder (scriptsDir)" }), inputScr),
      el("div", { class: "htb-btn-row" }, saveBtn, clearBtn),
      msgEl
    );
  }

  function renderMissingCharFolder(doc) {
    const jobSel = el("select", { class: "htb-select", "aria-label": "Initial job file" },
      FFXI_JOBS.map((j) => el("option", { value: j, selected: j === state.mainJob ? "selected" : null, text: j }))
    );
    const cardEl = el("section", { class: "card htb-setup-card" },
      el("h2", { text: "No Hotbar Folder for " + char.name }),
      el("p", { text: "XIVHotbar2 is installed, but " + char.name + " does not have a hotbar folder yet." }),
      el("div", { class: "htb-btn-row" },
        el("label", { class: "htb-inline-field" }, el("span", { text: "Starter job file:" }), jobSel),
        el("button", {
          type: "button",
          class: "btn htb-btn-primary",
          text: "Create character hotbar folder",
          onclick: async () => {
            const r = await apiWrite("/api/hotbars/create-character", "POST", {
              character: char.key,
              mainJob: jobSel.value,
            });
            if (!r.ok) {
              setStatus("warn", "Could not create folder: " + ((r.doc && r.doc.error) || r.status));
              return;
            }
            state.mainJob = jobSel.value;
            await loadFromServer();
            setStatus("info", "Created " + (r.doc.created || []).join(", ") + ". Run //htb reload in game after editing.");
          },
        })
      ),
      state.showFolders ? renderFolderSettingsForm(doc.config) : null
    );
    main.replaceChildren(cardEl);
  }

  // Preview & Save Modal (plain either/or when the file changed on disk; hash-bound preview/save)
  async function openSaveModal() {
    const dirty = [...state.dirtyFiles];
    if (!dirty.length) return;
    let freshDoc = null;
    try {
      freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
      mergeCleanFromServerDoc(freshDoc);
    } catch (e) { /* fall back to local state if fetch fails */ }

    const diskFiles = (freshDoc && freshDoc.files) || {};
    const pending = [];
    for (const fn of dirty) {
      const baseFile = state.baseFiles[fn];
      const diskFile = diskFiles[fn] || null;
      const baseSha = (baseFile && baseFile.sha256) || "";
      const diskSha = diskFile ? (diskFile.sha256 || "") : (freshDoc ? "__DELETED__" : baseSha);
      if (diskSha !== baseSha && state.overwriteOk[fn] !== diskSha) pending.push(fn);
    }
    if (pending.length) {
      state.modal = null;
      state.conflictChoice = { files: pending, freshDoc };
      state.diskChangedBanner = false;
      renderAll();
      return;
    }

    const previews = [];
    for (const fn of dirty) {
      const f = state.draftFiles[fn];
      if (!f || f.readOnly) {
        previews.push({ filename: fn, readOnly: true, error: "File is read-only (unrecognized Lua)." });
        continue;
      }
      const baseFile = state.baseFiles[fn] || f;
      const diskFile = diskFiles[fn] || null;
      const diskChanged = Boolean(freshDoc && (diskFile ? (diskFile.sha256 || "") : "__DELETED__") !== (baseFile.sha256 || ""));
      if (diskFile && diskFile.readOnly) {
        previews.push({ filename: fn, readOnly: true, error: "The new disk version contains unrecognized Lua and is read-only." });
        continue;
      }
      // Editor version as-is; when overwriting, bind to the disk hash the user chose to overwrite.
      const sectionsToPreview = f.sections;
      const expectedSha = diskChanged ? (diskFile ? (diskFile.sha256 || "") : "") : (baseFile.sha256 || "");

      const previewBody = {
        character: char.key,
        filename: fn,
        expectedSha256: expectedSha,
        sections: sectionsToPreview,
      };
      // Overwrite: rebuild the editor version from the base the editor loaded.
      if (diskChanged) previewBody.baseSha256 = baseFile.sha256 || "";
      const r = await apiWrite("/api/hotbars/preview", "POST", previewBody);
      if (!r.ok) {
        previews.push({ filename: fn, error: (r.doc && r.doc.message) || (r.doc && r.doc.error) || ("HTTP " + r.status) });
      } else {
        previews.push({
          ...r.doc,
          previewSha256: r.doc.sha256 || expectedSha,
          sectionsToSave: sectionsToPreview,
          diskChanged,
          baseSha256: diskChanged ? (baseFile.sha256 || "") : null,
        });
      }
    }
    state.modal = { kind: "save", previews, saving: false, error: "" };
    renderAll();
  }

  function renderConflictChoice() {
    const c = state.conflictChoice;
    if (!c) return null;
    const names = c.files.join(", ");
    return el("div", { class: "htb-modal-backdrop", role: "dialog", "aria-modal": "true", "aria-label": "File changed on disk" },
      el("div", { class: "htb-modal card" },
        el("h3", { text: "File changed on disk" }),
        el("p", { text: names + " changed outside the editor since you started editing. Choose one:" }),
        el("ul", { class: "htb-help" },
          el("li", { text: "Keep the editor's version: the preview shows your version, and saving overwrites the disk file (a dated backup is kept)." }),
          el("li", { text: "Load the disk file: the editor's unsaved edits to " + names + " are dropped." })
        ),
        el("div", { class: "htb-btn-row" },
          el("button", {
            type: "button",
            class: "btn htb-btn-primary",
            text: "Keep editor version (overwrite file)",
            onclick: () => {
              const diskFiles = (c.freshDoc && c.freshDoc.files) || {};
              for (const fn of c.files) state.overwriteOk[fn] = diskFiles[fn] ? (diskFiles[fn].sha256 || "") : "__DELETED__";
              state.conflictChoice = null;
              openSaveModal();
            },
          }),
          el("button", {
            type: "button",
            class: "btn",
            text: "Load disk file (drop my edits)",
            onclick: () => {
              loadDiskVersions(c.files, c.freshDoc);
              state.conflictChoice = null;
              setStatus("info", "Loaded the disk version of " + names + "; the editor's unsaved edits to it were dropped.");
            },
          }),
          el("button", { type: "button", class: "btn", text: "Cancel", onclick: () => { state.conflictChoice = null; renderAll(); } })
        )
      )
    );
  }

  function renderModal() {
    if (!state.modal) return null;
    if (state.modal.kind === "newJob") {
      const existingJobs = new Set(Object.keys(state.draftFiles).map((f) => f.replace(/\.lua$/i, "").toUpperCase()));
      const avail = FFXI_JOBS.filter((j) => !existingJobs.has(j));
      const sel = el("select", { class: "htb-select", "aria-label": "Job code" },
        avail.map((j) => el("option", { value: j, text: j }))
      );
      const errP = el("p", { class: "htb-err", text: state.modal.error || "" });
      return el("div", { class: "htb-modal-backdrop", role: "dialog", "aria-modal": "true" },
        el("div", { class: "htb-modal card" },
          el("h3", { text: "Create New Job Hotbar File" }),
          avail.length
            ? el("label", { class: "htb-field" }, el("span", { text: "Job" }), sel)
            : el("p", { text: "All 22 job files already exist." }),
          errP,
          el("div", { class: "htb-btn-row" },
            avail.length ? el("button", {
              type: "button",
              class: "btn htb-btn-primary",
              text: "Create " + (avail[0] || "") + ".lua",
              onclick: async () => {
                const job = sel.value;
                const r = await apiWrite("/api/hotbars/create-job", "POST", { character: char.key, job });
                if (!r.ok) {
                  state.modal.error = (r.doc && r.doc.error) || ("HTTP " + r.status);
                  renderAll();
                  return;
                }
                state.modal = null;
                state.mainJob = job;
                const freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
                mergeCleanFromServerDoc(freshDoc);
                state.editLayerFile = null;
                setStatus("info", "Created " + job + ".lua (LF, UTF-8 without BOM).");
              },
            }) : null,
            el("button", { type: "button", class: "btn", text: "Cancel", onclick: () => { state.modal = null; renderAll(); } })
          )
        )
      );
    }

    if (state.modal.kind === "save") {
      const m = state.modal;
      const diffBlocks = m.previews.map((p) => {
        if (p.error) {
          return el("div", { class: "htb-diff-file" },
            el("h4", { text: p.filename }),
            el("p", { class: "htb-err", text: p.error })
          );
        }
        const pre = el("pre", { class: "htb-diff-pre" });
        if (!p.diff || !p.diff.length) {
          pre.append(el("span", { class: "htb-diff-ctx", text: "(No line changes)" }));
        } else {
          for (const ln of p.diff) {
            const cls = ln.startsWith("+") && !ln.startsWith("+++")
              ? "htb-diff-add"
              : (ln.startsWith("-") && !ln.startsWith("---") ? "htb-diff-del" : "htb-diff-ctx");
            pre.append(el("span", { class: cls, text: ln + "\n" }));
          }
        }
        const rebaseNotes = [];
        if (p.diskChanged) {
          rebaseNotes.push(el("div", { class: "callout warn" },
            el("strong", { text: "Overwriting the newer disk version" }),
            el("p", { text: "You chose to keep the editor's version. Saving replaces " + p.filename + " on disk with the editor's version; the diff below is against the current disk file, and a dated backup is kept." })
          ));
        }
        return el("div", { class: "htb-diff-file" },
          el("h4", { text: p.filename + " (+" + p.addedLines + " / -" + p.removedLines + ")" }),
          ...rebaseNotes,
          pre
        );
      });

      const canConfirm = m.previews.some((p) => !p.error && !p.readOnly);

      return el("div", { class: "htb-modal-backdrop", role: "dialog", "aria-modal": "true" },
        el("div", { class: "htb-modal htb-modal-wide card" },
          el("h3", { text: "Preview Changes & Save" }),
          el("p", { class: "htb-help", text: "Only changed lines are rewritten against the previewed disk version. A dated backup is saved in _backups/ before writing. Nothing is sent to the game." }),
          el("div", { class: "htb-diff-scroll" }, ...diffBlocks),
          m.error ? el("p", { class: "htb-err", text: m.error }) : null,
          el("div", { class: "htb-btn-row" },
            canConfirm ? el("button", {
              type: "button",
              class: "btn htb-btn-primary",
              disabled: m.saving ? "disabled" : null,
              text: m.saving ? "Saving…" : "Save changes",
              onclick: async () => {
                m.saving = true;
                m.error = "";
                state.savingInProgress = true;
                renderAll();
                const savedNames = [];
                try {
                  for (const p of m.previews) {
                    if (p.error || p.readOnly || p.saved) continue;
                    const sectionsToSave = p.sectionsToSave || (state.draftFiles[p.filename] && state.draftFiles[p.filename].sections) || [];
                    const expectedSha = p.previewSha256 != null ? p.previewSha256 : ((state.baseFiles[p.filename] && state.baseFiles[p.filename].sha256) || "");
                    const saveBody = {
                      character: char.key,
                      filename: p.filename,
                      expectedSha256: expectedSha,
                      sections: sectionsToSave,
                    };
                    if (p.diskChanged) saveBody.baseSha256 = p.baseSha256 || "";
                    const r = await apiWrite("/api/hotbars/save", "POST", saveBody);
                    if (!r.ok) {
                      m.saving = false;
                      try {
                        const freshFail = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
                        mergeCleanFromServerDoc(freshFail);
                      } catch (e) { /* ignore refresh error */ }
                      if (r.status === 409) {
                        m.error = p.filename + " changed again on disk after preview. Close and reopen Save to choose again.";
                        state.diskChangedBanner = true;
                      } else {
                        m.error = "Save failed for " + p.filename + ": " + ((r.doc && r.doc.error) || r.status);
                      }
                      renderAll();
                      return;
                    }
                    // Reload freshly-parsed file from disk & absorb concurrent clean changes
                    p.saved = true;
                    savedNames.push(p.filename);
                    state.dirtyFiles.delete(p.filename);
                    delete state.overwriteOk[p.filename];
                    try {
                      const freshAfter = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
                      mergeCleanFromServerDoc(freshAfter);
                    } catch (e) {
                      if (state.draftFiles[p.filename]) {
                        state.draftFiles[p.filename].sha256 = r.doc.sha256 || "";
                        state.draftFiles[p.filename].sections = deepClone(sectionsToSave);
                        state.baseFiles[p.filename] = deepClone(state.draftFiles[p.filename]);
                      }
                    }
                  }
                  const skippedNames = m.previews.filter((p) => !p.saved).map((p) => p.filename);
                  state.modal = null;
                  const freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
                  mergeCleanFromServerDoc(freshDoc);
                  if (!hasUnackedDirtyConflict((freshDoc && freshDoc.sync && freshDoc.sync.files) || {})) {
                    state.diskChangedBanner = false;
                  }
                  if (skippedNames.length > 0) {
                    setStatus("warn", "Saved " + savedNames.join(", ") + ". Not saved (still dirty): " + skippedNames.join(", ") + ". Run //htb reload in game to apply saved changes.");
                  } else {
                    setStatus("info", "Saved " + savedNames.join(", ") + ". Run //htb reload in game to apply your changes.");
                  }
                } catch (e) {
                  m.saving = false;
                  m.error = "Save failed: " + ((e && e.message) || String(e));
                  renderAll();
                } finally {
                  state.savingInProgress = false;
                }
              },
            }) : null,
            el("button", { type: "button", class: "btn", text: "Close", onclick: () => { state.modal = null; renderAll(); } })
          )
        )
      );
    }

    if (state.modal.kind === "addIcon") {
      const m = state.modal;
      const nameInput = el("input", {
        type: "text",
        class: "htb-input",
        placeholder: "e.g. my_macro",
        value: m.name || "",
        "aria-label": "Custom icon name",
      });
      nameInput.addEventListener("input", () => { m.name = nameInput.value; });
      const fileInput = el("input", { type: "file", accept: "image/*", class: "htb-file-input", "aria-label": "Choose image file" });
      fileInput.addEventListener("change", async () => {
        const f = fileInput.files && fileInput.files[0];
        if (!f) return;
        try {
          m.pngDataUrl = await convertImageTo40Png(f);
          if (!m.name) {
            m.name = f.name.replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]+/g, "_").slice(0, 40);
          }
          m.error = "";
        } catch (e) {
          m.error = e.message || "Could not convert image.";
        }
        renderAll();
      });

      return el("div", { class: "htb-modal-backdrop", role: "dialog", "aria-modal": "true" },
        el("div", { class: "htb-modal card" },
          el("h3", { text: "Add Custom Icon" }),
          el("p", { class: "htb-help", text: "Converts a local image to a 40×40 PNG keeping transparency, and saves it to images/icons/custom/ without overwriting existing icons." }),
          el("label", { class: "htb-field" }, el("span", { text: "Local image" }), fileInput),
          m.pngDataUrl ? el("div", { class: "htb-icon-preview-row" },
            el("img", { src: m.pngDataUrl, alt: "40x40 PNG preview", class: "htb-icon-preview-img" }),
            el("span", { class: "htb-help", text: "40×40 PNG preview" })
          ) : null,
          el("label", { class: "htb-field" }, el("span", { text: "Icon name (no .png)" }), nameInput),
          (() => {
            const cats = Array.isArray(m.categories) ? m.categories : [];
            const catSel = el("select", { class: "htb-select", "aria-label": "Icon category folder" },
              [el("option", { value: "", selected: !m.category ? "selected" : null, text: "Top-level (images/icons/custom)" })].concat(
                cats.filter((c) => c).map((c) => el("option", { value: c, selected: c === m.category ? "selected" : null, text: c.split("/").join(" / ") }))
              )
            );
            catSel.addEventListener("change", () => { m.category = catSel.value; });
            return el("label", { class: "htb-field" }, el("span", { text: "Save into category" }), catSel);
          })(),
          m.error ? el("p", { class: "htb-err", text: m.error }) : null,
          el("div", { class: "htb-btn-row" },
            el("button", {
              type: "button",
              class: "btn htb-btn-primary",
              disabled: !m.pngDataUrl ? "disabled" : null,
              text: "Save icon",
              onclick: async () => {
                const r = await apiWrite("/api/hotbars/icons/upload", "POST", {
                  name: (m.name || "").trim(),
                  pngBase64: m.pngDataUrl,
                  category: m.category || "",
                });
                if (!r.ok) {
                  m.error = (r.doc && r.doc.error) || ("HTTP " + r.status);
                  renderAll();
                  return;
                }
                const savedName = r.doc.name;
                if (state.serverData && Array.isArray(state.serverData.customIcons)) {
                  state.serverData.customIcons.push(savedName);
                  state.serverData.customIcons.sort((a, b) => a.localeCompare(b));
                }
                if (typeof m.onAdded === "function") m.onAdded(savedName);
                let concurrentOutsideChange = false;
                try {
                  const stAfter = await fetchJSON("/api/hotbars/state?character=" + encodeURIComponent(char.key));
                  if (stAfter && stAfter.fingerprint) {
                    const prev = state.lastKnownSync || { files: {}, settingsSig: "", iconsSig: "" };
                    const onlyIconsChanged =
                      sameFileHashes(stAfter.files || {}, prev.files || {}) &&
                      (stAfter.settingsSig || "") === (prev.settingsSig || "");
                    if (onlyIconsChanged) {
                      state.syncFingerprint = stAfter.fingerprint;
                      state.lastSeenFingerprint = stAfter.fingerprint;
                      state.lastKnownSync = {
                        files: { ...(stAfter.files || {}) },
                        settingsSig: stAfter.settingsSig || "",
                        iconsSig: stAfter.iconsSig || "",
                      };
                    } else {
                      concurrentOutsideChange = true;
                    }
                  }
                } catch (e) { /* ignore */ }
                state.modal = null;
                setStatus("info", "Added custom icon '" + savedName + "'.");
                if (concurrentOutsideChange) checkLiveSync();
              },
            }),
            el("button", { type: "button", class: "btn", text: "Cancel", onclick: () => { state.modal = null; renderAll(); } })
          )
        )
      );
    }
    return null;
  }

  // Main render
  function renderAll() {
    const doc = state.serverData;
    if (!doc) return;
    if (!doc.config || !doc.config.valid) {
      renderMissingAddon(doc.config || {});
      return;
    }
    if (!doc.characterDirExists) {
      renderMissingCharFolder(doc);
      return;
    }

    const settings = doc.settings || { hotbarCount: 6, hotbarLength: 12, enableWeaponSwitching: false };
    const generalFile = getGeneralFile();
    const jobFile = getJobFile();
    const stanceMeta = stanceOptionsFor(state.mainJob, state.subJob, jobFile);

    // Opening the General sub-tab (by click or auto-landing) picks Field once when General.lua is Field-only.
    // Only on entry, so switching back to Battle while on General sticks across re-renders.
    const openGeneralTab = () => {
      state.fileTab = "general";
      const nextEnv = generalTabEnv(generalFile, state.env);
      if (nextEnv !== state.env) {
        state.env = nextEnv;
        state.selected = { env: nextEnv, bar: state.selected.bar, slot: state.selected.slot };
        state.editLayerFile = null;
      }
    };
    if (state.fileTab === "job" && !jobFile && generalFile) openGeneralTab();
    if (state.fileTab === "general" && !generalFile && jobFile) state.fileTab = "job";

    const grid = resolveHotbarGrid({
      generalFile,
      jobFile,
      env: state.env,
      mainJob: state.mainJob,
      subJob: state.subJob,
      stance: state.stance,
      weapon: state.weapon,
      enableWeaponSwitching: settings.enableWeaponSwitching,
      hotbarCount: settings.hotbarCount,
      hotbarLength: settings.hotbarLength,
      jobLevels,
      learnedSpells,
      learnedAbilities,
      learnedWs,
      capturedMainJob,
      capturedSubJob,
      refMaps,
    });

    const warnings = analyzeWarnings({
      generalFile,
      jobFile,
      settings,
      customIcons: doc.customIcons || [],
      scripts: doc.scripts || [],
      scriptsExists: Boolean(doc.config && doc.config.scriptsExists),
      options: state.options,
      subJob: state.subJob,
    });

    // Map warnings by slot key for quick highlight on the grid
    const warnBySlot = new Map();
    for (const w of warnings) {
      if (w.env === state.env && w.bar != null && w.slot != null) {
        const k = w.bar + ":" + w.slot;
        if (!warnBySlot.has(k)) warnBySlot.set(k, []);
        warnBySlot.get(k).push(w);
      }
    }

    const frag = [];

    // Status message
    if (state.statusMsg) {
      frag.push(el("div", { class: "callout " + (state.statusMsg.kind || "info") + " htb-banner" },
        el("p", { text: state.statusMsg.text }),
        el("button", { type: "button", class: "btn htb-btn-sm", text: "Dismiss", onclick: () => { state.statusMsg = null; renderAll(); } })
      ));
    }

    // Live sync conflict banner host (updated in-place without rebuilding the editor)
    const conflictNode = buildConflictBannerNode();
    frag.push(el("div", { id: "htb-conflict-host" }, conflictNode ? [conflictNode] : []));

    // Top controls toolbar
    const existingJobFiles = Object.keys(state.draftFiles)
      .filter((f) => isRealJobFile(f))
      .sort((a, b) => a.localeCompare(b));
    const mainJobSel = el("select", { class: "htb-select", "aria-label": "Main job" },
      FFXI_JOBS.map((j) => {
        const hasFile = Boolean(findFileKey(j + ".lua"));
        const lv = jobLevels[j] ? (" Lv" + jobLevels[j]) : "";
        return el("option", {
          value: j,
          selected: j === state.mainJob ? "selected" : null,
          text: j + lv + (hasFile ? "" : " (no file)"),
        });
      })
    );
    mainJobSel.addEventListener("change", () => {
      state.mainJob = mainJobSel.value;
      const st = stanceOptionsFor(state.mainJob, state.subJob, getJobFile());
      if (!st.options.includes(state.stance)) state.stance = "";
      state.editLayerFile = null;
      renderAll();
    });

    const subJobSel = el("select", { class: "htb-select", "aria-label": "Subjob" },
      [el("option", { value: "", selected: !state.subJob ? "selected" : null, text: "None" })].concat(
        FFXI_JOBS.map((j) => {
          // Show the capped subjob level the editor uses for subjob abilities and spells.
          const mainLv = jobLevels[state.mainJob] != null ? jobLevels[state.mainJob] : 0;
          const subLv = jobLevels[j] ? effectiveSubLevel(mainLv, jobLevels[j]) : 0;
          return el("option", {
            value: j,
            selected: j === state.subJob ? "selected" : null,
            text: j + (subLv ? (" Lv" + subLv) : ""),
          });
        })
      )
    );
    subJobSel.addEventListener("change", () => {
      state.subJob = subJobSel.value;
      const st = stanceOptionsFor(state.mainJob, state.subJob, getJobFile());
      if (!st.options.includes(state.stance)) state.stance = "";
      renderAll();
    });

    const weaponSel = el("select", { class: "htb-select", "aria-label": "Weapon" },
      [el("option", { value: "", selected: !state.weapon ? "selected" : null, text: settings.enableWeaponSwitching ? "None" : "None (switching off)" })].concat(
        WEAPON_SECTIONS.map((w) => el("option", { value: w, selected: w === state.weapon ? "selected" : null, text: w }))
      )
    );
    weaponSel.addEventListener("change", () => { state.weaponAutoApplied = true; state.weapon = weaponSel.value; renderAll(); });

    let stanceField = null;
    if (stanceMeta.options.length) {
      const stanceSel = el("select", { class: "htb-select", "aria-label": stanceMeta.kind },
        [el("option", { value: "", selected: !state.stance ? "selected" : null, text: "None" })].concat(
          stanceMeta.options.map((s) => el("option", { value: s, selected: s === state.stance ? "selected" : null, text: s }))
        )
      );
      stanceSel.addEventListener("change", () => { state.stance = stanceSel.value; renderAll(); });
      stanceField = el("label", { class: "htb-ctrl-group" }, el("span", { text: stanceMeta.kind }), stanceSel);
    }

    const toolbar = el("section", { class: "card htb-toolbar" },
      el("div", { class: "htb-toolbar-row" },
        el("div", { class: "htb-seg", role: "group", "aria-label": "Environment" },
          el("button", {
            type: "button",
            class: "seg-btn",
            "aria-pressed": state.env === "battle" ? "true" : "false",
            text: "Battle",
            onclick: () => {
              state.env = "battle";
              state.selected = { env: "battle", bar: state.selected.bar, slot: state.selected.slot };
              state.editLayerFile = null;
              renderAll();
            },
          }),
          el("button", {
            type: "button",
            class: "seg-btn",
            "aria-pressed": state.env === "field" ? "true" : "false",
            text: "Field",
            onclick: () => {
              state.env = "field";
              state.selected = { env: "field", bar: state.selected.bar, slot: state.selected.slot };
              state.editLayerFile = null;
              renderAll();
            },
          })
        ),
        el("label", { class: "htb-ctrl-group" }, el("span", { text: "Main" }), mainJobSel),
        el("label", { class: "htb-ctrl-group" }, el("span", { text: "Sub" }), subJobSel),
        el("label", { class: "htb-ctrl-group" }, el("span", { text: "Weapon" }), weaponSel),
        stanceField,
        el("div", { class: "htb-toolbar-spacer" }),
        el("button", {
          type: "button",
          class: "btn",
          text: "+ New job file",
          onclick: () => { state.modal = { kind: "newJob", error: "" }; renderAll(); },
        }),
        el("button", {
          type: "button",
          class: "btn",
          "aria-pressed": state.showOptions ? "true" : "false",
          text: "Options",
          onclick: () => { state.showOptions = !state.showOptions; state.showFolders = false; renderAll(); },
        }),
        el("button", {
          type: "button",
          class: "btn",
          "aria-pressed": state.showFolders ? "true" : "false",
          text: "Folders",
          onclick: () => { state.showFolders = !state.showFolders; state.showOptions = false; renderAll(); },
        }),
        state.dirtyFiles.size > 0
          ? el("button", {
              type: "button",
              class: "btn",
              text: "Discard",
              onclick: async () => { state.editorDraft = null; await loadFromServer(); setStatus("info", "Discarded unsaved edits."); },
            })
          : null,
        el("button", {
          type: "button",
          class: "btn htb-btn-primary",
          disabled: state.dirtyFiles.size === 0 ? "disabled" : null,
          text: state.dirtyFiles.size > 0 ? ("Save (" + state.dirtyFiles.size + ")") : "Saved",
          onclick: openSaveModal,
        })
      ),
      el("div", { class: "htb-meta-strip" },
        badge(settings.hotbarCount + " bars × " + settings.hotbarLength + " slots (" + settings.source + ")", "mute"),
        badge("Weapon switching: " + (settings.enableWeaponSwitching ? "ON" : "OFF"), settings.enableWeaponSwitching ? "ok" : "mute"),
        badge(existingJobFiles.length + " job file" + (existingJobFiles.length === 1 ? "" : "s"), "mute"),
        warnings.length ? badge(warnings.length + " warning" + (warnings.length === 1 ? "" : "s"), "warn") : badge("No warnings", "ok")
      )
    );
    frag.push(toolbar);

    // Optional per-character options panel
    if (state.showOptions) {
      const cbUnlearned = el("input", { type: "checkbox", checked: state.options.includeUnlearned ? "checked" : null });
      cbUnlearned.addEventListener("change", () => {
        state.options.includeUnlearned = cbUnlearned.checked;
        saveCharOptions(char.key, state.options);
        renderAll();
      });
      const cbDupes = el("input", { type: "checkbox", checked: state.options.warnDuplicates ? "checked" : null });
      cbDupes.addEventListener("change", () => {
        state.options.warnDuplicates = cbDupes.checked;
        saveCharOptions(char.key, state.options);
        renderAll();
      });

      const barRows = [];
      for (let b = 1; b <= settings.hotbarCount; b++) {
        const curVal = state.options.barReserve[String(b)] || "any";
        const bSel = el("select", { class: "htb-select htb-select-sm", "aria-label": "Bar " + b + " reservation" },
          ["any", "general", "job"].map((v) => el("option", {
            value: v,
            selected: v === curVal ? "selected" : null,
            text: v === "any" ? "Any" : (v === "general" ? "General" : "Job"),
          }))
        );
        bSel.addEventListener("change", () => {
          state.options.barReserve[String(b)] = bSel.value;
          saveCharOptions(char.key, state.options);
          renderAll();
        });
        barRows.push(el("label", { class: "htb-bar-res-item" }, el("span", { text: "Bar " + b }), bSel));
      }

      frag.push(el("section", { class: "card htb-opts-card" },
        el("h3", { text: "Options for " + char.name }),
        el("div", { class: "htb-opts-checks" },
          el("label", { class: "htb-check" }, cbUnlearned, el("span", { text: "Include unlearned spells in picker (plan layouts up to level 99)" })),
          el("label", { class: "htb-check" }, cbDupes, el("span", { text: "Warn on duplicate spells between main job Base and subjob section" }))
        ),
        el("p", { class: "htb-help", text: "Optional bar reservations (for warnings and default section when adding to empty slots):" }),
        el("div", { class: "htb-bar-res-grid" }, ...barRows)
      ));
    }

    if (state.showFolders) {
      frag.push(el("section", { class: "card" }, renderFolderSettingsForm(doc.config)));
    }

    // Notice if selected main job has no .lua file yet
    if (!jobFile) {
      frag.push(callout("info", "No " + state.mainJob + ".lua file yet",
        el("div", { class: "htb-btn-row" },
          el("span", { text: "Only General.lua is shown. Create " + state.mainJob + ".lua to add job-specific keybinds." }),
          el("button", {
            type: "button",
            class: "btn htb-btn-primary",
            text: "Create " + state.mainJob + ".lua",
            onclick: async () => {
              const r = await apiWrite("/api/hotbars/create-job", "POST", { character: char.key, job: state.mainJob });
              if (!r.ok) {
                setStatus("warn", "Could not create " + state.mainJob + ".lua: " + ((r.doc && r.doc.error) || r.status));
                return;
              }
              const freshDoc = await fetchJSON("/api/hotbars/data?character=" + encodeURIComponent(char.key));
              mergeCleanFromServerDoc(freshDoc);
              setStatus("info", "Created " + state.mainJob + ".lua.");
            },
          })
        )
      ));
    }

    // Workspace: Grid (left) + Slot Editor (right)
    const jobTabName = jobFile ? jobFile.filename.replace(/\.lua$/i, "") : state.mainJob;
    const onGeneralTab = state.fileTab === "general";
    const openFile = onGeneralTab ? generalFile : jobFile;
    const otherFile = onGeneralTab ? jobFile : generalFile;
    const openName = openFile ? openFile.filename : "";
    const otherName = otherFile ? otherFile.filename : "";
    const sameName = (a, b) => String(a || "").toLowerCase() === String(b || "").toLowerCase();
    const defaultSectionFor = (f) => (f && f.isGeneral) || (f && sameName(f.filename, "General.lua")) ? "Root" : "Base";

    // Keep the Slot Editor pointed at the open file only.
    if (openFile && (!state.editLayerFile || !sameName(state.editLayerFile, openName))) {
      state.editLayerFile = openFile.filename;
      state.editLayerSection = defaultSectionFor(openFile);
    }

    const slotKeyOf = (b, s) => state.env + ":" + b + ":" + s;
    const isUnlocked = (b, s) => state.unlockedBars.has(state.env + ":" + b) || state.unlockedSlots.has(slotKeyOf(b, s));
    const switchTab = (tab) => {
      if (tab === state.fileTab) return;
      state.fileTab = tab;
      state.unlockedSlots = new Set();
      state.unlockedBars = new Set();
      state.editLayerFile = null;
      state.editorDraft = null;
      if (tab === "general") openGeneralTab();
      renderAll();
    };

    const gridPanel = el("section", { class: "card htb-grid-panel" });
    const tabJob = el("button", {
      type: "button", role: "tab", class: "htb-filetab", "aria-selected": !onGeneralTab ? "true" : "false",
      text: jobTabName, disabled: jobFile ? null : "disabled", onclick: () => switchTab("job"),
    });
    const tabGen = el("button", {
      type: "button", role: "tab", class: "htb-filetab", "aria-selected": onGeneralTab ? "true" : "false",
      text: "General", disabled: generalFile ? null : "disabled", onclick: () => switchTab("general"),
    });
    gridPanel.append(el("div", { class: "htb-filetabs", role: "tablist", "aria-label": "Hotbar file" }, tabJob, tabGen));
    gridPanel.append(el("p", { class: "htb-help htb-tab-help", text: onGeneralTab
      ? "Editing General.lua. Buttons from " + (otherName || "the job file") + " are dimmed and locked; unlock one (or a whole bar) to put a General button on top of it."
      : "Editing " + (openName || jobTabName + ".lua") + ". Buttons from General.lua are dimmed and stay locked, because job files cannot override General in XIVHotbar2. Use the Sub, Weapon and stance selectors to switch sections, and the Section dropdown to edit a specific section." }));

    const layerDesc = (li) => li.file + ", " + (li.label === "General" ? "Root" : li.section);
    const btnName = (li) => li.entry.title || li.entry.action || li.entry.type;

    for (let b = 1; b <= settings.hotbarCount; b++) {
      const reserve = state.options.barReserve[String(b)] || "any";
      const usedBy = filesUsingBar([generalFile, jobFile].filter(Boolean), state.env, b);
      const barKey = state.env + ":" + b;
      let barHasJobButtons = false;
      for (let s = 1; s <= settings.hotbarLength; s++) {
        const c = grid.cells.get(b + ":" + s);
        if (c && c.active && !sameName(c.active.file, "General.lua")) barHasJobButtons = true;
      }
      const barUnlocked = state.unlockedBars.has(barKey);
      const barLock = (onGeneralTab && barHasJobButtons) ? el("button", {
        type: "button",
        class: "btn htb-btn-xs htb-lock htb-bar-lock" + (barUnlocked ? " is-unlocked" : ""),
        "aria-pressed": barUnlocked ? "true" : "false",
        "aria-label": (barUnlocked ? "Lock" : "Unlock") + " bar " + b + " for General overrides",
        title: barUnlocked
          ? "Bar unlocked: click a dimmed job button to add a General button on top of it."
          : "Unlock this whole bar to add General buttons on top of dimmed job buttons.",
        text: barUnlocked ? "🔓 Bar unlocked" : "🔒 Unlock bar",
        onclick: () => {
          if (barUnlocked) state.unlockedBars.delete(barKey);
          else state.unlockedBars.add(barKey);
          renderAll();
        },
      }) : null;
      const barHead = el("div", { class: "htb-bar-head" },
        el("span", { class: "htb-bar-num", text: "Bar " + b }),
        el("span", { class: "htb-bar-files", text: barFilesLabel(usedBy) }),
        reserve !== "any" ? badge("Reserved: " + (reserve === "general" ? "General" : "Job"), "mute") : null,
        barLock
      );
      const slotsRow = el("div", { class: "htb-bar-slots" });
      for (let s = 1; s <= settings.hotbarLength; s++) {
        const key = b + ":" + s;
        const cell = grid.cells.get(key);
        const act = cell && cell.active ? cell.active : null;
        const isSel = state.selected.env === state.env && state.selected.bar === b && state.selected.slot === s;
        const slotWarns = warnBySlot.get(key) || [];
        const fromOther = Boolean(act && otherFile && sameName(act.file, otherName));
        const unlocked = fromOther && onGeneralTab && isUnlocked(b, s);
        const cls = ["htb-slot"];
        if (isSel) cls.push("is-selected");
        if (act) cls.push("is-filled");
        if (fromOther) cls.push("is-other-file");
        if (unlocked) cls.push("is-unlocked");
        if (act && act.dimmed) cls.push("is-unusable");
        if (slotWarns.length) cls.push("has-warn");

        // Hover text
        const tips = [];
        if (act) {
          tips.push(btnName(act) + " — defined in " + layerDesc(act));
          const generalLayers = cell.layers.filter((li) => li.isGeneral);
          const jobLayers = cell.layers.filter((li) => !li.isGeneral);
          if (generalLayers.length && jobLayers.length) {
            const g = generalLayers[generalLayers.length - 1];
            if (act.isGeneral) tips.push("Both files define this slot: General.lua wins (" + btnName(g) + "); job files cannot override General.");
            else tips.push("Both files define this slot: " + act.file + " " + act.section + " (" + btnName(act) + ") shows because the General button is unusable.");
          }
          const under = cell.layers.filter((li) => li !== act);
          if (under.length) tips.push("Also defined here: " + under.map((li) => layerDesc(li) + " (" + btnName(li) + (li.passes ? "" : ", unusable") + ")").join("; "));
          if (!act.passes) tips.push("Not usable: " + (act.reason || "unavailable") + ". XIVHotbar2 skips it.");
          else if (act.dimmed) tips.push("Shown but unusable: " + (act.reason || "not learned") + ".");
          if (fromOther && !onGeneralTab) tips.push("Locked: General.lua always wins over job files. A " + jobTabName + " button added here would be hidden in game.");
          if (fromOther && onGeneralTab) tips.push(unlocked ? "Unlocked: click to add a General button on top (overrides this job button for every job; the job file is not changed)." : "Locked: unlock to add a General button on top.");
        } else {
          tips.push("Empty — click to add to " + (openName || "the open file"));
        }

        const wrap = el("div", { class: "htb-slot-wrap" });
        const btn = el("button", {
          type: "button",
          class: cls.join(" "),
          "data-bar": String(b),
          "data-slot": String(s),
          title: tips.join("\n"),
          "aria-label": state.env + " bar " + b + " slot " + s + (act ? (" " + btnName(act)) : " empty"),
          onclick: () => {
            state.selected = { env: state.env, bar: b, slot: s };
            state.editorDraft = null;
            if (!openFile) { renderAll(); return; }
            if (act && !fromOther) {
              state.editLayerFile = openFile.filename;
              state.editLayerSection = act.section;
            } else if (act && fromOther) {
              // Other file's button: edit the open file's own button underneath if it has one, else its default section.
              const own = cell.layers.filter((li) => sameName(li.file, openName));
              state.editLayerFile = openFile.filename;
              state.editLayerSection = own.length ? own[own.length - 1].section : defaultSectionFor(openFile);
              if (fromOther && onGeneralTab && !isUnlocked(b, s)) {
                state.statusMsg = { kind: "info", text: "This button is defined in " + layerDesc(act) + " and is locked. Unlock it to add a General button on top." };
              }
            } else {
              state.editLayerFile = openFile.filename;
              state.editLayerSection = defaultSectionFor(openFile);
            }
            renderAll();
          },
        });

        btn.append(el("span", { class: "htb-slot-idx", text: String(s) }));

        if (act) {
          const rel = resolveIconRelPath(act.entry, refMaps);
          const img = el("img", {
            src: iconUrl(rel),
            alt: "",
            class: "htb-slot-img",
            loading: "lazy",
          });
          img.addEventListener("error", () => { img.classList.add("is-missing"); });
          btn.append(img);
          btn.append(el("span", { class: "htb-slot-src", text: act.label }));
          if (act.stack && act.stack.length > 1) {
            btn.append(el("span", { class: "htb-slot-stack", text: "×" + act.stack.length }));
          }
          if (cell.hiddenLayers && cell.hiddenLayers.length > 0) {
            btn.append(el("span", {
              class: "htb-slot-override",
              title: "Other buttons on this slot: " + cell.hiddenLayers.map((h) => h.label).join(", "),
              text: "▲",
            }));
          }
          btn.append(el("span", { class: "htb-slot-title", text: btnName(act) }));
        } else {
          btn.append(el("span", { class: "htb-slot-empty", text: "+" }));
        }
        wrap.append(btn);
        if (fromOther && onGeneralTab) {
          const slotUnlocked = state.unlockedSlots.has(slotKeyOf(b, s));
          wrap.append(el("button", {
            type: "button",
            class: "htb-lock htb-slot-lock" + (unlocked ? " is-unlocked" : ""),
            "aria-pressed": unlocked ? "true" : "false",
            "aria-label": (unlocked ? "Lock" : "Unlock") + " bar " + b + " slot " + s,
            title: unlocked ? "Lock this job button again." : "Unlock to add a General button on top of this job button.",
            disabled: barUnlocked ? "disabled" : null,
            text: unlocked ? "🔓" : "🔒",
            onclick: () => {
              const k = slotKeyOf(b, s);
              if (slotUnlocked) state.unlockedSlots.delete(k);
              else state.unlockedSlots.add(k);
              renderAll();
            },
          }));
        } else if (fromOther) {
          wrap.append(el("span", { class: "htb-lock htb-slot-lock is-fixed", title: "General.lua buttons stay locked on the job tab.", text: "🔒" }));
        }
        slotsRow.append(wrap);
      }
      gridPanel.append(el("div", { class: "htb-bar" }, barHead, slotsRow));
    }

    const selCellResolved = grid.cells.get(state.selected.bar + ":" + state.selected.slot) || null;
    const editorPanel = renderSlotEditor({
      generalFile,
      jobFile,
      settings,
      selCell: selCellResolved,
      customIcons: doc.customIcons || [],
      customIconFolders: doc.customIconFolders || [],
      scripts: doc.scripts || [],
      scriptsExists: Boolean(doc.config && doc.config.scriptsExists),
      stanceMeta,
      tabCtx: { onGeneralTab, openFile, otherFile, openName, otherName, jobTabName, isUnlocked },
    });

    frag.push(el("div", { class: "htb-workspace" }, gridPanel, editorPanel));

    // Warnings panel
    const warnCard = el("section", { class: "card htb-warnings-card" },
      el("div", { class: "card-head" },
        el("h3", { text: "Warnings (" + warnings.length + ")" }),
        el("span", { class: "htb-help", text: "Click a slot warning to jump straight to that slot." })
      )
    );
    if (!warnings.length) {
      warnCard.append(el("p", { class: "htb-help", text: "No warnings found in the active hotbar files." }));
    } else {
      const list = el("ul", { class: "htb-warn-list" });
      for (const w of warnings) {
        const li = el("li", { class: "htb-warn-item is-" + w.severity },
          badge(w.severity.toUpperCase(), w.severity === "error" ? "warn" : (w.severity === "warn" ? "warn" : "mute")),
          el("span", { class: "htb-warn-msg", text: w.message })
        );
        if (w.bar != null && w.slot != null && w.bar >= 1 && w.bar <= settings.hotbarCount && w.slot >= 1 && w.slot <= settings.hotbarLength) {
          li.classList.add("is-clickable");
          li.addEventListener("click", () => {
            state.env = w.env || "battle";
            state.selected = { env: state.env, bar: w.bar, slot: w.slot };
            if (w.file && state.draftFiles[w.file]) {
              state.editLayerFile = w.file;
              state.editLayerSection = w.section || (w.file.toLowerCase() === "general.lua" ? "Root" : "Base");
            }
            renderAll();
          });
        }
        list.append(li);
      }
      warnCard.append(list);
    }
    frag.push(warnCard);

    const modalEl = renderModal();
    if (modalEl) frag.push(modalEl);
    const choiceEl = renderConflictChoice();
    if (choiceEl) frag.push(choiceEl);

    main.replaceChildren(...frag);
  }

  function renderSlotEditor({ generalFile, jobFile, settings, selCell, customIcons, customIconFolders, scripts, scriptsExists, stanceMeta, tabCtx }) {
    const { env, bar, slot } = state.selected;
    const panel = el("aside", { class: "card htb-editor-panel" });

    // Available file+section choices
    // Only the open file's sections are offered: the other file is edited on its own sub-tab.
    const tc = tabCtx || { onGeneralTab: false, openFile: jobFile || generalFile, isUnlocked: () => true };
    const sectionChoices = [];
    if (tc.onGeneralTab && generalFile) sectionChoices.push({ file: generalFile.filename, section: "Root", label: "General.lua · Root" });
    if (!tc.onGeneralTab && jobFile) {
      const seen = new Set();
      const addJobSec = (sec) => {
        if (!sec || seen.has(sec)) return;
        seen.add(sec);
        sectionChoices.push({ file: jobFile.filename, section: sec, label: jobFile.filename + " · " + sec });
      };
      addJobSec("Base");
      if (state.subJob) addJobSec(state.subJob);
      if (state.stance) addJobSec(state.stance);
      if (state.weapon) addJobSec(state.weapon);
      for (const s of jobFile.sections || []) addJobSec(s.name);
      for (const s of stanceMeta.options) addJobSec(s);
    }

    const curFileObj = state.draftFiles[state.editLayerFile] || jobFile || generalFile;
    const curSecName = state.editLayerSection || (curFileObj && curFileObj.isGeneral ? "Root" : "Base");
    const isReadOnly = Boolean(curFileObj && curFileObj.readOnly);
    // General tab: a dimmed job button stays locked until the user unlocks it (or its bar).
    const lockCell = selCell;
    const generalLocked = Boolean(tabCtx && tabCtx.onGeneralTab && lockCell && lockCell.active && !lockCell.active.isGeneral && !tabCtx.isUnlocked(bar, slot));
    const editBlocked = isReadOnly || generalLocked;

    const curSecObj = curFileObj && Array.isArray(curFileObj.sections)
      ? curFileObj.sections.find((s) => s.name === curSecName)
      : null;
    const slotStack = slotEntriesInSection(curSecObj, env, bar, slot).map((x) => x.entry);
    const firstEntry = slotStack[0] || {
      env,
      envRaw: env,
      bar,
      slot,
      type: "ma",
      action: "",
      target: "me",
      title: "",
      icon: "",
    };

    // Header
    panel.append(el("div", { class: "htb-ed-head" },
      el("h3", { text: (env === "battle" ? "Battle" : "Field") + " · Bar " + bar + " · Slot " + slot }),
      isReadOnly ? badge("Read-only Lua", "warn") : null
    ));

    // Overridden / hidden layers notice
    if (selCell && selCell.hiddenLayers && selCell.hiddenLayers.length > 0) {
      const ovBox = el("div", { class: "htb-ov-box" },
        el("span", { class: "htb-help", text: "Hidden by override on this slot: " })
      );
      for (const hl of selCell.hiddenLayers) {
        const hlOpen = tc.openFile && String(hl.file).toLowerCase() === String(tc.openFile.filename).toLowerCase();
        ovBox.append(el("button", {
          type: "button",
          class: "btn htb-btn-xs",
          disabled: hlOpen ? null : "disabled",
          title: hlOpen ? "Edit this button" : ("Defined in " + hl.file + "; switch to the " + (hl.label === "General" ? "General" : hl.file.replace(/\.lua$/i, "")) + " sub-tab to edit it"),
          text: hl.file.replace(/\.lua$/i, "") + " · " + hl.label + " (" + (hl.entry.title || hl.entry.action) + ")" + (hl.passes === false ? " — unusable" : ""),
          onclick: () => {
            if (!hlOpen) return;
            state.editLayerFile = hl.file;
            state.editLayerSection = hl.section;
            renderAll();
          },
        }));
      }
      panel.append(ovBox);
    }

    // Section selector
    const secSelect = el("select", { class: "htb-select", "aria-label": "Target file and section" },
      sectionChoices.map((ch) => el("option", {
        value: ch.file + "::" + ch.section,
        selected: (ch.file === (curFileObj && curFileObj.filename) && ch.section === curSecName) ? "selected" : null,
        text: ch.label,
      }))
    );
    secSelect.addEventListener("change", () => {
      const [fn, sn] = secSelect.value.split("::");
      state.editLayerFile = fn;
      state.editLayerSection = sn;
      state.editorDraft = null;
      renderAll();
    });
    panel.append(el("label", { class: "htb-field" }, el("span", { text: "Section" }), secSelect));

    // Override notices for the open sub-tab
    if (selCell && selCell.active && tc.openFile) {
      const act = selCell.active;
      const actIsGeneral = Boolean(act.isGeneral);
      const openIsGeneral = Boolean(tc.onGeneralTab);
      const generalHere = (selCell.layers || []).some((li) => li.isGeneral && li.passes);
      if (!openIsGeneral && generalHere) {
        panel.append(el("div", { class: "callout warn htb-override-note" },
          el("p", { text: "General.lua defines this slot and stays locked: job files cannot override General in XIVHotbar2. A " + tc.jobTabName + " button added underneath it is saved in " + tc.openName + " but hidden in game." })));
      } else if (openIsGeneral && !actIsGeneral) {
        const unlocked = tc.isUnlocked(bar, slot);
        panel.append(el("div", { class: "callout " + (unlocked ? "warn" : "info") + " htb-override-note" },
          el("p", { text: unlocked
            ? "Unlocked. A General button added here overrides the " + act.file + " button (" + (act.entry.title || act.entry.action) + ") for every job. " + act.file + " is not changed."
            : "This button is defined in " + act.file + ", " + act.section + " and is locked. Use the lock on the button (or Unlock bar) to add a General button on top of it." })));
      }
    }

    // Form inputs for the active entry (or top entry of stack), preserving only user-touched fields via state.editorDraft
    const slotFormKey = (curFileObj ? curFileObj.filename : "") + "::" + curSecName + "::" + env + "::" + bar + "::" + slot;
    if (state.editorDraft && state.editorDraft.key !== slotFormKey) {
      state.editorDraft = null;
    }
    const committedFields = {
      type: firstEntry.type || "ma",
      action: firstEntry.action || "",
      target: firstEntry.target || "",
      title: firstEntry.title || "",
      icon: firstEntry.icon || "",
    };
    const draftFields = (state.editorDraft && state.editorDraft.key === slotFormKey) ? state.editorDraft.dirtyFields : {};
    const curVal = (field) => (Object.prototype.hasOwnProperty.call(draftFields, field) ? draftFields[field] : committedFields[field]);
    const markDraftField = (field, val) => {
      if (!curFileObj || editBlocked) return;
      if (!state.editorDraft || state.editorDraft.key !== slotFormKey) {
        state.editorDraft = { key: slotFormKey, file: curFileObj.filename, dirtyFields: {} };
      }
      if (val === committedFields[field]) {
        delete state.editorDraft.dirtyFields[field];
        if (Object.keys(state.editorDraft.dirtyFields).length === 0) state.editorDraft = null;
      } else {
        state.editorDraft.dirtyFields[field] = val;
      }
    };

    const typeSel = el("select", { class: "htb-select", "aria-label": "Action type", disabled: editBlocked ? "disabled" : null },
      ACTION_TYPES.map((t) => el("option", { value: t, selected: t === curVal("type") ? "selected" : null, text: ACTION_TYPE_LABELS[t] || t }))
    );
    typeSel.addEventListener("change", () => markDraftField("type", typeSel.value));

    const actionInput = el("input", {
      type: "text",
      class: "htb-input",
      value: curVal("action"),
      placeholder: "Spell / ability / WS / command",
      disabled: editBlocked ? "disabled" : null,
      "aria-label": "Action or command",
    });
    actionInput.addEventListener("input", () => markDraftField("action", actionInput.value));

    const curTargetVal = curVal("target");
    const targetSel = el("select", { class: "htb-select", "aria-label": "Target", disabled: editBlocked ? "disabled" : null },
      [...new Set([...TARGET_OPTIONS, committedFields.target, curTargetVal])].map((t) => el("option", {
        value: t,
        selected: t === curTargetVal ? "selected" : null,
        text: (t in TARGET_LABELS) ? TARGET_LABELS[t] : (t || "(None)"),
      }))
    );
    targetSel.addEventListener("change", () => markDraftField("target", targetSel.value));

    const titleInput = el("input", {
      type: "text",
      class: "htb-input",
      value: curVal("title"),
      placeholder: "Short button label",
      disabled: editBlocked ? "disabled" : null,
      "aria-label": "Button label",
    });
    titleInput.addEventListener("input", () => markDraftField("title", titleInput.value));

    const iconInput = el("input", {
      type: "text",
      class: "htb-input",
      value: curVal("icon"),
      placeholder: "(default icon) or custom icon name",
      disabled: editBlocked ? "disabled" : null,
      "aria-label": "Custom icon name",
    });
    iconInput.addEventListener("input", () => markDraftField("icon", iconInput.value));

    // Custom icon chooser: category + search + thumbnail grid + live preview
    const iconCategoriesList = iconCategories(customIcons, customIconFolders || []);
    if (state.iconCategory !== "*" && !iconCategoriesList.some((c) => c.key === state.iconCategory)) state.iconCategory = "*";
    const iconCatSel = el("select", { class: "htb-select htb-select-sm", "aria-label": "Icon category" },
      [el("option", { value: "*", selected: state.iconCategory === "*" ? "selected" : null, text: "All categories (" + customIcons.length + ")" })].concat(
        iconCategoriesList.map((c) => el("option", { value: c.key, selected: c.key === state.iconCategory ? "selected" : null, text: c.label + " (" + c.count + ")" }))
      )
    );
    const iconSearch = el("input", {
      type: "search",
      class: "htb-input htb-input-sm",
      value: state.iconFilter,
      placeholder: "Search icons…",
      "aria-label": "Search custom icons",
    });
    const iconGrid = el("div", { class: "htb-icon-grid", role: "listbox", "aria-label": "Custom icons" });
    const iconCount = el("span", { class: "htb-help htb-icon-count" });
    const previewImg = el("img", { alt: "Icon preview", class: "htb-icon-live-img" });
    const previewText = el("span", { class: "htb-help htb-icon-live-text" });
    const defaultIconEntry = () => ({ type: typeSel.value, action: actionInput.value.trim(), icon: "" });
    const updatePreview = () => {
      const chosen = iconInput.value.trim();
      const rel = chosen
        ? "custom/" + chosen.replace(/\\/g, "/").replace(/^\/+/, "").replace(/\.png$/i, "") + ".png"
        : resolveIconRelPath(defaultIconEntry(), refMaps);
      previewImg.classList.remove("is-missing");
      previewImg.src = iconUrl(rel);
      previewText.textContent = chosen ? ("Custom: " + chosen) : "Default icon for this action";
    };
    previewImg.addEventListener("error", () => { previewImg.classList.add("is-missing"); });
    const pickIcon = (name) => {
      if (editBlocked) return;
      iconInput.value = name;
      markDraftField("icon", name);
      updatePreview();
      populateIconGrid();
    };
    const populateIconGrid = () => {
      const list = filterIcons(customIcons, state.iconCategory, iconSearch.value);
      const cur = iconInput.value.trim().replace(/\.png$/i, "");
      const tiles = [el("button", {
        type: "button",
        class: "htb-icon-tile htb-icon-tile-default" + (cur ? "" : " is-picked"),
        role: "option",
        "aria-selected": cur ? "false" : "true",
        title: "Use the action's default icon",
        disabled: editBlocked ? "disabled" : null,
        onclick: () => pickIcon(""),
      }, el("img", { src: iconUrl(resolveIconRelPath(defaultIconEntry(), refMaps)), alt: "", loading: "lazy" }), el("span", { class: "htb-icon-tile-name", text: "Default" }))];
      for (const n of list) {
        const img = el("img", { src: iconUrl("custom/" + n + ".png"), alt: "", loading: "lazy" });
        img.addEventListener("error", () => { img.classList.add("is-missing"); });
        tiles.push(el("button", {
          type: "button",
          class: "htb-icon-tile" + (n === cur ? " is-picked" : ""),
          role: "option",
          "aria-selected": n === cur ? "true" : "false",
          title: n,
          disabled: editBlocked ? "disabled" : null,
          onclick: () => pickIcon(n),
        }, img, el("span", { class: "htb-icon-tile-name", text: n.split("/").pop() })));
      }
      iconGrid.replaceChildren(...tiles);
      iconCount.textContent = list.length + " icon" + (list.length === 1 ? "" : "s") + (state.iconCategory === "*" ? " in all categories" : " in " + (state.iconCategory ? state.iconCategory.split("/").join(" / ") : "Top-level"));
    };
    populateIconGrid();
    updatePreview();
    iconCatSel.addEventListener("change", () => { state.iconCategory = iconCatSel.value; populateIconGrid(); });
    iconSearch.addEventListener("input", () => { state.iconFilter = iconSearch.value; populateIconGrid(); });
    iconInput.addEventListener("input", () => { updatePreview(); });
    typeSel.addEventListener("change", () => { updatePreview(); });
    actionInput.addEventListener("input", () => { updatePreview(); });

    const addIconBtn = el("button", {
      type: "button",
      class: "btn htb-btn-sm",
      disabled: editBlocked ? "disabled" : null,
      text: "+ Add icon",
      onclick: () => {
        state.modal = {
          kind: "addIcon",
          name: "",
          category: state.iconCategory !== "*" ? state.iconCategory : "",
          categories: iconCategoriesList.map((c) => c.key),
          pngDataUrl: "",
          error: "",
          onAdded: (newName) => {
            iconInput.value = newName;
            if (curFileObj && !editBlocked && slotStack.length > 0) {
              const prevDraft = (state.editorDraft && state.editorDraft.key === slotFormKey) ? deepClone(state.editorDraft) : null;
              const updated = deepClone(slotStack);
              updated[0].icon = newName;
              replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, updated);
              if (prevDraft) {
                delete prevDraft.dirtyFields.icon;
                if (Object.keys(prevDraft.dirtyFields).length > 0) {
                  state.editorDraft = prevDraft;
                }
              }
            } else {
              markDraftField("icon", newName);
            }
          },
        };
        renderAll();
      },
    });

    const applyEntry = (overrideFields) => {
      if (!curFileObj || editBlocked) return;
      const updated = slotStack.length ? deepClone(slotStack) : [{ env, envRaw: env, bar, slot, origLine: null }];
      const next = {
        ...updated[0],
        type: overrideFields ? overrideFields.type : typeSel.value,
        action: overrideFields ? overrideFields.action : actionInput.value.trim(),
        target: overrideFields ? overrideFields.target : targetSel.value,
        title: overrideFields ? overrideFields.title : titleInput.value.trim(),
        icon: overrideFields && overrideFields.icon !== undefined ? overrideFields.icon : iconInput.value.trim(),
      };
      if (!next.action) {
        setStatus("warn", "Action / command cannot be empty.");
        return;
      }
      if (!next.title) next.title = next.action.slice(0, 10);
      updated[0] = next;
      // If switched away from ma, keep only single entry
      const finalStack = next.type === "ma" ? updated : [next];
      replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, finalStack);
      const warn = hiddenUnderGeneralWarning(curFileObj, env, bar, slot);
      if (warn) setStatus("warn", "Slot updated (unsaved). " + warn);
      else renderAll();
    };

    panel.append(
      el("div", { class: "htb-ed-form" },
        el("div", { class: "htb-ed-row2" },
          el("label", { class: "htb-field" }, el("span", { text: "Type" }), typeSel),
          el("label", { class: "htb-field" }, el("span", { text: "Target" }), targetSel)
        ),
        el("label", { class: "htb-field" }, el("span", { text: "Action / Command" }), actionInput),
        el("label", { class: "htb-field" }, el("span", { text: "Label" }), titleInput),
        el("label", { class: "htb-field" }, el("span", { text: "Icon (custom)" }),
          el("div", { class: "htb-icon-field-row" }, iconInput, addIconBtn)
        ),
        el("div", { class: "htb-icon-chooser" },
          el("div", { class: "htb-icon-chooser-main" },
            el("div", { class: "htb-icon-chooser-ctrls" }, iconCatSel, iconSearch),
            iconCount,
            iconGrid
          ),
          el("div", { class: "htb-icon-live", "aria-live": "polite" },
            el("span", { class: "htb-subhead", text: "Preview" }),
            previewImg,
            previewText
          )
        ),
        el("div", { class: "htb-btn-row" },
          el("button", {
            type: "button",
            class: "btn htb-btn-primary",
            disabled: editBlocked ? "disabled" : null,
            text: slotStack.length ? "Update slot" : "Add to slot",
            onclick: () => applyEntry(null),
          }),
          slotStack.length ? el("button", {
            type: "button",
            class: "btn",
            disabled: editBlocked ? "disabled" : null,
            text: "Remove",
            onclick: () => {
              if (!curFileObj || editBlocked) return;
              replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, []);
              renderAll();
            },
          }) : null
        )
      )
    );

    // Move / Swap controls
    if (slotStack.length && !editBlocked) {
      const mvEnv = el("select", { class: "htb-select htb-select-sm", "aria-label": "Destination environment" },
        ["battle", "field"].map((e) => el("option", { value: e, selected: e === env ? "selected" : null, text: e }))
      );
      const mvBar = el("select", { class: "htb-select htb-select-sm", "aria-label": "Destination bar" },
        Array.from({ length: settings.hotbarCount }, (_, i) => i + 1).map((n) => el("option", { value: String(n), selected: n === bar ? "selected" : null, text: "Bar " + n }))
      );
      const mvSlot = el("select", { class: "htb-select htb-select-sm", "aria-label": "Destination slot" },
        Array.from({ length: settings.hotbarLength }, (_, i) => i + 1).map((n) => el("option", { value: String(n), selected: n === slot ? "selected" : null, text: "Slot " + n }))
      );
      panel.append(el("div", { class: "htb-move-box" },
        el("span", { class: "htb-subhead", text: "Move or swap slot" }),
        el("div", { class: "htb-move-row" }, mvEnv, mvBar, mvSlot),
        el("div", { class: "htb-btn-row" },
          el("button", { type: "button", class: "btn htb-btn-sm", text: "Move", onclick: () => moveOrSwapSlot(mvEnv.value, Number(mvBar.value), Number(mvSlot.value), false) }),
          el("button", { type: "button", class: "btn htb-btn-sm", text: "Swap", onclick: () => moveOrSwapSlot(mvEnv.value, Number(mvBar.value), Number(mvSlot.value), true) })
        )
      ));
    }

    // Reorderable Spell Stack (for ma slots)
    if (slotStack.length > 0 && firstEntry.type === "ma") {
      const mainId = JOB_ID_BY_CODE[state.mainJob] || 0;
      const subId = JOB_ID_BY_CODE[state.subJob] || 0;
      const mainLv = jobLevels[state.mainJob] != null ? jobLevels[state.mainJob] : 0;
      const subLv = state.subJob ? (jobLevels[state.subJob] || 0) : 0;

      const stackBox = el("div", { class: "htb-stack-box" },
        el("span", { class: "htb-subhead", text: "Spell fallback stack (file order; first usable wins)" })
      );
      const ul = el("ul", { class: "htb-stack-list" });
      slotStack.forEach((ent, idx) => {
        const sp = refMaps.spellByName.get(String(ent.action || "").toLowerCase());
        const isTrust = sp && sp.type === "Trust";
        const learned = sp ? learnedSpells.has(Number(sp.id)) : true;
        const acc = isTrust
          ? { atLevel: true, minLv: 5 }
          : (sp ? spellAccess(sp, mainId, mainLv, subId, subLv) : { atLevel: true, minLv: null });
        const lvText = acc.minLv != null ? ("Lv" + acc.minLv) : "";
        const li = el("li", { class: "htb-stack-item" },
          el("span", { class: "htb-stack-name", text: (idx + 1) + ". " + ent.action }),
          lvText ? badge(lvText, acc.atLevel ? "ok" : "warn") : null,
          badge(learned ? "Learned" : "Unlearned", learned ? "ok" : "mute"),
          el("div", { class: "htb-stack-btns" },
            el("button", {
              type: "button",
              class: "btn htb-btn-xs",
              disabled: (editBlocked || idx === 0) ? "disabled" : null,
              text: "↑",
              "aria-label": "Move tier up",
              onclick: () => {
                const next = deepClone(slotStack);
                const tmp = next[idx - 1];
                next[idx - 1] = next[idx];
                next[idx] = tmp;
                replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, next);
                renderAll();
              },
            }),
            el("button", {
              type: "button",
              class: "btn htb-btn-xs",
              disabled: (editBlocked || idx === slotStack.length - 1) ? "disabled" : null,
              text: "↓",
              "aria-label": "Move tier down",
              onclick: () => {
                const next = deepClone(slotStack);
                const tmp = next[idx + 1];
                next[idx + 1] = next[idx];
                next[idx] = tmp;
                replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, next);
                renderAll();
              },
            }),
            el("button", {
              type: "button",
              class: "btn htb-btn-xs",
              disabled: editBlocked ? "disabled" : null,
              text: "×",
              "aria-label": "Remove tier",
              onclick: () => {
                const next = deepClone(slotStack);
                next.splice(idx, 1);
                replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, next);
                renderAll();
              },
            })
          )
        );
        ul.append(li);
      });
      stackBox.append(ul);
      panel.append(stackBox);
    }

    // Searchable Picker (Spells, Job Abilities, Weapon Skills, Trusts, Bag Items, Scripts)
    panel.append(renderPicker({
      isReadOnly: editBlocked,
      curFileObj,
      curSecName,
      env,
      bar,
      slot,
      slotStack,
      scripts,
      scriptsExists,
      onPick: (picked, addAsTier) => {
        if (!curFileObj || editBlocked) return;
        if (addAsTier && picked.type === "ma" && slotStack.length > 0 && slotStack[0].type === "ma") {
          const next = deepClone(slotStack);
          next.push({
            origLine: null,
            env,
            envRaw: env,
            bar,
            slot,
            type: "ma",
            action: picked.action,
            target: picked.target,
            title: picked.title,
            icon: picked.icon || "",
          });
          replaceSlotStackInSection(curFileObj, curSecName, env, bar, slot, next);
          renderAll();
        } else {
          applyEntry(picked);
        }
      },
    }));

    return panel;
  }

  function renderPicker({ isReadOnly, slotStack, scripts, scriptsExists, onPick }) {
    const tabs = [
      ["spells", "Spells"],
      ["ja", "Abilities"],
      ["ws", "WS"],
      ["trusts", "Trusts"],
      ["items", "Items"],
      ["scripts", "Scripts"],
    ];
    const mainId = JOB_ID_BY_CODE[state.mainJob] || 0;
    const subId = JOB_ID_BY_CODE[state.subJob] || 0;
    const mainLv = jobLevels[state.mainJob] != null ? jobLevels[state.mainJob] : 0;
    const subLv = state.subJob ? (jobLevels[state.subJob] || 0) : 0;

    const tabBar = el("div", { class: "htb-picker-tabs", role: "tablist" },
      tabs.map(([id, label]) => el("button", {
        type: "button",
        role: "tab",
        class: "seg-btn htb-btn-xs",
        "aria-pressed": state.pickerTab === id ? "true" : "false",
        text: label,
        onclick: () => { state.pickerTab = id; renderAll(); },
      }))
    );

    const searchInput = el("input", {
      type: "search",
      class: "htb-input htb-input-sm",
      value: state.pickerQuery,
      placeholder: "Search " + (tabs.find((t) => t[0] === state.pickerTab)?.[1] || "") + "…",
      "aria-label": "Search picker",
    });

    const listEl = el("ul", { class: "htb-picker-list" });
    const canAddTier = slotStack.length > 0 && slotStack[0].type === "ma";

    const fillList = () => {
      const q = searchInput.value.trim().toLowerCase();
      const rows = [];

      let pickerNotice = "";

      if (state.pickerTab === "spells") {
        for (const sp of refSpells.records || []) {
          if (!sp || !sp.en || sp.type === "Trust") continue;
          const acc = spellAccess(sp, mainId, mainLv, subId, subLv);
          if (!acc.canJob) continue;
          const learned = learnedSpells.has(Number(sp.id));
          if (!state.options.includeUnlearned && (!learned || !acc.atLevel)) continue;
          if (q && !sp.en.toLowerCase().includes(q)) continue;
          rows.push({
            label: sp.en,
            meta: "Lv" + acc.minLv + (learned ? "" : " · unlearned") + (acc.atLevel ? "" : " · above lv"),
            dim: !learned || !acc.atLevel,
            pick: { type: "ma", action: sp.en, target: defaultTargetFor(sp), title: sp.en.slice(0, 10), icon: "" },
          });
        }
        rows.sort((a, b) => a.label.localeCompare(b.label));
      } else if (state.pickerTab === "ja") {
        for (const ja of refJa.records || []) {
          if (!ja || !ja.en) continue;
          const acc = jaAccess(ja, mainId, mainLv, subId, subLv);
          const learned = learnedAbilities.has(Number(ja.id));
          const noJobLearned = ja.job_id == null && learned;
          if (!acc.canJob && !noJobLearned) continue;
          if (!state.options.includeUnlearned && !acc.atLevel && !noJobLearned) continue;
          if (q && !ja.en.toLowerCase().includes(q)) continue;
          const metaParts = [];
          if (acc.level != null) metaParts.push("Lv" + acc.level);
          else if (learned) metaParts.push("Learned");
          if (acc.mainOnly) metaParts.push("main");
          if (!acc.atLevel && !noJobLearned) metaParts.push("above lv");
          if (acc.unconfirmed) metaParts.push("unconfirmed");
          rows.push({
            label: ja.en,
            meta: metaParts.join(" · "),
            dim: !acc.atLevel && !noJobLearned,
            pick: { type: "ja", action: ja.en, target: defaultTargetFor(ja), title: ja.en.slice(0, 10), icon: "" },
          });
        }
        rows.sort((a, b) => a.label.localeCompare(b.label));
      } else if (state.pickerTab === "ws") {
        const wantSkill = state.weapon ? WEAPON_SKILL_ID_BY_SECTION[state.weapon] : null;
        const hasLearnedWs = learnedWs.size > 0;
        if (!hasLearnedWs) {
          pickerNotice = "Learned weapon skill data is not captured for this character; showing all matching weapon skills.";
        }
        for (const ws of refWs.records || []) {
          if (!ws || !ws.en) continue;
          if (wantSkill != null && Number(ws.skill) !== wantSkill) continue;
          const learned = learnedWs.has(Number(ws.id));
          if (!state.options.includeUnlearned && hasLearnedWs && !learned) continue;
          if (q && !ws.en.toLowerCase().includes(q)) continue;
          rows.push({
            label: ws.en,
            meta: hasLearnedWs ? (learned ? "Learned" : "Unlearned") : "Learned status unknown",
            dim: hasLearnedWs && !learned,
            pick: { type: "ws", action: ws.en, target: "t", title: ws.en.slice(0, 10), icon: "" },
          });
        }
        rows.sort((a, b) => a.label.localeCompare(b.label));
      } else if (state.pickerTab === "trusts") {
        for (const tr of refTrusts.records || []) {
          if (!tr || !tr.en) continue;
          const learned = learnedSpells.has(Number(tr.id));
          if (!state.options.includeUnlearned && !learned) continue;
          if (q && !tr.en.toLowerCase().includes(q)) continue;
          rows.push({
            label: tr.en,
            meta: learned ? "Learned" : "Unlearned",
            dim: !learned,
            pick: { type: "ma", action: tr.en, target: "me", title: tr.en.slice(0, 10), icon: "" },
          });
        }
        rows.sort((a, b) => a.label.localeCompare(b.label));
      } else if (state.pickerTab === "items") {
        for (const it of bagItems) {
          if (q && !it.name.toLowerCase().includes(q)) continue;
          rows.push({
            label: it.name,
            meta: "×" + it.count + " · " + it.bags.join(", "),
            dim: false,
            pick: {
              type: "input",
              action: formatItemCommand(it.name, "me"),
              target: "",
              title: it.name.slice(0, 10),
              icon: "item",
            },
          });
        }
      } else if (state.pickerTab === "scripts") {
        if (!scriptsExists) {
          listEl.replaceChildren(el("li", { class: "htb-picker-empty", text: "Configure scriptsDir under Folders to browse .txt scripts." }));
          return;
        }
        for (const sc of scripts) {
          if (q && !sc.toLowerCase().includes(q)) continue;
          rows.push({
            label: sc,
            meta: "Windower script",
            dim: false,
            pick: {
              type: "macro",
              action: "exec " + sc,
              target: "",
              title: sc.replace(/\.txt$/i, "").slice(0, 10),
              icon: "",
            },
          });
        }
      }

      if (!rows.length) {
        listEl.replaceChildren(el("li", { class: "htb-picker-empty", text: "No matching items." }));
        return;
      }

      const nodes = rows.slice(0, 80).map((row) => {
        const li = el("li", { class: "htb-picker-row" + (row.dim ? " is-dim" : "") },
          el("div", { class: "htb-picker-info" },
            el("span", { class: "htb-picker-name", text: row.label }),
            el("span", { class: "htb-picker-meta", text: row.meta })
          ),
          el("div", { class: "htb-picker-acts" },
            el("button", {
              type: "button",
              class: "btn htb-btn-xs",
              disabled: isReadOnly ? "disabled" : null,
              text: "Set",
              onclick: () => onPick(row.pick, false),
            }),
            (canAddTier && row.pick.type === "ma")
              ? el("button", {
                  type: "button",
                  class: "btn htb-btn-xs",
                  disabled: isReadOnly ? "disabled" : null,
                  text: "+Tier",
                  onclick: () => onPick(row.pick, true),
                })
              : null
          )
        );
        return li;
      });
      const out = pickerNotice ? [el("li", { class: "htb-picker-empty", text: pickerNotice }), ...nodes] : nodes;
      listEl.replaceChildren(...out);
    };

    fillList();
    searchInput.addEventListener("input", () => { state.pickerQuery = searchInput.value; fillList(); });

    return el("div", { class: "htb-picker-box" },
      el("span", { class: "htb-subhead", text: "Quick picker (" + state.mainJob + (state.subJob ? "/" + state.subJob : "") + ")" }),
      tabBar,
      searchInput,
      listEl
    );
  }

  try {
    await loadFromServer();
  } catch (e) {
    main.append(callout("warn", "Could not load hotbars", String(e && e.message ? e.message : e)));
  }
});
