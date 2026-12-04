// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
import { el, initPage, callout, SITE_VERSION } from "../ui.js";
import { fmtBytes, fmtTime } from "../lib/format.js";
import { siteAddress, writeRefuseText } from "../lib/site-errors.js";
import { applyCheck, applyCheckAll, checkState, selectAllState, minimalDeleteSet, folderCounts, confirmDeleteText, wordCount } from "../lib/notes-check.js";

// Mirrors server rules (website.md §1 Notes API). The server re-checks everything.
export const ALLOWED = [".md", ".txt", ".pdf", ".png", ".jpg", ".jpeg", ".gif", ".webp"];
export const MAX_BYTES = 25 * 1024 * 1024;
export const MAX_PATH_DEPTH = 8;
export const MAX_REL_PATH = 200;
const ICON = { md: "MD", txt: "TXT", pdf: "PDF", png: "IMG", jpg: "IMG", jpeg: "IMG", gif: "IMG", webp: "IMG" };
const LS_EXPANDED = (key) => `ffxi.notes.expanded.${key}`;
const LS_FOLDER = (key) => `ffxi.notes.folder.${key}`;

export function precheck(file) {
  const name = file.name || "";
  const ext = (name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  if (!ALLOWED.includes(ext)) return `${name}: only ${ALLOWED.join(" ")} files can be added.`;
  if (file.size > MAX_BYTES) return `${name}: larger than 25 MB.`;
  if (/[\\/:*?"<>|\x00-\x1f]/.test(name) || name.startsWith(".") || /[. ]$/.test(name) || name.includes("..")) return `${name}: rename the file (it has characters Windows does not allow).`;
  if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(name)) return `${name}: that name is reserved by Windows; rename it.`;
  if (name.length > 100) return `${name}: name is longer than 100 characters.`;
  return null;
}

export function precheckFolderName(name) {
  if (!name) return "Give the folder a name.";
  if (/[\\/:*?"<>|\x00-\x1f]/.test(name) || name.startsWith(".") || /[. ]$/.test(name) || name.includes("..")) return `${name}: that folder name has characters Windows does not allow.`;
  if (/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\.|$)/i.test(name)) return `${name}: that name is reserved by Windows; choose another.`;
  if (name.length > 100) return `${name}: name is longer than 100 characters.`;
  if (/\.(part|tmp|old)$/i.test(name)) return `${name}: that folder name is not allowed.`;
  return null;
}

export function joinNotePath(folder, rel) {
  const a = String(folder || "").replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
  const b = String(rel || "").replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
  if (!a) return b;
  if (!b) return a;
  return `${a}/${b}`;
}

export function encodeNotePath(path) {
  return String(path || "").split("/").filter(Boolean).map(encodeURIComponent).join("/");
}

export function precheckRel(rel, file) {
  const path = String(rel || "").replace(/\\/g, "/").replace(/^\/+|\/+$/g, "");
  if (!path) return "the path is empty.";
  if (path.length > MAX_REL_PATH) return `${path}: the path is too long.`;
  const parts = path.split("/");
  if (parts.length > MAX_PATH_DEPTH) return `${path}: the folder path is too deep.`;
  for (let i = 0; i < parts.length - (file ? 1 : 0); i++) {
    const bad = precheckFolderName(parts[i]);
    if (bad) return `${path}: not added — ${bad}`;
  }
  if (file) {
    const bad = precheck(file);
    if (bad) return bad;
  }
  return null;
}

const SERVER_MSG = { 400: "the file name is not allowed", 404: "unknown character", 409: "an upload with that name is still in progress", 411: "the browser did not send the file size", 413: "the file is larger than 25 MB", 415: "that file type is not allowed or its content does not match its extension" };

export { siteAddress };

/** Plain-English refusal for a failed notes upload or mkdir. */
export function uploadRefuseText(fileName, status, body, pageOrigin, site, extra = {}) {
  return writeRefuseText(fileName, status, body, pageOrigin, site, { verb: "not added", ...extra });
}

export function buildTree(items) {
  const root = [];
  const byPath = new Map();
  const list = Array.isArray(items) ? items.slice() : [];
  list.sort((a, b) => String(a.path || a.name).localeCompare(String(b.path || b.name), undefined, { sensitivity: "base" }));
  for (const it of list) {
    const path = it.path || it.name;
    const node = { ...it, path, children: [] };
    byPath.set(path, node);
  }
  for (const it of list) {
    const path = it.path || it.name;
    const node = byPath.get(path);
    const slash = path.lastIndexOf("/");
    if (slash === -1) root.push(node);
    else {
      const parent = byPath.get(path.slice(0, slash));
      if (parent) parent.children.push(node);
      else root.push(node);
    }
  }
  const sortKids = (nodes) => {
    nodes.sort((a, b) => (a.kind === b.kind ? a.name.localeCompare(b.name, undefined, { sensitivity: "base" }) : a.kind === "dir" ? -1 : 1));
    nodes.forEach((n) => n.children && sortKids(n.children));
  };
  sortKids(root);
  return root;
}

const readLS = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } };
const writeLS = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* storage off */ } };

