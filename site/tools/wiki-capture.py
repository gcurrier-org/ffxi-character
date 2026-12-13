#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Capture screenshots of the FFXI Character Info site for the GitHub wiki.

Starts the site from source, opens each page (and its key tabs) in headless
Chromium, writes PNGs, then stops the server. Already-captured PNGs are
skipped, so rerunning only fills the gaps.

    python site/tools/wiki-capture.py --data-root DIR [--out DIR] [--port N]

--data-root is required. It is the folder that holds characters.json (the
addon's output folder, or a copy of it). There is no default.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
SITE = HERE.parent
REPO = SITE.parent
SERVER = SITE / "server" / "server.py"

VERSION = "2026-11-29 v1 (Chromium headless, exact sizes)"
SIZES = {1280: 800, 1440: 900, 1920: 1080}
MAX_H = 12000
DEFAULT_WIDTHS = "1440"

LAUNCH_ARGS = []
OUT = None
BASE = None
CHAR = None


def slug(name: str) -> str:
    return re.sub("[^a-zA-Z0-9]+", "-", name).strip("-") or "page"


def short(exc: BaseException) -> str:
    return type(exc).__name__ + ": " + (str(exc).splitlines() or [""])[0][:200]


def char_path(page: str, hash_key: str = "") -> str:
    q = f"?c={CHAR}" if CHAR else ""
    h = f"#{hash_key}" if hash_key else ""
    return f"/{page}{q}{h}"


def first_character_key(data_root: Path) -> str | None:
    p = data_root / "characters.json"
    if not p.is_file():
        return None
    doc = json.loads(p.read_text(encoding="utf-8"))
    chars = doc.get("characters") or []
    if not chars:
        return None
    return chars[0].get("key") or chars[0].get("name")


def port_open(host: str, port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.3)
        return s.connect_ex((host, port)) == 0


def start_server(data_root: Path, port: int) -> subprocess.Popen:
    if not SERVER.is_file():
        raise SystemExit(f"server not found: {SERVER}")
    if not (data_root / "characters.json").is_file():
        raise SystemExit(f"no characters.json in {data_root}")
    env = os.environ.copy()
    proc = subprocess.Popen(
        [sys.executable, str(SERVER), "--data-root", str(data_root),
         "--port", str(port), "--host", "127.0.0.1", "--no-browser"],
        cwd=str(SITE),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            out = proc.stdout.read().decode("utf-8", "replace") if proc.stdout else ""
            raise SystemExit(f"server exited {proc.returncode}: {out[-1000:]}")
        if port_open("127.0.0.1", port):
            return proc
        time.sleep(0.15)
    proc.terminate()
    raise SystemExit(f"server did not listen on 127.0.0.1:{port} within 30s")


def stop_server(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=4)


async def select_tab(page, key: str, timeout: int = 10000):
    btn = page.locator(f'[role="tab"][data-tab="{key}"]')
    await btn.first.wait_for(state="visible", timeout=timeout)
    await btn.first.click()
    await page.wait_for_timeout(400)


async def wait_ready(page, ready: str | None):
    await page.locator("footer.foot").wait_for(state="visible", timeout=20000)
    banner = page.locator("#site-error-banner:not([hidden])")
    if await banner.count():
        text = (await banner.inner_text()).strip()
        if text:
            raise RuntimeError(f"site error banner: {text[:200]}")
    if ready:
        await page.locator(ready).first.wait_for(state="visible", timeout=20000)


async def after_lineups(page):
    await select_tab(page, "lineups")
    # Scoring is a synchronous search on the page; it can take a minute.
    # Results are .lineup-card (not .lineup / .card).
    await page.wait_for_function(
        """() => {
            const grid = document.querySelector('.lineup-grid');
            if (!grid) return false;
            if (grid.querySelector('.lineup-card')) return true;
            const empty = grid.querySelector('.empty');
            const text = (empty && empty.textContent) || '';
            return !!(empty && !/Building|Loading/.test(text));
        }""",
        timeout=120000,
    )
    await page.wait_for_timeout(600)


async def after_route(page):
    await select_tab(page, "route")
    await page.locator("#route-go").wait_for(state="visible", timeout=15000)
    # Prefer a nearby, well-connected destination so the shot shows a real route.
    # (A substring like "Jeuno" can match "Bastok-Jeuno Airship" and find no path.)
    preferred = [
        "Eastern Adoulin", "Lower Jeuno", "Southern San d'Oria",
        "Upper Jeuno", "Port Jeuno", "Windurst Woods", "Northern San d'Oria",
    ]
    for dest in preferred:
        ok = await page.evaluate(
            """(dest) => {
                const from = document.querySelector('#route-from');
                const to = document.querySelector('#route-to');
                if (!from || !to) return false;
                const opts = [...to.options].filter(o => o.value);
                const hit = opts.find(o => o.text === dest) || opts.find(o => o.text.includes(dest));
                if (!hit) return false;
                if (from.value && hit.value === from.value) return false;
                to.value = hit.value;
                to.dispatchEvent(new Event('change', { bubbles: true }));
                return true;
            }""",
            dest,
        )
        if not ok:
            continue
        await page.locator("#route-go").click()
        await page.locator("#route-out").wait_for(state="visible", timeout=20000)
        await page.wait_for_timeout(400)
        if await page.locator("#route-out ol.traits").count():
            await page.wait_for_timeout(300)
            return
    await page.wait_for_timeout(300)


async def after_nested(page, outer: str):
    await select_tab(page, outer)
    sub = page.locator(".tablist.sub [role='tab']")
    if await sub.count():
        await sub.first.click()
        await page.wait_for_timeout(400)


async def after_notes(page):
    await page.locator(".note-tree, .notes-tree-card").first.wait_for(state="visible", timeout=15000)
    # Open a markdown note if one is listed, so the viewer is not empty.
    md = page.locator(".note-tree button.name, .note-tree .name").filter(has_text=re.compile(r"\.md$", re.I))
    if await md.count():
        await md.first.click()
        await page.wait_for_timeout(600)


async def pick_recipe(page, tab, key):
    """Pick a recipe and wait until its details (sources, notes, equipment stats) have come back from /api/recipes/detail."""
    await select_tab(page, tab)
    item = page.locator(f"#recipe-list-{tab} .recipe-item[data-key='{key}']")
    if await item.count():
        await item.click()
        await page.locator(f"#recipe-detail-{tab} .recipe-card[data-loaded='1']").wait_for(timeout=15000)
        await page.wait_for_timeout(300)


async def head_to_top(page, tab, key):
    """Scroll the list so the picked recipe's level header is at its top (the grouped view)."""
    await page.evaluate("""([tab, key]) => {
        const l = document.getElementById('recipe-list-' + tab), it = l.querySelector(`.recipe-item[data-key="${key}"]`);
        let h = it && it.previousElementSibling;
        while (h && !h.classList.contains('recipe-group-head')) h = h.previousElementSibling;
        if (h) { const m = h.nextElementSibling; l.scrollTop += m.getBoundingClientRect().top - l.getBoundingClientRect().top - h.offsetHeight; } }""", [tab, key])
    await page.wait_for_timeout(200)


async def after_recipe(page):
    await pick_recipe(page, "alchemy", "Black Ink")
    await head_to_top(page, "alchemy", "Black Ink")


async def after_recipe_equipment(page):
    await pick_recipe(page, "smithing", "Bronze Sword")
    await head_to_top(page, "smithing", "Bronze Sword")
    # the equipment stats are at the bottom of the details panel, which scrolls on its own
    await page.evaluate("() => { const d = document.querySelector('#recipe-detail-smithing'); d.scrollTop = d.scrollHeight; }")
    await page.wait_for_timeout(200)


async def detail_to(page, tab, sel):
    """Scroll the recipe details panel so sel is at its top."""
    await page.evaluate("""([tab, sel]) => { const d = document.getElementById('recipe-detail-' + tab), e = d && d.querySelector(sel);
        if (e) d.scrollTop += e.getBoundingClientRect().top - d.getBoundingClientRect().top - 8; }""", [tab, sel])
    await page.wait_for_timeout(200)


async def after_recipe_tree(page):
    # site 0.8.3: Enchanted Ink's tree: Black Ink has ten recipes (menu), Distilled Water nests a level down
    await pick_recipe(page, "alchemy", "Enchanted Ink")
    await head_to_top(page, "alchemy", "Enchanted Ink")
    await detail_to(page, "alchemy", ".recipe-tree")


async def after_recipe_shopping(page):
    await pick_recipe(page, "alchemy", "Black Ink")
    await head_to_top(page, "alchemy", "Black Ink")
    await page.click("#recipe-detail-alchemy .recipe-shopping > summary")
    await page.fill("#recipe-detail-alchemy .recipe-qty", "12")
    await page.check("#recipe-detail-alchemy .recipe-whole")
    await page.wait_for_timeout(300)
    await detail_to(page, "alchemy", ".recipe-shopping")


async def after_recipe_sources(page):
    await pick_recipe(page, "alchemy", "Black Ink")
    await head_to_top(page, "alchemy", "Black Ink")
    await page.click("#recipe-detail-alchemy .recipe-shopping > summary")   # the sources sit inside the shopping list
    await page.click("#recipe-detail-alchemy .recipe-sources > summary")
    await page.locator("#recipe-detail-alchemy .item-sources").first.wait_for(timeout=15000)
    await page.wait_for_timeout(300)
    await detail_to(page, "alchemy", ".recipe-sources")


async def after_recipe_hq_desynth(page):
    await pick_recipe(page, "smithing", "Aspis")
    await head_to_top(page, "smithing", "Aspis")
    await detail_to(page, "smithing", ".recipe-hq")


async def pick_by_tier(page, tab, label):
    """Pick the first recipe of a tab whose first craft badge has the given tier (site 0.8.2)."""
    await select_tab(page, tab)
    key = await page.evaluate("""([tab, label]) => { const b = [...document.querySelectorAll('#recipe-list-' + tab + ' .recipe-item')]
        .find((x) => x.querySelector('.recipe-meta .badge')?.title === label); return b ? b.dataset.key : null; }""", [tab, label])
    if key:
        await pick_recipe(page, tab, key)
        await head_to_top(page, tab, key)


async def after_recipe_tiers(page):
    await pick_by_tier(page, "alchemy", "Skill-up range")


async def after_recipe_skillup(page):
    await select_tab(page, "alchemy")
    await page.check("#recipe-skillup")
    await page.wait_for_timeout(400)
    first = page.locator("#recipe-list-alchemy .recipe-item").first
    if await first.count():
        await first.click()
        await page.locator("#recipe-detail-alchemy .recipe-card[data-loaded='1']").wait_for(timeout=15000)
        await page.wait_for_timeout(300)


async def after_recipe_rankcap(page):
    await pick_by_tier(page, "cooking", "Rank cap")


async def after_recipe_search(page):
    await page.fill("#recipe-search", "distilled water")
    await page.wait_for_timeout(600)


async def shot(ctx, name, route, width, height, results, ready=None, after=None):
    f = OUT / f"{slug(name)}-{width}.png"
    item = dict(name=name, route=route, width=width, file=f.name)
    if f.exists():
        item["status"] = "skipped (exists)"
    else:
        page = await ctx.new_page()
        try:
            await page.set_viewport_size(dict(width=width, height=height))
            r = await page.goto(BASE + route, wait_until="load", timeout=90000)
            if not r or r.status != 200:
                raise RuntimeError(f"HTTP {r.status if r else 'none'}")
            await wait_ready(page, ready)
            await page.wait_for_timeout(800)
            if after:
                await after(page)
            h = await page.evaluate("document.documentElement.scrollHeight")
            if h > MAX_H:
                await page.screenshot(
                    path=str(f),
                    clip=dict(x=0, y=0, width=width, height=MAX_H),
                    full_page=True,
                    animations="disabled",
                )
                item["note"] = f"cropped at {MAX_H}px of {h}px"
            else:
                await page.screenshot(path=str(f), full_page=True, animations="disabled")
            item["status"] = "captured"
        except Exception as exc:
            item.update(status="failed", error=short(exc))
        finally:
            try:
                await page.close()
            except Exception:
                pass
    results.append(item)
    print(f"{item['status']:17} {width:5} {name:22} {route}  {item.get('error', item.get('note', ''))}")


def shots():
    return [
        ("characters", "/index.html", "a.char-card, .empty", None),
        ("stats-overview", char_path("stats.html", "overview"), ".tablist", None),
        ("stats-skills", char_path("stats.html", "skills"), ".tablist",
         lambda p: select_tab(p, "skills")),
        ("stats-equipment", char_path("stats.html", "equipment"), ".tablist",
         lambda p: select_tab(p, "equipment")),
        ("stats-merits", char_path("stats.html", "merits"), ".tablist",
         lambda p: select_tab(p, "merits")),
        ("stats-currencies", char_path("stats.html", "currencies"), ".tablist",
         lambda p: select_tab(p, "currencies")),
        ("inventories-inventory", char_path("inventories.html", "inventory"), ".tablist",
         lambda p: select_tab(p, "inventory")),
        ("inventories-wardrobe", char_path("inventories.html", "wardrobe"), ".tablist",
         lambda p: select_tab(p, "wardrobe")),
        ("inventories-safe", char_path("inventories.html", "safe"), ".tablist",
         lambda p: select_tab(p, "safe")),
        ("recipes-alchemy", char_path("recipes.html", "alchemy"), ".tablist", after_recipe),
        ("recipes-search", char_path("recipes.html", "alchemy"), ".tablist", after_recipe_search),
        ("recipes-equipment", char_path("recipes.html", "smithing"), ".tablist", after_recipe_equipment),
        ("recipes-tiers", char_path("recipes.html", "alchemy"), ".tablist", after_recipe_tiers),
        ("recipes-skillup", char_path("recipes.html", "alchemy"), ".tablist", after_recipe_skillup),
        ("recipes-rankcap", char_path("recipes.html", "cooking"), ".tablist", after_recipe_rankcap),
        ("recipes-tree", char_path("recipes.html", "alchemy"), ".tablist", after_recipe_tree),
        ("recipes-shopping", char_path("recipes.html", "alchemy"), ".tablist", after_recipe_shopping),
        ("recipes-sources", char_path("recipes.html", "alchemy"), ".tablist", after_recipe_sources),
        ("recipes-hq-desynth", char_path("recipes.html", "smithing"), ".tablist", after_recipe_hq_desynth),
        ("trusts-roles", char_path("trusts.html"), ".tablist", None),
        ("trusts-not-learned", char_path("trusts.html", "not-learned"), ".tablist",
         lambda p: select_tab(p, "not-learned")),
        ("trusts-lineups", char_path("trusts.html", "lineups"), ".tablist", after_lineups),
        ("scoring-weights", char_path("scoring.html", "weights"), ".tablist",
         lambda p: select_tab(p, "weights")),
        ("scoring-situations", char_path("scoring.html", "situations"), ".tablist",
         lambda p: select_tab(p, "situations")),
        ("missions-missions", char_path("missions.html", "missions"), ".tablist",
         lambda p: after_nested(p, "missions")),
        ("missions-quests", char_path("missions.html", "quests"), ".tablist",
         lambda p: after_nested(p, "quests")),
        ("travel-route", char_path("travel.html", "route"), ".tablist", after_route),
        ("travel-home-points", char_path("travel.html", "home-points"), ".tablist",
         lambda p: select_tab(p, "home-points")),
        ("travel-survival-guides", char_path("travel.html", "survival-guides"), ".tablist",
         lambda p: select_tab(p, "survival-guides")),
        ("travel-waypoints", char_path("travel.html", "waypoints"), ".tablist",
         lambda p: select_tab(p, "waypoints")),
        ("travel-maws", char_path("travel.html", "maws"), ".tablist",
         lambda p: select_tab(p, "maws")),
        ("travel-other", char_path("travel.html", "other"), ".tablist",
         lambda p: select_tab(p, "other")),
        ("notes", char_path("notes.html"), ".note-tree, .notes-tree-card", after_notes),
    ]


async def capture(widths):
    global LAUNCH_ARGS
    sizes = [(w, SIZES[w]) for w in widths]
    bw, bh = max(sizes)
    LAUNCH_ARGS = [
        "--force-device-scale-factor=1",
        "--window-position=0,0",
        f"--window-size={bw},{bh}",
    ]
    print(f"wiki-capture {VERSION}\n  browser: Chromium headless  sizes: "
          + ", ".join(f"{w}x{h}" for w, h in sizes)
          + f"\n  output: {OUT}\n  site: {BASE}\n  character: {CHAR or '(none)'}\n")
    results = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, args=LAUNCH_ARGS)
        ctx = await browser.new_context(no_viewport=True)
        for w, h in sizes:
            for name, route, ready, after in shots():
                await shot(ctx, name, route, w, h, results, ready=ready, after=after)
        await browser.close()
    (OUT / "capture-results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    failed = [r for r in results if r["status"] == "failed"]
    print(f"\nDone: {len(results) - len(failed)} ok, {len(failed)} failed. Files in {OUT}")
    return results


def main():
    global OUT, BASE, CHAR
    ap = argparse.ArgumentParser(description="Capture wiki screenshots of the FFXI Character Info site.")
    ap.add_argument("--data-root", required=True,
                    help="Folder that holds characters.json (the addon's output folder). Required; no default.")
    ap.add_argument("--out", default="",
                    help="Output folder (default: ./images).")
    ap.add_argument("--widths", default=DEFAULT_WIDTHS,
                    help="Comma list from 1280,1440,1920 (default 1440).")
    ap.add_argument("--port", type=int, default=8767,
                    help="Local port for the temporary server (default 8767).")
    ap.add_argument("--character", default="",
                    help="Character key to open (default: the first entry in characters.json).")
    a = ap.parse_args()
    data_root = Path(a.data_root).expanduser().resolve()
    widths = [int(x) for x in a.widths.split(",") if x.strip()]
    for w in widths:
        if w not in SIZES:
            raise SystemExit(f"unsupported width {w}; choose from {', '.join(map(str, SIZES))}")
    OUT = Path(a.out).expanduser().resolve() if a.out else (Path.cwd() / "images")
    OUT.mkdir(parents=True, exist_ok=True)
    CHAR = a.character or first_character_key(data_root)
    BASE = f"http://127.0.0.1:{a.port}"
    if port_open("127.0.0.1", a.port):
        raise SystemExit(f"port {a.port} is already in use")
    proc = start_server(data_root, a.port)
    try:
        results = asyncio.run(capture(widths))
    finally:
        stop_server(proc)
    if any(r["status"] == "failed" for r in results):
        sys.exit(1)


if __name__ == "__main__":
    main()
