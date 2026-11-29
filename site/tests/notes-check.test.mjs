// SPDX-License-Identifier: GPL-3.0-only
// SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
import test from "node:test";
import assert from "node:assert/strict";
import {
  parentPath, descendantPaths, checkState, selectAllState,
  applyCheck, applyCheckAll, minimalDeleteSet, folderCounts, confirmDeleteText,
} from "../web/js/lib/notes-check.js";

const items = [
  { kind: "dir", name: "zz-tri", path: "zz-tri" },
  { kind: "dir", name: "zz-sub", path: "zz-tri/zz-sub" },
  { kind: "file", name: "zz-a.txt", path: "zz-tri/zz-sub/zz-a.txt" },
  { kind: "file", name: "zz-b.txt", path: "zz-tri/zz-sub/zz-b.txt" },
  { kind: "file", name: "zz-c.txt", path: "zz-tri/zz-c.txt" },
  { kind: "file", name: "zz-d.txt", path: "zz-tri/zz-d.txt" },
  { kind: "dir", name: "zz-empty", path: "zz-empty" },
  { kind: "file", name: "lone.txt", path: "lone.txt" },
];

const setOf = (...paths) => new Set(paths);
const states = (checked, paths) => Object.fromEntries(paths.map((p) => [p, checkState(items, checked, p)]));

test("parentPath splits on the last slash", () => {
  assert.equal(parentPath("zz-tri/zz-sub/zz-a.txt"), "zz-tri/zz-sub");
  assert.equal(parentPath("zz-tri"), null);
  assert.equal(parentPath(""), null);
});

test("descendantPaths includes nested folders and files", () => {
  assert.deepEqual(descendantPaths(items, "zz-tri").sort(), [
    "zz-tri/zz-c.txt", "zz-tri/zz-d.txt", "zz-tri/zz-sub",
    "zz-tri/zz-sub/zz-a.txt", "zz-tri/zz-sub/zz-b.txt",
  ].sort());
  assert.deepEqual(descendantPaths(items, "zz-tri/zz-sub").sort(), [
    "zz-tri/zz-sub/zz-a.txt", "zz-tri/zz-sub/zz-b.txt",
  ].sort());
  assert.deepEqual(descendantPaths(items, "zz-empty"), []);
  assert.deepEqual(descendantPaths(items, "lone.txt"), []);
});

test("checking a folder checks all of its descendants", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  for (const p of ["zz-tri", "zz-tri/zz-sub", "zz-tri/zz-sub/zz-a.txt", "zz-tri/zz-sub/zz-b.txt", "zz-tri/zz-c.txt", "zz-tri/zz-d.txt"]) {
    assert.equal(checkState(items, checked, p), "checked", p);
    assert.ok(checked.has(p), p);
  }
  assert.equal(checkState(items, checked, "lone.txt"), "unchecked");
  assert.equal(checkState(items, checked, "zz-empty"), "unchecked");
  assert.equal(selectAllState(items, checked), "indeterminate");
});

test("unchecking a folder unchecks all of its descendants", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  applyCheck(items, checked, "zz-tri", false);
  assert.equal(checked.size, 0);
  assert.equal(checkState(items, checked, "zz-tri"), "unchecked");
  assert.equal(checkState(items, checked, "zz-tri/zz-sub"), "unchecked");
  assert.equal(checkState(items, checked, "zz-tri/zz-sub/zz-a.txt"), "unchecked");
});

test("unchecking one child makes the parent and grandparent indeterminate", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  applyCheck(items, checked, "zz-tri/zz-sub/zz-a.txt", false);
  const s = states(checked, ["zz-tri", "zz-tri/zz-sub", "zz-tri/zz-sub/zz-a.txt", "zz-tri/zz-sub/zz-b.txt", "zz-tri/zz-c.txt"]);
  assert.deepEqual(s, {
    "zz-tri": "indeterminate",
    "zz-tri/zz-sub": "indeterminate",
    "zz-tri/zz-sub/zz-a.txt": "unchecked",
    "zz-tri/zz-sub/zz-b.txt": "checked",
    "zz-tri/zz-c.txt": "checked",
  });
  assert.equal(checked.has("zz-tri"), false);
  assert.equal(checked.has("zz-tri/zz-sub"), false);
  assert.equal(checked.has("zz-tri/zz-sub/zz-a.txt"), false);
});

test("checking the last unchecked child checks the parent and ancestors", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  applyCheck(items, checked, "zz-tri/zz-sub/zz-a.txt", false);
  applyCheck(items, checked, "zz-tri/zz-sub/zz-a.txt", true);
  assert.equal(checkState(items, checked, "zz-tri/zz-sub"), "checked");
  assert.equal(checkState(items, checked, "zz-tri"), "checked");
  assert.ok(checked.has("zz-tri") && checked.has("zz-tri/zz-sub"));
});