initPage("notes", async ({ main, char }) => {
  document.body.classList.add("page-notes");
  document.documentElement.classList.add("page-notes");
  const key = String(char.key || "").toLowerCase();
  const listEl = el("ul", { class: "note-list note-tree" });
  const viewer = el("div", { class: "card viewer" }, el("p", { class: "empty", text: "Pick a note to view it." }));
  const msg = el("div", { class: "msg notes-status", role: "status", "aria-live": "polite" });
  const intoEl = el("p", { class: "small", id: "note-into" });
  const input = el("input", { type: "file", multiple: true, accept: ALLOWED.join(","), class: "hidden", id: "note-file" });
  const folderInput = el("input", { type: "file", class: "hidden", id: "note-folder" });
  folderInput.setAttribute("webkitdirectory", "");
  folderInput.setAttribute("directory", "");
  folderInput.multiple = true;
  const newBtn = el("button", { type: "button", class: "btn", id: "note-new-folder", text: "New folder" });
  const folderForm = el("div", { class: "note-new-folder hidden", id: "note-new-folder-form" },
    el("label", { class: "small", for: "note-new-folder-name", text: "Folder name" }),
    el("input", { type: "text", id: "note-new-folder-name", maxlength: "100", autocomplete: "off" }),
    el("button", { type: "button", class: "btn primary", id: "note-new-folder-create", text: "Create" }),
    el("button", { type: "button", class: "btn", id: "note-new-folder-cancel", text: "Cancel" }));
  const selectAll = el("input", { type: "checkbox", id: "note-select-all", class: "note-check" });
  const selectAllLabel = el("label", { class: "note-select-all", for: "note-select-all" }, selectAll, " Select all");
  const deleteBtn = el("button", { type: "button", class: "btn danger", id: "note-delete-selected", text: "Delete selected", disabled: true });
  const toolbar = el("div", { class: "notes-toolbar" }, selectAllLabel, deleteBtn);
  const dropHelp = "md, txt, pdf, png, jpg, gif, webp · up to 25 MB · files are never overwritten; tick the boxes and use Delete selected to remove notes";
  const drop = el("div", { class: "dropzone", tabindex: "0", title: dropHelp },
    el("div", { class: "dropzone-line" },
      el("span", { class: "dropzone-label", text: "Drop files or a folder here" }),
      el("label", { for: "note-file", class: "btn primary", text: "choose files" }),
      el("label", { for: "note-folder", class: "btn", text: "choose a folder" })),
    intoEl,
    input, folderInput);
  const titleBtn = el("button", { type: "button", class: "note-root", id: "note-root", text: "Notes", title: "Upload into the Notes folder" });
  const head = el("div", { class: "note-head" }, titleBtn, newBtn);
  main.append(callout("info", "Notes stay on this PC.", `Files are saved in ${char.dataDir}\\notes\\ next to the addon data. Tick the boxes and use Delete selected to remove a file or folder.`));
  main.append(msg);
  const treeCard = el("section", { class: "card notes-tree-card" }, head, toolbar, folderForm, listEl);
  const dropCard = el("div", { class: "card notes-drop-card" }, drop);
  const side = el("div", { class: "notes-side" }, treeCard, dropCard);
  main.append(el("div", { class: "notes-layout" }, side, viewer));

  let current = null;
  let selectedFolder = readLS(LS_FOLDER(key), "") || "";
  let expanded = new Set();
  try { JSON.parse(readLS(LS_EXPANDED(key), "[]")).forEach((p) => expanded.add(p)); } catch (e) { /* ignore */ }
  let items = [];
  let openSeq = 0;
  const checked = new Set();

  const showInto = () => {
    intoEl.textContent = selectedFolder ? `Uploading into ${selectedFolder}.` : "Uploading into the Notes folder.";
    titleBtn.setAttribute("data-selected", selectedFolder ? "false" : "true");
  };
  const saveExpanded = () => writeLS(LS_EXPANDED(key), JSON.stringify([...expanded]));
  const setFolder = (path) => { selectedFolder = path || ""; writeLS(LS_FOLDER(key), selectedFolder); showInto(); drawTree(); };
  const showMsg = (...nodes) => { msg.replaceChildren(...nodes); };
  const allPaths = () => items.map((x) => x.path || x.name).filter(Boolean);

  function updateToolbar() {
    const known = new Set(allPaths());
    [...checked].forEach((p) => { if (!known.has(p)) checked.delete(p); });
    const sa = selectAllState(items, checked);
    selectAll.checked = sa === "checked";
    selectAll.indeterminate = sa === "indeterminate";
    const n = minimalDeleteSet(items, checked).length;
    deleteBtn.disabled = n === 0;
    deleteBtn.textContent = n ? `Delete selected (${n})` : "Delete selected";
  }

  showInto();

  // Opening or focusing a wide row must not shift the tree sideways
  // (that clips the root folder checkbox). For a short window after a
  // click or keyboard focus, snap any browser scroll-into-view back.
  let heldScrollLeft = 0;
  let hScrollLock = false;
  let hScrollUnlock = 0;
  const rememberHScroll = () => { if (!hScrollLock) heldScrollLeft = listEl.scrollLeft; };
  const restoreHScroll = () => { listEl.scrollLeft = heldScrollLeft; };
  const armHScrollLock = () => {
    rememberHScroll();
    hScrollLock = true;
    restoreHScroll();
    clearTimeout(hScrollUnlock);
    const tick = () => restoreHScroll();
    requestAnimationFrame(() => {
      tick();
      requestAnimationFrame(() => {
        tick();
        hScrollUnlock = setTimeout(() => { tick(); hScrollLock = false; }, 80);
      });
    });
  };
  listEl.addEventListener("pointerdown", armHScrollLock, true);
  listEl.addEventListener("mousedown", armHScrollLock, true);
  listEl.addEventListener("keydown", armHScrollLock, true);
  listEl.addEventListener("focusin", armHScrollLock, true);
  listEl.addEventListener("scroll", () => { if (hScrollLock) restoreHScroll(); });

  function drawTree() {
    const x = listEl.scrollLeft, y = listEl.scrollTop;
    const tree = buildTree(items);
    if (!items.length) {
      listEl.replaceChildren(el("li", { class: "empty", text: "No notes yet." }));
      updateToolbar();
      listEl.scrollLeft = x;
      listEl.scrollTop = y;
      heldScrollLeft = x;
      return;
    }
    const render = (nodes) => {
      const ulKids = [];
      for (const n of nodes) {
        const check = el("input", { type: "checkbox", class: "note-check", "data-path": n.path, "aria-label": `Select ${n.path}` });
        const st = checkState(items, checked, n.path);
        check.checked = st === "checked";
        check.indeterminate = st === "indeterminate";
        check.addEventListener("click", (e) => e.stopPropagation());
        check.addEventListener("change", () => {
          applyCheck(items, checked, n.path, check.checked);
          drawTree();
        });
        if (n.kind === "dir") {
          const open = expanded.has(n.path);
          const twist = el("button", { type: "button", class: "twist", "aria-expanded": open ? "true" : "false", "aria-label": open ? `Collapse ${n.name}` : `Expand ${n.name}`, "data-path": n.path, text: open ? "▾" : "▸" });
          twist.addEventListener("click", (e) => { e.stopPropagation(); if (expanded.has(n.path)) expanded.delete(n.path); else expanded.add(n.path); saveExpanded(); drawTree(); });
          const nameBtn = el("button", { type: "button", class: "name folder-name", "data-path": n.path, "data-selected": selectedFolder === n.path ? "true" : null, title: n.path },
            el("span", { class: "label", text: n.name }));
          nameBtn.addEventListener("click", () => setFolder(n.path));
          const row = el("div", { class: "row", title: n.path }, check, twist, nameBtn);
          const li = el("li", { class: "folder", "data-path": n.path }, row);
          if (open && n.children && n.children.length) li.append(render(n.children));
          else if (open) li.append(el("ul", {}, el("li", { class: "empty", text: "Empty folder." })));
          ulKids.push(li);
        } else {
          const when = fmtTime(new Date((n.mtime || 0) * 1000).toISOString());
          const metaText = `${fmtBytes(n.size)} · ${when}`;
          const tip = `${n.path} · ${metaText}`;
          const typ = el("span", { class: "note-type", text: ICON[n.type] || "?" });
          const btn = el("button", { type: "button", class: "name", "data-name": n.name, "data-path": n.path, "aria-current": n.path === current ? "true" : null, title: tip },
            el("span", { class: "label", text: n.name }));
          btn.addEventListener("click", () => open(n));
          const meta = el("span", { class: "meta", title: tip, text: metaText });
          ulKids.push(el("li", { class: "file", "data-path": n.path }, el("div", { class: "row", title: tip }, check, typ, btn, meta)));
        }
      }
      return el("ul", {}, ...ulKids);
    };
    listEl.replaceChildren(...render(tree).children);
    updateToolbar();
    listEl.scrollLeft = x;
    listEl.scrollTop = y;
    heldScrollLeft = x;
  }

  selectAll.addEventListener("change", () => {
    applyCheckAll(items, checked, selectAll.checked);
    drawTree();
  });
  deleteBtn.addEventListener("click", () => {
    if (deleteBtn.disabled) {
      showMsg(el("div", { class: "msg err", text: "Select a note or folder first." }));
      return;
    }
    askDeleteSelected();
  });

  async function refresh(select) {
    try {
      const r = await fetch(`/api/notes/${encodeURIComponent(key)}`, { cache: "no-store" });
      if (!r.ok) {
        items = [];
        showMsg(el("div", { class: "msg err", text: writeRefuseText("notes", r.status, await r.json().catch(() => null), window.location.origin, siteAddress(), { verb: "not loaded", headers: r.headers, pageVersion: SITE_VERSION }) }));
      } else {
        items = await r.json();
        if (!Array.isArray(items)) items = [];
      }
    } catch (e) { items = []; showMsg(el("div", { class: "msg err", text: "Could not load notes — the site server is not reachable." })); }
    items = items.map((x) => (x.path || x.kind ? x : { ...x, path: x.name, kind: "file" }));
    if (selectedFolder && selectedFolder !== "" && !items.some((x) => x.kind === "dir" && x.path === selectedFolder)) {
      selectedFolder = "";
      writeLS(LS_FOLDER(key), "");
      showInto();
    }
    drawTree();
    if (select) {
      const f = items.find((x) => x.kind !== "dir" && (x.path === select || x.name === select));
      if (f) open(f);
    }
  }

  async function open(f) {
    const seq = ++openSeq;
    const path = f.path || f.name;
    current = path;
    listEl.querySelectorAll("button.name").forEach((b) => b.setAttribute("aria-current", b.dataset.path === path ? "true" : "false"));
    armHScrollLock();
    const url = `/notes/${encodeURIComponent(key)}/${encodeNotePath(path)}`;
    const headEl = el("div", { class: "card-head" }, el("h3", { text: path }), el("a", { href: url, target: "_blank", rel: "noopener noreferrer", text: "open in new tab" }));
    if (f.type === "md" || f.type === "txt") {
      let text = "";
      try { const r = await fetch(url, { cache: "no-store" }); text = r.ok ? await r.text() : ""; } catch (e) { text = ""; }
      if (seq !== openSeq) return;
      if (f.type === "txt") { viewer.replaceChildren(headEl, el("pre", { text })); return; }
      const body = el("div", { class: "md-body" });
      if (window.marked && window.DOMPurify) {
        const html = window.marked.parse(text, { async: false, gfm: true });
        body.append(window.DOMPurify.sanitize(html, { RETURN_DOM_FRAGMENT: true, FORBID_TAGS: ["style", "form", "input", "button", "iframe", "object", "embed"], FORBID_ATTR: ["style"] }));
      } else body.append(el("pre", { text }));
      viewer.replaceChildren(headEl, body);
    } else if (f.type === "pdf") {
      viewer.replaceChildren(headEl, el("iframe", { src: url, title: f.name }));
    } else {
      const img = el("img", { class: "view-img", src: url, alt: f.name, title: "Click to zoom to 100%" });
      const zoomBtn = el("button", { type: "button", class: "btn", id: "note-zoom", text: "Zoom to 100%" });
      const setZoom = (on) => {
        img.classList.toggle("zoomed", on);
        zoomBtn.textContent = on ? "Fit to pane" : "Zoom to 100%";
      };
      img.addEventListener("click", () => setZoom(!img.classList.contains("zoomed")));
      zoomBtn.addEventListener("click", () => setZoom(!img.classList.contains("zoomed")));
      headEl.append(zoomBtn);
      viewer.replaceChildren(headEl, el("div", { class: "view-img-wrap" }, img));
    }
  }

  function selectedRoots() {
    return minimalDeleteSet(items, checked);
  }

  function confirmDeleteTextFor(roots) {
    return confirmDeleteText(items, roots);
  }

  function askDeleteSelected() {
    const roots = selectedRoots();
    if (!roots.length) {
      showMsg(el("div", { class: "msg err", text: "Select a note or folder first." }));
      return;
    }
    const backdrop = el("div", { class: "note-dialog-back", id: "note-dialog-back" });
    const cancel = el("button", { type: "button", class: "btn", id: "note-del-cancel", text: "Cancel" });
    const label = roots.length === 1 ? `Delete ${roots[0]}` : `Delete ${roots.length} items`;
    const danger = el("button", { type: "button", class: "btn danger", id: "note-del-confirm", text: label });
    const dialog = el("div", { class: "note-dialog", role: "dialog", "aria-modal": "true", "aria-labelledby": "note-del-title" },
      el("p", { id: "note-del-title", class: "note-del-title", text: confirmDeleteTextFor(roots) }),
      el("div", { class: "note-dialog-actions" }, cancel, danger));
    backdrop.append(dialog);
    const close = () => { backdrop.remove(); };
    cancel.addEventListener("click", close);
    backdrop.addEventListener("click", (e) => { if (e.target === backdrop) close(); });
    const onKey = (e) => { if (e.key === "Escape") { e.preventDefault(); close(); document.removeEventListener("keydown", onKey); } };
    document.addEventListener("keydown", onKey);
    danger.addEventListener("click", async () => {
      danger.disabled = true;
      cancel.disabled = true;
      await performDeleteRoots(roots);
      document.removeEventListener("keydown", onKey);
      close();
    });
    document.body.append(backdrop);
    cancel.focus();
  }

  function clearViewer() {
    current = null;
    viewer.replaceChildren(el("p", { class: "empty", text: "Pick a note to view it." }));
  }

  function expectCount(path, isDir) {
    if (!isDir) return 1;
    const { files, folders } = folderCounts(items, path);
    return 1 + files + folders;
  }

  async function performDeleteRoots(roots) {
    const out = [];
    let anyOk = false;
    for (const path of roots) {
      const item = items.find((x) => (x.path || x.name) === path);
      const isDir = !!(item && item.kind === "dir");
      try {
        const expect = expectCount(path, isDir);
        const r = await fetch(`/api/notes/${encodeURIComponent(key)}/${encodeNotePath(path)}?expect=${expect}`, {
          method: "DELETE", headers: { "X-FFXI-Site": "1" },
        });
        let j = null;
        try { j = await r.json(); } catch (e) { j = null; }
        if (r.status === 200 && j && j.ok) {
          anyOk = true;
          const bits = [];
          if (j.files) bits.push(wordCount(j.files, "file", "files"));
          if (j.folders) bits.push(wordCount(j.folders, "folder", "folders"));
          out.push({ ok: true, text: `Deleted ${path}${bits.length ? " (" + bits.join(", ") + ")" : ""}.` });
          const prefix = path + "/";
          if (current === path || (current && current.startsWith(prefix))) clearViewer();
          if (selectedFolder === path || (selectedFolder && selectedFolder.startsWith(prefix))) setFolder("");
          expanded.delete(path);
          [...expanded].forEach((p) => { if (p.startsWith(prefix)) expanded.delete(p); });
          checked.delete(path);
          [...checked].forEach((p) => { if (p === path || p.startsWith(prefix)) checked.delete(p); });
        } else {
          out.push({ ok: false, text: writeRefuseText(path, r.status, j, window.location.origin, siteAddress(), { verb: "not deleted", isDir, headers: r.headers, expected: expect, pageVersion: SITE_VERSION }) });
        }
      } catch (e) {
        out.push({ ok: false, text: `${path}: not deleted: the site server is not reachable.` });
      }
    }
    saveExpanded();
    showMsg(...out.map((o) => el("div", { class: `msg ${o.ok ? "ok" : "err"}`, text: o.text })));
    if (anyOk) await refresh();
  }

  async function mkdir(path) {
    const r = await fetch(`/api/notes/${encodeURIComponent(key)}/${encodeNotePath(path)}?mkdir=1`, { method: "PUT", body: "", headers: { "X-FFXI-Site": "1" } });
    let j = null;
    try { j = await r.json(); } catch (e) { j = null; }
    return { status: r.status, body: j, headers: r.headers };
  }

  async function uploadEntries(entries, { skipExistingDir = true } = {}) {
    const out = [];
    let last = null;
    const dirs = [...new Set(entries.filter((e) => e.dir).map((e) => e.rel))].sort((a, b) => a.split("/").length - b.split("/").length || a.localeCompare(b));
    for (const d of dirs) {
      const bad = precheckRel(d);
      if (bad) { out.push({ ok: false, text: bad }); continue; }
      try {
        const r = await mkdir(d);
        if (r.status === 201) out.push({ ok: true, text: `Created folder ${d}.` });
        else if (r.status === 409 && skipExistingDir) { /* already there */ }
        else out.push({ ok: false, text: uploadRefuseText(d, r.status, r.body, window.location.origin, siteAddress(), { isDir: true, relPath: d, headers: r.headers, pageVersion: SITE_VERSION }) });
      } catch (e) { out.push({ ok: false, text: `${d}: not added — the site server is not reachable.` }); }
    }
    for (const e of entries) {
      if (e.dir) continue;
      const { file, rel } = e;
      const bad = precheckRel(rel, file);
      if (bad) { out.push({ ok: false, text: bad }); continue; }
      try {
        const r = await fetch(`/api/notes/${encodeURIComponent(key)}/${encodeNotePath(rel)}`, { method: "PUT", body: file, headers: { "X-FFXI-Site": "1" } });
        let j = null;
        try { j = await r.json(); } catch (err) { j = null; }
        if (r.status === 201) {
          last = (j && (j.path || j.name)) || rel;
          const shown = (j && j.path) || (j && j.name) || rel;
          const original = rel.split("/").pop();
          out.push({ ok: true, text: shown === rel || (j && j.name) === original ? `Added ${shown}.` : `Added as ${shown} (a note named ${original} already exists).` });
        } else out.push({ ok: false, text: uploadRefuseText(rel, r.status, j, window.location.origin, siteAddress(), { headers: r.headers, pageVersion: SITE_VERSION }) });
      } catch (err) { out.push({ ok: false, text: `${rel}: not added — the site server is not reachable.` }); }
    }
    showMsg(...out.map((o) => el("div", { class: `msg ${o.ok ? "ok" : "err"}`, text: o.text })));
    for (const e of entries) {
      const parts = e.rel.split("/");
      const end = e.dir ? parts.length : parts.length - 1;
      let acc = "";
      for (let i = 0; i < end; i++) { acc = acc ? acc + "/" + parts[i] : parts[i]; expanded.add(acc); }
    }
    saveExpanded();
    await refresh(last);
  }

  const into = (rel) => joinNotePath(selectedFolder, rel);

  input.addEventListener("change", () => {
    uploadEntries([...input.files].map((f) => ({ file: f, rel: into(f.name.normalize("NFC")) })));
    input.value = "";
  });
  folderInput.addEventListener("change", () => {
    const files = [...folderInput.files];
    const entries = files.map((f) => ({ file: f, rel: into((f.webkitRelativePath || f.name).replace(/\\/g, "/")) }));
    const dirs = new Set();
    for (const e of entries) {
      const parts = e.rel.split("/");
      let acc = "";
      for (let i = 0; i < parts.length - 1; i++) { acc = acc ? acc + "/" + parts[i] : parts[i]; dirs.add(acc); }
    }
    uploadEntries([...[...dirs].map((d) => ({ dir: true, rel: d })), ...entries]);
    folderInput.value = "";
  });

  async function walkEntry(entry, prefix, files, dirs) {
    const rel = prefix ? prefix + "/" + entry.name : entry.name;
    if (entry.isDirectory) {
      dirs.add(rel);
      const reader = entry.createReader();
      const all = [];
      for (;;) {
        const batch = await new Promise((res, rej) => reader.readEntries(res, rej));
        if (!batch.length) break;
        all.push(...batch);
      }
      for (const ch of all) await walkEntry(ch, rel, files, dirs);
    } else if (entry.isFile) {
      const file = await new Promise((res, rej) => entry.file(res, rej));
      files.push({ file, rel });
    }
  }

  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("over")));
  drop.addEventListener("drop", async (e) => {
    e.preventDefault();
    const items = [...(e.dataTransfer?.items || [])];
    const canWalk = items.some((it) => it.webkitGetAsEntry && it.webkitGetAsEntry());
    if (canWalk) {
      const files = [], dirs = new Set();
      for (const it of items) {
        const ent = it.webkitGetAsEntry && it.webkitGetAsEntry();
        if (ent) await walkEntry(ent, "", files, dirs);
      }
      const entries = [...[...dirs].map((d) => ({ dir: true, rel: into(d) })), ...files.map((f) => ({ file: f.file, rel: into(f.rel) }))];
      await uploadEntries(entries);
      return;
    }
    await uploadEntries([...(e.dataTransfer?.files || [])].map((f) => ({ file: f, rel: into(f.name.normalize("NFC")) })));
  });

  titleBtn.addEventListener("click", () => setFolder(""));
  newBtn.addEventListener("click", () => {
    folderForm.classList.remove("hidden");
    const inp = folderForm.querySelector("#note-new-folder-name");
    inp.value = "";
    inp.focus();
  });
  folderForm.querySelector("#note-new-folder-cancel").addEventListener("click", () => folderForm.classList.add("hidden"));
  folderForm.querySelector("#note-new-folder-create").addEventListener("click", async () => {
    const name = folderForm.querySelector("#note-new-folder-name").value.normalize("NFC").trim();
    const bad = precheckFolderName(name);
    if (bad) { showMsg(el("div", { class: "msg err", text: bad })); return; }
    const path = into(name);
    const deep = precheckRel(path);
    if (deep) { showMsg(el("div", { class: "msg err", text: deep })); return; }
    try {
      const r = await mkdir(path);
      if (r.status === 201) {
        showMsg(el("div", { class: "msg ok", text: `Created folder ${path}.` }));
        folderForm.classList.add("hidden");
        expanded.add(path);
        saveExpanded();
        setFolder(path);
        await refresh();
      } else {
        showMsg(el("div", { class: "msg err", text: uploadRefuseText(path, r.status, r.body, window.location.origin, siteAddress(), { isDir: true, relPath: path, headers: r.headers, pageVersion: SITE_VERSION }) }));
      }
    } catch (e) {
      showMsg(el("div", { class: "msg err", text: `${path}: not added — the site server is not reachable.` }));
    }
  });

  if (window.marked) {
    // raw HTML inside notes is shown as text, never parsed as HTML (DOMPurify + CSP remain as further layers)
    const escapeHtml = (t) => String(t).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    window.marked.use({ renderer: { html(token) { return escapeHtml(typeof token === "string" ? token : token.text); } } });
  }
  if (window.DOMPurify) {
    window.DOMPurify.addHook("afterSanitizeAttributes", (node) => {
      if (node.tagName === "A") { node.setAttribute("target", "_blank"); node.setAttribute("rel", "noopener noreferrer"); }
    });
  }
  await refresh();
}, { autoRefresh: false });   // the Notes page has its own upload flow and shows no addon data: never reload it under an upload
