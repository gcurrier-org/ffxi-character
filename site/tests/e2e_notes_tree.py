# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
"""Browser checks for the Notes folder tree. Starts its own server so it
does not depend on the shared :8765 process (which may be running older code)."""
import json, os, shutil, sys, tempfile, threading
from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(SITE, "server"))
import server  # noqa: E402

def make_png(w=80, h=60, rgb=(32, 96, 160)):
    import struct, zlib
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xffffffff)
    raw = b"".join(b"\x00" + (bytes(rgb) * w) for _ in range(h))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))

PNG = make_png()


results = []

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))


def pane_metrics(pg):
    return pg.evaluate("""() => {
      const se = document.scrollingElement;
      const box = (s) => {
        const el = document.querySelector(s);
        if (!el) return null;
        const r = el.getBoundingClientRect();
        const cs = getComputedStyle(el);
        return { bottom: r.bottom, top: r.top, h: r.height, scrollH: el.scrollHeight, clientH: el.clientHeight,
                 scrollW: el.scrollWidth, clientW: el.clientWidth,
                 overflowY: cs.overflowY, overflowX: cs.overflowX };
      };
      return {
        innerH: window.innerHeight,
        innerW: window.innerWidth,
        pageH: se ? se.scrollHeight : -1,
        pageClient: se ? se.clientHeight : -1,
        devicePixelRatio: window.devicePixelRatio,
        htmlOverflow: getComputedStyle(document.documentElement).overflow,
        bodyOverflow: getComputedStyle(document.body).overflow,
        head: box('.site-head'),
        side: box('.notes-side'),
        tree: box('.note-list'),
        viewer: box('.viewer'),
        foot: box('.foot'),
        msg: box('[role=status]'),
        layout: box('.notes-layout'),
        drop: box('.dropzone'),
        dropCard: box('.notes-drop-card'),
      };
    }""")


def check_layout(pg, label):
    m = pane_metrics(pg)
    inner = m["innerH"]
    check(f"notes layout: page does not scroll {label}",
          m["pageH"] <= inner + 1,
          str(m))
    for key in ("side", "viewer", "foot", "head"):
        b = m.get(key)
        check(f"notes layout: {key} bottom fits the viewport {label}",
              b is not None and b["bottom"] <= inner + 1,
              str(m.get(key)))
    # visible status (not clipped off-screen)
    if m.get("msg"):
        check(f"notes layout: status line is in view {label}",
              m["msg"]["top"] >= 0 and m["msg"]["bottom"] <= inner + 1,
              str(m["msg"]))
    drop = m.get("drop")
    check(f"notes layout: dropzone is not clipped {label}",
          drop is not None and drop["scrollH"] <= drop["clientH"] + 1
          and drop["top"] >= 0 and drop["bottom"] <= inner + 1,
          str(drop))
    return m


def check_tree_checkboxes(pg, label):
    """At scrollLeft 0, every checkbox's left edge must sit on or to the
    right of the tree pane's left edge (none clipped)."""
    info = pg.evaluate("""() => {
      const list = document.querySelector('.note-list');
      list.scrollLeft = 0;
      const lr = list.getBoundingClientRect();
      const boxes = [...list.querySelectorAll('input.note-check')].map((c) => {
        const r = c.getBoundingClientRect();
        return { path: c.dataset.path, left: r.left, right: r.right, width: r.width };
      });
      return {
        scrollLeft: list.scrollLeft,
        treeLeft: lr.left,
        boxes,
        clipped: boxes.filter((b) => b.left < lr.left - 0.5),
      };
    }""")
    check(f"notes layout: every checkbox's left edge is at or past the tree's left edge {label}",
          info["boxes"] and not info["clipped"] and info["scrollLeft"] == 0,
          str(info))
    return info



def start_server():
    tmp = tempfile.mkdtemp(prefix="ffxisite-notes-tree-")
    root = os.path.join(tmp, "FFXI-Character")
    os.makedirs(os.path.join(root, "site"))
    shutil.copytree(os.path.join(SITE, "web"), os.path.join(root, "site", "web"))
    src_root = os.path.join(HERE, "fixtures", "data")   # fictional Testchar (the release examples/ data)
    shutil.copy(os.path.join(src_root, "characters.json"), root)
    shutil.copytree(os.path.join(src_root, "Testchar-data"), os.path.join(root, "Testchar-data"),
                    ignore=shutil.ignore_patterns("notes"))
    cfg_path = os.path.join(root, "site", "server-config.json")
    with open(cfg_path, "w") as f:
        json.dump({"host": "127.0.0.1", "port": 0, "dataRoot": "..", "webRoot": "web",
                   "maxUploadBytes": 1024 * 64}, f)
    cfg = server.load_config(cfg_path)
    srv = server.make_server(cfg)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    if not srv.wait_ready(timeout=8):
        raise RuntimeError("notes tree e2e server did not start")
    return srv, tmp, os.path.join(root, "Testchar-data", "notes")


