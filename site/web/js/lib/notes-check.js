// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
// Pure checkbox / delete-set helpers for the Notes tree. No DOM.

export function itemPath(it) {
  return (it && (it.path || it.name)) || "";
}

export function parentPath(path) {
  const s = String(path || "");
  const i = s.lastIndexOf("/");
  return i === -1 ? null : s.slice(0, i);
}

export function descendantPaths(items, folderPath) {
  const prefix = String(folderPath || "") + "/";
  const out = [];
  for (const it of Array.isArray(items) ? items : []) {
    const p = itemPath(it);
    if (p && p.startsWith(prefix)) out.push(p);
  }
  return out;
}

function allKnown(items) {
  const set = new Set();
  for (const it of Array.isArray(items) ? items : []) {
    const p = itemPath(it);
    if (p) set.add(p);
  }
  return set;
}

/** Folder is fully checked iff every descendant is in `checked` (empty folder: itself). */
export function checkState(items, checked, path) {
  const item = (Array.isArray(items) ? items : []).find((x) => itemPath(x) === path);
  if (!item || item.kind !== "dir") return checked.has(path) ? "checked" : "unchecked";
  const desc = descendantPaths(items, path);
  if (!desc.length) return checked.has(path) ? "checked" : "unchecked";
  let n = 0;
  for (const p of desc) if (checked.has(p)) n++;
  if (n === desc.length) return "checked";
  if (n === 0) return "unchecked";
  return "indeterminate";
}

export function selectAllState(items, checked) {
  const paths = [...allKnown(items)];
  if (!paths.length) return "unchecked";
  let n = 0;
  for (const p of paths) if (checked.has(p)) n++;
  if (n === paths.length) return "checked";
  if (n === 0) return "unchecked";
  return "indeterminate";
}

function syncAncestors(items, checked, path) {
  let p = parentPath(path);
  while (p) {
    const desc = descendantPaths(items, p);
    const all = desc.length > 0 && desc.every((d) => checked.has(d));
    if (all) checked.add(p);
    else checked.delete(p);
    p = parentPath(p);
  }
}

/** Check or uncheck `path` and all of its descendants, then fix ancestors. Mutates `checked`. */
export function applyCheck(items, checked, path, value) {
  const p0 = String(path || "");
  if (!p0) return checked;
  const targets = [p0, ...descendantPaths(items, p0)];
  for (const p of targets) {
    if (value) checked.add(p);
    else checked.delete(p);
  }
  syncAncestors(items, checked, p0);
  return checked;
}

/** Check or uncheck every item. Mutates `checked`. */
export function applyCheckAll(items, checked, value) {
  checked.clear();
  if (value) {
    for (const p of allKnown(items)) checked.add(p);
  }
  return checked;
}

/**
 * Minimal delete roots: a fully checked folder (in `checked`) stands in for
 * all of its descendants. Partially checked folders are not in `checked`,
 * so only their checked descendants are returned (with the same reduction).
 */
export function minimalDeleteSet(items, checked) {
  const known = allKnown(items);
  const paths = [...checked].filter((p) => known.has(p)).sort((a, b) => a.length - b.length || a.localeCompare(b));
  return paths.filter((p) => !paths.some((o) => o !== p && p.startsWith(o + "/")));
}

export function folderCounts(items, folderPath) {
  const prefix = folderPath + "/";
  let files = 0, folders = 0;
  for (const it of Array.isArray(items) ? items : []) {
    const p = itemPath(it);
    if (p === folderPath || !p.startsWith(prefix)) continue;
    if (it.kind === "dir") folders++;
    else files++;
  }
  return { files, folders };
}

export function wordCount(n, one, many) {
  return `${n} ${n === 1 ? one : many}`;
}

export function confirmDeleteText(items, roots) {
  if (roots.length === 1) {
    const item = (Array.isArray(items) ? items : []).find((x) => itemPath(x) === roots[0]);
    if (item && item.kind === "dir") {
      const { files, folders } = folderCounts(items, item.path || roots[0]);
      return `Delete the folder ${item.path || roots[0]}? It holds ${wordCount(files, "file", "files")} and ${wordCount(folders, "subfolder", "subfolders")}.`;
    }
    return `Delete the file ${roots[0]}?`;
  }
  const bits = roots.map((p) => {
    const item = (Array.isArray(items) ? items : []).find((x) => itemPath(x) === p);
    if (item && item.kind === "dir") {
      const { files, folders } = folderCounts(items, p);
      return `${p} (folder, ${wordCount(files, "file", "files")}, ${wordCount(folders, "subfolder", "subfolders")})`;
    }
    return p;
  });
  return `Delete ${roots.length} selected items? ${bits.join("; ")}.`;
}