test("empty folder checks only itself", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-empty", true);
  assert.deepEqual([...checked], ["zz-empty"]);
  assert.equal(checkState(items, checked, "zz-empty"), "checked");
  applyCheck(items, checked, "zz-empty", false);
  assert.equal(checked.size, 0);
});

test("select all checks every item, including nested ones, and clears the same way", () => {
  const checked = setOf();
  applyCheckAll(items, checked, true);
  assert.equal(selectAllState(items, checked), "checked");
  assert.equal(checked.size, items.length);
  for (const it of items) assert.equal(checkState(items, checked, it.path), "checked", it.path);
  applyCheckAll(items, checked, false);
  assert.equal(selectAllState(items, checked), "unchecked");
  assert.equal(checked.size, 0);
});

test("select all is mixed when only some items are checked", () => {
  const checked = setOf();
  applyCheck(items, checked, "lone.txt", true);
  assert.equal(selectAllState(items, checked), "indeterminate");
  applyCheck(items, checked, "zz-tri", true);
  applyCheck(items, checked, "zz-empty", true);
  assert.equal(selectAllState(items, checked), "checked");
});

test("minimal set: a fully checked folder is one root and omits its children", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  assert.deepEqual(minimalDeleteSet(items, checked), ["zz-tri"]);
});

test("minimal set: a partially checked folder is not deleted, only its checked descendants", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  applyCheck(items, checked, "zz-tri/zz-d.txt", false);
  // zz-sub is still fully checked; zz-c is checked; zz-d is not; zz-tri is mixed
  assert.equal(checkState(items, checked, "zz-tri"), "indeterminate");
  assert.deepEqual(minimalDeleteSet(items, checked), ["zz-tri/zz-sub", "zz-tri/zz-c.txt"]);
});

test("minimal set: a fully checked subfolder plus a single file", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri/zz-sub", true);
  applyCheck(items, checked, "zz-tri/zz-c.txt", true);
  assert.equal(checkState(items, checked, "zz-tri"), "indeterminate");
  assert.equal(checkState(items, checked, "zz-tri/zz-sub"), "checked");
  assert.deepEqual(minimalDeleteSet(items, checked), ["zz-tri/zz-sub", "zz-tri/zz-c.txt"]);
});

test("confirm text lists a fully checked folder with counts, not its children", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  const roots = minimalDeleteSet(items, checked);
  const text = confirmDeleteText(items, roots);
  assert.equal(text, "Delete the folder zz-tri? It holds 4 files and 1 subfolder.");
  assert.ok(!text.includes("zz-a.txt") && !text.includes("zz-sub") || text.startsWith("Delete the folder zz-tri?"));
  assert.ok(!/zz-tri\/zz-sub/.test(text));
  assert.ok(!text.includes("zz-c.txt"));
});

test("confirm text for a fully checked subfolder plus a file names those two roots", () => {
  const checked = setOf();
  applyCheck(items, checked, "zz-tri/zz-sub", true);
  applyCheck(items, checked, "zz-tri/zz-c.txt", true);
  const roots = minimalDeleteSet(items, checked);
  const text = confirmDeleteText(items, roots);
  assert.equal(
    text,
    "Delete 2 selected items? zz-tri/zz-sub (folder, 2 files, 0 subfolders); zz-tri/zz-c.txt.",
  );
  assert.ok(!text.includes("zz-a.txt") && !text.includes("zz-b.txt"));
  assert.ok(!text.includes("zz-d.txt"));
});

test("folderCounts covers nested files and subfolders", () => {
  assert.deepEqual(folderCounts(items, "zz-tri"), { files: 4, folders: 1 });
  assert.deepEqual(folderCounts(items, "zz-tri/zz-sub"), { files: 2, folders: 0 });
  assert.deepEqual(folderCounts(items, "zz-empty"), { files: 0, folders: 0 });
});

test("collapsed or not does not change state: descendants stay in the set", () => {
  // The tree's expanded flag is visual only; applyCheck always walks every item.
  const checked = setOf();
  applyCheck(items, checked, "zz-tri", true);
  assert.ok(checked.has("zz-tri/zz-sub/zz-a.txt"));
  applyCheck(items, checked, "zz-tri/zz-sub/zz-b.txt", false);
  assert.equal(checkState(items, checked, "zz-tri/zz-sub"), "indeterminate");
  assert.equal(checkState(items, checked, "zz-tri"), "indeterminate");
});