def main():
    srv, tmp, notes_dir = start_server()
    base = f"http://127.0.0.1:{srv.port}"
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
            ctx = b.new_context(viewport={"width": 1024, "height": 800})
            pg = ctx.new_page()
            pg.goto(base + "/notes.html?c=testchar", wait_until="networkidle")
            check("notes tree: page loads", pg.locator("#note-new-folder").count() == 1)
            check("notes tree: no All tab", pg.locator("[role=tab]", has_text="All").count() == 0)
            check("notes tree: about one screen at 1024x800",
                  pg.evaluate("document.documentElement.scrollHeight") <= 1040,
                  str(pg.evaluate("document.documentElement.scrollHeight")))

            # New folder
            pg.click("#note-new-folder")
            pg.fill("#note-new-folder-name", "Maps")
            pg.click("#note-new-folder-create")
            pg.wait_for_selector(".msg.ok", timeout=8000)
            pg.wait_for_selector("button.folder-name[data-path='Maps']", timeout=8000)
            check("notes tree: new folder created", "Created folder Maps" in pg.inner_text("[role=status]"),
                  pg.inner_text("[role=status]"))
            check("notes tree: folder appears in the tree", pg.locator("button.folder-name[data-path='Maps']").count() == 1)
            check("notes tree: new folder is selected for uploads",
                  "Uploading into Maps" in pg.inner_text("#note-into"), pg.inner_text("#note-into"))

            # Upload an image into the selected folder
            img = os.path.join(tmp, "east.png")
            with open(img, "wb") as f:
                f.write(PNG)
            pg.set_input_files("#note-file", [img])
            pg.wait_for_selector("button[data-name='east.png']", timeout=8000)
            # A second file keeps Maps non-empty, so checking only east.png later deletes just that file
            # (checking every file of a folder selects the folder itself).
            west = os.path.join(tmp, "west.png")
            with open(west, "wb") as f:
                f.write(PNG)
            pg.set_input_files("#note-file", [west])
            pg.wait_for_selector("button[data-name='west.png']", timeout=8000)
            check("notes tree: image uploaded into the selected folder",
                  "Added Maps/east.png" in pg.inner_text("[role=status]") or pg.locator("button.name[data-path='Maps/east.png']").count() == 1,
                  pg.inner_text("[role=status]"))
            pg.click("button.name[data-path='Maps/east.png']")
            pg.wait_for_selector(".viewer img.view-img", timeout=5000)
            pg.wait_for_function("() => { const i = document.querySelector('.viewer img.view-img'); return i && i.complete && i.naturalWidth > 0; }", timeout=5000)
            check("notes tree: image is shown and scaled to fit",
                  pg.evaluate("""() => {
                    const i = document.querySelector('.viewer img.view-img');
                    if (!i) return 'missing';
                    const r = i.getBoundingClientRect();
                    const box = i.parentElement.getBoundingClientRect();
                    if (i.naturalWidth <= 0) return 'nat=' + i.naturalWidth;
                    if (r.width > box.width + 1) return 'wider-than-box ' + r.width + '>' + box.width;
                    if (r.height > 421) return 'taller-than-limit ' + r.height;
                    return 'ok';
                  }""") == "ok",
                  str(pg.evaluate("""() => { const i = document.querySelector('.viewer img.view-img'); if (!i) return 'missing'; return JSON.stringify({nat:i.naturalWidth, r:i.getBoundingClientRect(), maxH:getComputedStyle(i).maxHeight}); }""")))
            pg.click(".viewer img.view-img")
            check("notes tree: click zooms the image", "zoomed" in (pg.get_attribute(".viewer img.view-img", "class") or ""))
            check("notes tree: open in new tab is present", pg.locator(".viewer a[target='_blank'][rel='noopener noreferrer']").count() == 1)

            # Nested folder upload via the folder picker
            nest = os.path.join(tmp, "E2E nest")
            inner = os.path.join(nest, "inner")
            os.makedirs(inner)
            with open(os.path.join(nest, "outer.md"), "w") as f:
                f.write("# outer\n")
            with open(os.path.join(inner, "shot.png"), "wb") as f:
                f.write(PNG)
            # upload into root so the tree shows E2E nest / inner
            pg.click("#note-root")
            pg.wait_for_timeout(100)
            try:
                pg.set_input_files("#note-folder", nest)
                pg.wait_for_selector("button.folder-name[data-path='E2E nest']", timeout=8000)
                folder_ok = True
                detail = pg.inner_text("[role=status]")
            except Exception as e:
                folder_ok = False
                detail = str(e)
            if folder_ok:
                def expand(path):
                    twist = pg.locator(f"li.folder[data-path='{path}'] > .row button.twist")
                    if twist.count() and twist.get_attribute("aria-expanded") != "true":
                        twist.click()
                expand("E2E nest")
            check("notes tree: nested folder upload keeps the structure",
                  folder_ok and pg.locator("button.folder-name[data-path='E2E nest']").count() == 1
                  and pg.locator("button.name[data-path='E2E nest/outer.md']").count() == 1,
                  detail)
            if folder_ok:
                # expand inner if needed (uploadEntries may already have done so)
                def expand(path):
                    twist = pg.locator(f"li.folder[data-path='{path}'] > .row button.twist")
                    if twist.count() and twist.get_attribute("aria-expanded") != "true":
                        twist.click()
                expand("E2E nest")
                if pg.locator("button.folder-name[data-path='E2E nest/inner']").count() == 0:
                    expand("E2E nest")
                expand("E2E nest/inner")
                check("notes tree: subdirectory is a branch with its file inside",
                      pg.locator("button.folder-name[data-path='E2E nest/inner']").count() == 1
                      and pg.locator("button.name[data-path='E2E nest/inner/shot.png']").count() == 1)
                if pg.locator("button.name[data-path='E2E nest/inner/shot.png']").count():
                    pg.click("button.name[data-path='E2E nest/inner/shot.png']")
                    pg.wait_for_selector(".viewer img.view-img", timeout=5000)
                    check("notes tree: nested image opens in the viewer",
                          pg.locator(".viewer img.view-img").count() == 1)

            check("notes tree: files landed on disk under real subfolders",
                  os.path.isfile(os.path.join(notes_dir, "Maps", "east.png"))
                  and (not folder_ok or os.path.isfile(os.path.join(notes_dir, "E2E nest", "inner", "shot.png"))))


            # Layout at 1024x800 after the tree is populated
            check_layout(pg, "at 1024x800")

            # Delete via checkboxes + Delete selected (no per-row Delete, no Delete key)
            pg.locator("li.file[data-path='Maps/east.png'] input.note-check").check()
            # Pressing Delete / Backspace on a focused, checked row must do nothing
            deletes = []
            def on_req(req):
                if req.method == "DELETE":
                    deletes.append(req.url)
            pg.on("request", on_req)
            pg.locator("button.name[data-path='Maps/east.png']").focus()
            pg.keyboard.press("Delete")
            pg.keyboard.press("Backspace")
            pg.wait_for_timeout(300)
            check("notes delete: the Delete key does not open a confirm",
                  pg.locator(".note-dialog").count() == 0)
            check("notes delete: the Delete key sends no DELETE request",
                  deletes == [], str(deletes))
            pg.remove_listener("request", on_req)

            check("notes delete: Delete selected is enabled when a row is checked",
                  pg.locator("#note-delete-selected").is_enabled())
            pg.click("#note-delete-selected")
            pg.wait_for_selector(".note-dialog", timeout=5000)
            check("notes delete: confirm names the file path",
                  "Delete the file Maps/east.png?" in pg.inner_text(".note-dialog"),
                  pg.inner_text(".note-dialog"))
            check("notes delete: Cancel is the default focus",
                  pg.evaluate("document.activeElement && document.activeElement.id") == "note-del-cancel")
            check("notes delete: the danger button names the item",
                  pg.inner_text("#note-del-confirm") == "Delete Maps/east.png")
            pg.click("#note-del-cancel")
            pg.wait_for_timeout(200)
            check("notes delete: Cancel leaves the file in place",
                  pg.locator("button.name[data-path='Maps/east.png']").count() == 1)
            # re-check if the cancel path cleared anything unexpected; box should still be checked
            if not pg.locator("li.file[data-path='Maps/east.png'] input.note-check").is_checked():
                pg.locator("li.file[data-path='Maps/east.png'] input.note-check").check()
            pg.click("#note-delete-selected")
            pg.wait_for_selector("#note-del-confirm", timeout=5000)
            pg.click("#note-del-confirm")
            pg.wait_for_function("""() => (document.querySelector("[role=status]")?.innerText || "").includes("Deleted Maps/east.png") && !document.querySelector("button.name[data-path='Maps/east.png']")""", timeout=8000)
            check("notes delete: the file is removed after confirm",
                  "Deleted Maps/east.png" in pg.inner_text("[role=status]")
                  and pg.locator("button.name[data-path='Maps/east.png']").count() == 0,
                  pg.inner_text("[role=status]"))
            check("notes delete: the success message is on screen",
                  pg.evaluate("""() => {
                    const m = document.querySelector("[role=status]");
                    if (!m) return "missing";
                    const r = m.getBoundingClientRect();
                    return (r.top >= 0 && r.bottom <= innerHeight + 1) ? "ok" : JSON.stringify(r);
                  }""") == "ok")
            self_gone = not os.path.exists(os.path.join(notes_dir, "Maps", "east.png"))
            check("notes delete: the file is gone from disk", self_gone)

            if folder_ok:
                pg.locator("li.folder[data-path='E2E nest'] > .row input.note-check").check()
                pg.click("#note-delete-selected")
                pg.wait_for_selector(".note-dialog", timeout=5000)
                body = pg.inner_text(".note-dialog")
                check("notes delete: folder confirm names the path and counts",
                      "Delete the folder E2E nest?" in body and "2 files" in body and "1 subfolder" in body,
                      body)
                pg.click("#note-del-confirm")
                pg.wait_for_function("""() => !document.querySelector("button.folder-name[data-path='E2E nest']")""", timeout=8000)
                check("notes delete: the folder and its contents are gone",
                      pg.locator("button.folder-name[data-path='E2E nest']").count() == 0
                      and "Deleted E2E nest" in pg.inner_text("[role=status]"),
                      pg.inner_text("[role=status]"))
                check("notes delete: viewer clears if the open file was inside the folder",
                      "Pick a note to view it." in pg.inner_text(".viewer")
                      or pg.locator(".viewer img.view-img").count() == 0)
                check("notes delete: nested folder is gone from disk",
                      not os.path.exists(os.path.join(notes_dir, "E2E nest")))

            # Long note stays inside the viewer; the page does not scroll
            long_md = os.path.join(tmp, "long-note.md")
            with open(long_md, "w") as f:
                f.write("# Long note\n\n" + "\n\n".join(f"Paragraph {i} " + ("word " * 40) for i in range(1, 80)))
            pg.click("#note-root")
            pg.set_input_files("#note-file", [long_md])
            pg.wait_for_selector("button[data-name='long-note.md']", timeout=8000)
            pg.click("button.name[data-path='long-note.md']")
            pg.wait_for_selector(".viewer .md-body", timeout=5000)

            long_name = ("N" * 56) + ".md"
            long_name_path = os.path.join(tmp, long_name)
            with open(long_name_path, "w") as f:
                f.write("# sixty character name\n")
            pg.set_input_files("#note-file", [long_name_path])
            pg.wait_for_selector(f"button[data-name='{long_name}']", timeout=8000)

            # Opening a wide name must not shift the tree sideways or clip checkboxes.
            # force=True skips Playwright's own scroll-into-view so we test the page.
            pg.evaluate("document.querySelector('.note-list').scrollLeft = 0")
            before = pg.evaluate("document.querySelector('.note-list').scrollLeft")
            pg.locator(f"button.name[data-path='{long_name}']").click(force=True)
            pg.wait_for_timeout(150)
            after = pg.evaluate("document.querySelector('.note-list').scrollLeft")
            check("notes layout: opening a long name does not change horizontal scroll",
                  after == before, f"before={before} after={after}")
            check_tree_checkboxes(pg, "at scrollLeft 0 after opening a long name")

            pg.evaluate("document.querySelector('.note-list').scrollLeft = 40")
            mid = pg.evaluate("document.querySelector('.note-list').scrollLeft")
            pg.locator("button.name[data-path='long-note.md']").click(force=True)
            pg.wait_for_timeout(150)
            mid_after = pg.evaluate("document.querySelector('.note-list').scrollLeft")
            check("notes layout: selecting another item keeps the current horizontal scroll",
                  abs(mid_after - mid) <= 1, f"before={mid} after={mid_after}")
            pg.evaluate("document.querySelector('.note-list').scrollLeft = 0")

            # Re-open the long note so the viewer still has overflow to assert against.
            pg.click("button.name[data-path='long-note.md']")
            pg.wait_for_selector(".viewer .md-body", timeout=5000)
            pg.evaluate("document.querySelector('.note-list').scrollLeft = 0")

            def compact_rows(label):
                info = pg.evaluate("""() => {
                  const list = document.querySelector('.note-list');
                  const rows = [...list.querySelectorAll('.row')];
                  const hs = rows.map((r) => r.getBoundingClientRect().height);
                  const first = rows[0];
                  const cs = first ? getComputedStyle(first) : null;
                  let lh = cs ? parseFloat(cs.lineHeight) : 0;
                  if (!lh) lh = cs ? parseFloat(cs.fontSize) * 1.2 : 16;
                  const pad = cs ? (parseFloat(cs.paddingTop) + parseFloat(cs.paddingBottom)) : 0;
                  const border = cs ? parseFloat(cs.borderBottomWidth) || 0 : 0;
                  const expected = lh + pad + border;
                  const bad = rows.map((r, i) => ({
                    path: r.closest('[data-path]') ? r.closest('[data-path]').dataset.path : '?',
                    h: Math.round(hs[i] * 10) / 10,
                  })).filter((x) => Math.abs(x.h - expected) > 2.5);
                  return {
                    n: rows.length, hs, expected, lh, pad, border,
                    scrollW: list.scrollWidth, clientW: list.clientWidth,
                    overflowX: getComputedStyle(list).overflowX,
                    bad,
                    longRow: (() => {
                      const el = document.querySelector("li.file[data-path='NNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNNN.md'] > .row");
                      return el ? el.getBoundingClientRect().height : null;
                    })(),
                  };
                }""")
                check(f"notes layout: every tree row is a single line {label}",
                      info["n"] > 0 and not info["bad"] and (info["longRow"] is None or abs(info["longRow"] - info["expected"]) <= 2.5),
                      str(info))
                check(f"notes layout: a 60-character name makes the tree scroll sideways {label}",
                      info["scrollW"] > info["clientW"] and info["overflowX"] in ("auto", "scroll"),
                      str(info))

            compact_rows("after long name upload")
            shots = os.path.join(os.path.dirname(os.path.abspath(__file__)), "shots")
            os.makedirs(shots, exist_ok=True)
            for width, height in ((1280, 800), (1920, 1080)):
                pg.set_viewport_size({"width": width, "height": height})
                pg.wait_for_timeout(200)
                m = check_layout(pg, f"at {width}x{height}")
                check(f"notes layout: the long note scrolls inside the viewer at {width}x{height}",
                      m["viewer"] and m["viewer"]["scrollH"] > m["viewer"]["clientH"] + 20
                      and m["viewer"]["overflowY"] in ("auto", "scroll"),
                      str(m["viewer"]))
                # tree list should also be able to scroll (dropzone is visible, list is a pane)
                if m.get("tree"):
                    check(f"notes layout: the tree pane is a scroll box at {width}x{height}",
                          m["tree"]["overflowY"] in ("auto", "scroll"),
                          str(m["tree"]))
                compact_rows(f"at {width}x{height}")
                check_tree_checkboxes(pg, f"at {width}x{height}")
                pg.screenshot(path=os.path.join(shots, f"notes-long-note-{width}x{height}.png"), full_page=False)

            # Forced error: a reserved folder name must show a visible message
            pg.click("#note-new-folder")
            pg.fill("#note-new-folder-name", "CON")
            pg.click("#note-new-folder-create")
            pg.wait_for_timeout(200)
            check("notes errors: a refused folder name shows a message on the page",
                  "reserved" in pg.inner_text("[role=status]").lower(),
                  pg.inner_text("[role=status]"))
            check("notes errors: the error message is on screen",
                  pg.evaluate("""() => {
                    const m = document.querySelector("[role=status]");
                    if (!m) return "missing";
                    const r = m.getBoundingClientRect();
                    return (r.top >= 0 && r.bottom <= innerHeight + 1 && (m.innerText||"").trim()) ? "ok" : JSON.stringify({t:m.innerText,r});
                  }""") == "ok")

            pg.close()
            b.close()
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(tmp, ignore_errors=True)

    failed = [n for n, ok, d in results if not ok]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + (f" — {d}" if (d and not ok) else ""))
    print(f"notes tree e2e: {len(results) - len(failed)}/{len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
