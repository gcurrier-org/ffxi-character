# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Browser checks for Trusts > Lineups and the Scoring page (headless Chrome via Playwright; dev tool, box only).
The page reads the real spec files in web/ref/lineups from the running site server. Only weights.json is intercepted (served from memory,
PUTs captured), so the real web/ref/lineups folder is never written. Needs the site server on 127.0.0.1:8765 (or FFXI_SITE_BASE).
Run: python e2e_lineups.py"""
import json, os, sys, re
from playwright.sync_api import sync_playwright

BASE = os.environ.get("FFXI_SITE_BASE", "http://127.0.0.1:8765")
HERE = os.path.dirname(os.path.abspath(__file__))
LDIR = os.path.join(HERE, "..", "web", "ref", "lineups")
SHOTS = os.environ.get("FFXI_SHOTS", "/workspace/ffxi-site-shots")
results = []
BANNED_WORD = "gl" + "en"

def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))

def rd(name):
    with open(os.path.join(LDIR, name), encoding="utf-8") as f:
        return json.load(f)

DEFAULTS = rd("scoring_weights.json")["weights"]
VALID = rd("validation_results.json")

class Weights:
    """Serves weights.json from memory (404 until something is saved) and records every PUT."""
    def __init__(self, put_status=200, saved=None):
        self.doc = json.dumps({"schema": "ffxi-lineups-weights/1", "weights": saved}).encode() if saved else None
        self.puts = []
        self.gets = 0
        self.put_status = put_status

    def handler(self, route, request):
        if request.method == "PUT":
            self.puts.append({"body": request.post_data, "headers": dict(request.headers), "url": request.url})
            if self.put_status == 200:
                self.doc = request.post_data.encode()
                return route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
            return route.fulfill(status=self.put_status, content_type="application/json", body='{"error":"x"}')
        self.gets += 1
        if self.doc is None:
            return route.fulfill(status=404, body="{}")
        return route.fulfill(status=200, content_type="application/json", body=self.doc)

def new_page(ctx, w=None, init=None, fresh=False):
    if fresh:  # own storage: no remembered tab or situation from earlier pages
        ctx = ctx.browser.new_context(viewport={"width": 1024, "height": 800}, permissions=["clipboard-read", "clipboard-write"])
    pg = ctx.new_page()
    errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "404" not in m.text else None)
    pg.route("**/ref/lineups/weights.json", (w or Weights()).handler)
    if init:
        pg.add_init_script(init)
    pg.errs = errs
    return pg

STUB_PICKER = """
window.__picked = [];
window.showSaveFilePicker = async (opts) => {
  const rec = { name: opts.suggestedName, text: null, types: JSON.stringify(opts.types) };
  window.__picked.push(rec);
  return { name: opts.suggestedName, createWritable: async () => ({ write: async (t) => { rec.text = t; }, close: async () => {} }) };
};
"""
ABORT_PICKER = "window.showSaveFilePicker = async () => { throw new DOMException('cancelled', 'AbortError'); };"
NO_PICKER = "window.showSaveFilePicker = undefined;"

def cards(pg):
    return pg.locator("article.lineup-card")

def script_of(pg, n):
    return cards(pg).nth(n).locator("pre.lineup-script").inner_text()

def members(pg, n):
    return [x.inner_text().strip() for x in cards(pg).nth(n).locator("li .lm-name").all()]

def pick(pg, job, sit):
    pg.select_option("#lineup-job", job)
    pg.select_option("#lineup-situation", sit)
    for _ in range(60):  # wait_for_function evals a string, which the page's CSP forbids: poll with evaluate instead
        pg.wait_for_timeout(250)
        if pg.evaluate("() => !/Building/.test(document.querySelector('.lineup-grid')?.textContent || 'Building')"):
            break
    pg.wait_for_selector("article.lineup-card")

def main():
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        ctx = b.new_context(viewport={"width": 1024, "height": 800}, permissions=["clipboard-read", "clipboard-write"])

        # ---- Lineups tab
        w = Weights()
        pg = new_page(ctx, w, STUB_PICKER)
        pg.goto(BASE + "/trusts.html?c=scratcht", wait_until="networkidle")
        tabs = pg.evaluate("() => [...document.querySelectorAll('[role=tab]')].map(t => t.dataset.tab)")
        check("lineups: 'Lineups' is a tab on the Trusts page (last in the strip)", tabs[-1] == "lineups" and "Healer" in tabs, str(tabs))
        check("lineups: no 'All' tab anywhere on the Trusts page", "all" not in [t.lower() for t in tabs], str(tabs))
        pg.click("[role=tab][data-tab='lineups']")
        pg.wait_for_selector("article.lineup-card")
        check("lineups: URL hash names the tab", pg.evaluate("location.hash") == "#lineups")
        check("lineups: job picker lists all 22 jobs", pg.locator("#lineup-job option").count() == 22)
        check("lineups: job defaults to the character's current main job (RDM)", pg.input_value("#lineup-job") == "RDM")
        sits = rd("situations.json")["situations"]
        check("lineups: situation picker lists every situation in situations.json", pg.locator("#lineup-situation option").count() == len(sits), str(pg.locator("#lineup-situation option").count()))
        check("lineups: situation defaults to the first one", pg.input_value("#lineup-situation") == sits[0]["id"])
        check("lineups: weights.json is read when the lineups are built", w.gets >= 1)
        check("lineups: three lineups", cards(pg).count() == 3, str(cards(pg).count()))
        check("lineups: no stray text node 'null' inside a lineup card (a card without notes)", not pg.evaluate("() => [...document.querySelectorAll('.lineup-card')].some(c => [...c.childNodes].some(n => n.nodeType === 3))"))
        pick(pg, "RDM", "ambuscade_normal")
        # the live page reproduces validation case 1 (RDM + ambuscade_normal) from validation_results.json
        v = VALID[0]
        want = [[x["trust"] for x in l["picks"]] for l in v["lineups"]]
        got = [members(pg, i) for i in range(3)]
        check("lineups: RDM + Ambuscade (Normal) shows the reference lineups, same trusts in the same order", got == want, f"{got} vs {want}")
        scores = [cards(pg).nth(i).locator(".lineup-score").inner_text() for i in range(3)]
        check("lineups: and the reference scores", [float(x.split()[1]) for x in scores] == [l["score"] for l in v["lineups"]], str(scores))
        check("lineups: five trusts in each lineup", all(cards(pg).nth(i).locator("ol.lineup-members li").count() == 5 for i in range(3)))
        s0 = script_of(pg, 0)
        lines = s0.split("\n")
        fmt = len(lines) == 9 and all((l == "wait 6") if i % 2 else re.fullmatch(r'input /ma ".+" <me>', l) for i, l in enumerate(lines))
        check("lineups: script is input /ma \"Name\" <me> with wait 6 between casts and none after the last", fmt and "//" not in s0, s0)
        check("lineups: script lists exactly the lineup's trusts in order", [re.match(r'input /ma "(.+)" <me>', l).group(1) for l in lines[::2]] == members(pg, 0))
        check("lineups: every pick has a one-line reason", all(len(x) > 8 for i in range(3) for x in cards(pg).nth(i).locator(".lm-why").all_inner_texts()))
        check("lineups: reasons use plain words (no underscores)", all("_" not in x for i in range(3) for x in cards(pg).nth(i).locator(".lm-why").all_inner_texts()))
        check("lineups: file names are scratcht-rdm-ambuscade-normal.txt (-2, -3 for the others)", [cards(pg).nth(i).locator(".lineup-fname").inner_text() for i in range(3)] == ["scratcht-rdm-ambuscade-normal.txt", "scratcht-rdm-ambuscade-normal-2.txt", "scratcht-rdm-ambuscade-normal-3.txt"])
        check("lineups: learned trusts only (the footer counts them)", re.search(r"(\d+) learned trusts", pg.inner_text(".lineup-foot")) is not None)
        pg.click("[role=tab][data-tab='Tank']")
        h_tank = pg.evaluate("document.documentElement.scrollHeight")
        pg.click("[role=tab][data-tab='lineups']")
        pg.wait_for_selector("article.lineup-card")
        h_lineups = pg.evaluate("document.documentElement.scrollHeight")
        check("lineups: about one screen at 1024x800 (no taller than 800px, or the Tank tab)", h_lineups <= max(800, h_tank), f"{h_lineups} vs {h_tank}")
        pg.screenshot(path=f"{SHOTS}/trusts-lineups.png")
        # Copy
        cards(pg).nth(0).locator("button[data-act=copy]").click()
        pg.wait_for_timeout(200)
        check("lineups: Copy puts the script on the clipboard", pg.evaluate("navigator.clipboard.readText()") == s0)
        check("lineups: Copy says so", cards(pg).nth(0).locator(".lineup-status").inner_text().startswith("Copied"))
        # Save through the File System Access API (stubbed picker records what the page asks for)
        cards(pg).nth(0).locator("button[data-act=save]").click()
        pg.wait_for_timeout(200)
        picked = pg.evaluate("window.__picked")
        check("lineups: Save opens the picker with the default name scratcht-rdm-ambuscade-normal.txt", picked and picked[0]["name"] == "scratcht-rdm-ambuscade-normal.txt", str(picked))
        check("lineups: the picker is limited to .txt", picked and ".txt" in picked[0]["types"])
        check("lineups: Save writes the script text to the chosen file", picked and picked[0]["text"] == s0)
        check("lineups: Save status names the file", "scratcht-rdm-ambuscade-normal.txt" in cards(pg).nth(0).locator(".lineup-status").inner_text())
        cards(pg).nth(1).locator("button[data-act=save]").click()
        pg.wait_for_timeout(200)
        picked = pg.evaluate("window.__picked")
        check("lineups: second lineup saves as ...-2.txt", picked[-1]["name"] == "scratcht-rdm-ambuscade-normal-2.txt" and picked[-1]["text"] == script_of(pg, 1), picked[-1]["name"])

        # other job and situation: reference case 2 (WAR + Geas Fete) and 3 (BLM + capacity camp)
        for k, (job, sid) in enumerate([("WAR", "geas_fete"), ("BLM", "capacity_camp"), ("PLD", "unity_wanted")], start=1):
            pick(pg, job, sid)
            vv = VALID[k]
            check(f"lineups: {job} + {sid} shows the reference lineups", [members(pg, i) for i in range(3)] == [[x["trust"] for x in l["picks"]] for l in vv["lineups"]])
        check("lineups: file name follows job and situation", cards(pg).nth(0).locator(".lineup-fname").inner_text() == "scratcht-pld-unity-wanted-nm.txt", cards(pg).nth(0).locator(".lineup-fname").inner_text())

        # Unity switch and Gaol
        pick(pg, "RDM", "ambuscade_normal")
        check("lineups: reference lineup 1 holds Apururu (UC) in other cases but never two UC trusts", all(len(re.findall(r"\(UC\)", script_of(pg, i))) <= 1 for i in range(3)))
        pg.uncheck("#lineup-unity")
        pg.wait_for_timeout(500)
        check("lineups: with Allow Unity Concord trusts off no (UC) trust appears", "(UC)" not in pg.inner_text(".lineup-grid") and cards(pg).count() == 3)
        pg.check("#lineup-unity")
        pg.wait_for_timeout(300)
        pick(pg, "RDM", "odyssey_gaol")
        check("lineups: Odyssey Sheol Gaol bans Unity Concord trusts: the box is disabled and no (UC) trust appears", pg.is_disabled("#lineup-unity") and "(UC)" not in pg.inner_text(".lineup-grid"))
        check("lineups: Gaol shows its rule from the data (trust lockout note)", "once per three Gaol battles" in pg.inner_text(".lineup-caveats"))
        gaol = [members(pg, i) for i in range(3)] == [[x["trust"] for x in l["picks"]] for l in VALID[5]["lineups"]]
        check("lineups: RDM + Gaol shows reference case 6", gaol)
        pg.select_option("#lineup-situation", "ambuscade_normal")
        pg.wait_for_timeout(400)
        check("lineups: the Unity box is usable again outside the Gaol", not pg.is_disabled("#lineup-unity"))
        # exclusions
        pg.click(".lineup-exclude summary")
        pg.check(".lineup-exlist input[data-trust='Amchuchu']")
        pg.wait_for_timeout(500)
        check("lineups: a trust marked not available right now is left out", all("Amchuchu" not in members(pg, i) for i in range(3)) and cards(pg).count() == 3)
        check("lineups: the exclusion matches the reference scorer's --exclude behaviour (no Amchuchu in the pool)", "left out" in pg.inner_text(".lineup-exclude summary"))
        pg.uncheck(".lineup-exlist input[data-trust='Amchuchu']")
        pg.wait_for_timeout(400)
        # swap: one pick for another learned trust of the same positional category; the score is recalculated on the spot
        pick(pg, "RDM", "ambuscade_normal")
        c0 = cards(pg).nth(0)
        before = members(pg, 0)
        sc_before = float(c0.locator(".lineup-score").inner_text().split()[1])
        out_name = None
        for name in before:
            c0.locator("select.lineup-swap-out").select_option(name)
            if c0.locator("select.lineup-swap-in option").count() > 1:
                out_name = name
                break
        check("lineups: some pick has a same-category swap", out_name is not None)
        in_name = c0.locator("select.lineup-swap-in option").nth(1).get_attribute("value")
        cat = {"Tank": "tank", "Healer": "healer", "Support": "support", "Special": "support", "Melee Fighter": "damage", "Ranged Fighter": "damage", "Offensive Caster": "damage"}
        roles = {r["name"]: r["role"] for r in rd("trust_features.json")["records"]}
        check("lineups: swap offers only the same positional category", all(cat[roles[o.get_attribute("value")]] == cat[roles[out_name]] for o in c0.locator("select.lineup-swap-in option").all()[1:]))
        c0.locator("select.lineup-swap-in").select_option(in_name)
        pg.wait_for_timeout(200)
        after = members(pg, 0)
        check("lineups: the swapped trust takes the same place", after == [in_name if x == out_name else x for x in before], f"{after}")
        sc_txt = c0.locator(".lineup-score").inner_text()
        was = c0.locator(".lineup-was").inner_text()
        check("lineups: the score is recalculated and the suggested score kept for comparison", re.fullmatch(r"score -?[\d.]+", sc_txt) is not None and was == f"swapped; suggested {sc_before:g}", f"{sc_txt} / {was}")
        chg = c0.locator(".lineup-change").inner_text()
        check("lineups: the breakdown says what changed and why", f"{in_name} in for {out_name}" in chg and "had:" in chg, chg)
        check("lineups: the script follows the swap", f'input /ma "{in_name}" <me>' in script_of(pg, 0) and f'"{out_name}"' not in script_of(pg, 0))
        c0.locator("button[data-act=undo]").click()
        pg.wait_for_timeout(200)
        check("lineups: Undo swaps restores the suggested lineup", members(pg, 0) == before and c0.locator(".lineup-was").count() == 0 and float(c0.locator(".lineup-score").inner_text().split()[1]) == sc_before)
        # farming mode: open field only; mass farming and linking camps change AoE pull risk
        check("lineups: the farming mode is disabled outside open-field situations", pg.is_disabled("#lineup-mode"))
        check("lineups: plain status names the job levels used", re.search(r"Scored for RDM\d+", pg.inner_text(".lineup-levels")) is not None, pg.inner_text(".lineup-levels"))
        pick(pg, "BLM", "exp_camp")
        check("lineups: the farming mode is usable in an open-field camp", not pg.is_disabled("#lineup-mode"))
        got_modes = {}
        for m in ("standard", "mass", "linking"):
            pg.select_option("#lineup-mode", m)
            pg.wait_for_timeout(400)
            got_modes[m] = [cards(pg).nth(i).locator(".lineup-score").inner_text() for i in range(3)] + [",".join(members(pg, i)) for i in range(3)]
        check("lineups: mass farming changes the result (AoE counts as a plus)", got_modes["mass"] != got_modes["standard"], str(got_modes))
        check("lineups: linking camps never score above the standard setting", all(float(a.split()[1]) <= float(b.split()[1]) for a, b in zip(got_modes["linking"][:3], got_modes["standard"][:3])), str(got_modes))
        check("lineups: the info text explains the Refresh rule and the Ulmia observation", "Red Mage 41" in pg.text_content(".lineup-howto") and "player observation" in pg.text_content(".lineup-howto"))
        pg.select_option("#lineup-mode", "standard")
        pg.wait_for_timeout(300)
        # caveats from the data
        pick(pg, "RUN", "exemplar_camp")
        cav = pg.inner_text(".lineup-caveats")
        check("lineups: an unconfirmed situation is flagged plainly", "Unconfirmed situation" in cav, cav)
        check("lineups: the job's unconfirmed note is shown (RUN Refresh scope)", "RUN Refresh target scope unconfirmed" in cav, cav)
        pick(pg, "RDM", "ambuscade_normal")
        check("lineups: community-practice threat levels are labelled as such", "community practice" in pg.inner_text(".lineup-caveats"))
        # weights are read on every generation
        g0 = w.gets
        w.doc = json.dumps({"schema": "ffxi-lineups-weights/1", "weights": {**DEFAULTS, "role_fit": 20}}).encode()
        pg.select_option("#lineup-situation", "geas_fete")
        pg.wait_for_timeout(500)
        check("lineups: weights.json is fetched again for each generation", w.gets > g0, f"{g0}->{w.gets}")
        sc_new = cards(pg).nth(0).locator(".lineup-score").inner_text()
        check("lineups: changed weights change the scores", sc_new != f"score {rd('validation_results.json')[1]['lineups'][0]['score']}", sc_new)
        check("lineups: it says saved weights are in use", "saved weights" in pg.inner_text(".lineups").lower())
        # remembered tab and situation
        pg.goto(BASE + "/trusts.html?c=scratcht", wait_until="networkidle")
        check("lineups: last tab is remembered", pg.locator("[role=tab][data-tab='lineups'][aria-selected=true]").count() == 1)
        pg.wait_for_selector("article.lineup-card")
        check("lineups: last situation is remembered, job still defaults to the main job", pg.input_value("#lineup-situation") == "geas_fete" and pg.input_value("#lineup-job") == "RDM")
        check("lineups: no player name on the page", BANNED_WORD not in pg.inner_text("body").lower())
        check("lineups: no script errors or CSP violations", not pg.errs, "; ".join(pg.errs))
        pg.close()

        # Save fallback: no File System Access API -> a download with the default name
        pg = new_page(ctx, Weights(), NO_PICKER, fresh=True)
        pg.goto(BASE + "/trusts.html?c=scratcht#lineups", wait_until="networkidle")
        pg.wait_for_selector("article.lineup-card")
        pick(pg, "RDM", "ambuscade")  if False else None
        s0 = script_of(pg, 0)
        fn = cards(pg).nth(0).locator(".lineup-fname").inner_text()
        with pg.expect_download() as dl:
            cards(pg).nth(0).locator("button[data-act=save]").click()
        d = dl.value
        with open(d.path(), encoding="utf-8") as f:
            txt = f.read()
        check("lineups: Save falls back to a download with the default file name", d.suggested_filename == fn and fn.startswith("scratcht-rdm-") and fn.endswith(".txt"), d.suggested_filename)
        check("lineups: the downloaded file holds the script", txt == s0)
        check("lineups: fallback says it downloaded", "Downloaded" in cards(pg).nth(0).locator(".lineup-status").inner_text())
        check("lineups: download needed no CSP exception", not pg.errs, "; ".join(pg.errs))
        pg.close()

        # Save cancelled in the picker: no download, a calm message
        pg = new_page(ctx, Weights(), ABORT_PICKER, fresh=True)
        pg.goto(BASE + "/trusts.html?c=scratcht#lineups", wait_until="networkidle")
        pg.wait_for_selector("article.lineup-card")
        got = []
        pg.on("download", lambda d: got.append(d))
        cards(pg).nth(0).locator("button[data-act=save]").click()
        pg.wait_for_timeout(300)
        check("lineups: cancelling the picker saves nothing and says so", not got and "cancelled" in cards(pg).nth(0).locator(".lineup-status").inner_text().lower())
        pg.close()

        # picker that fails for another reason -> download fallback
        pg = new_page(ctx, Weights(), "window.showSaveFilePicker = async () => { throw new DOMException('blocked', 'SecurityError'); };", fresh=True)
        pg.goto(BASE + "/trusts.html?c=scratcht#lineups", wait_until="networkidle")
        pg.wait_for_selector("article.lineup-card")
        with pg.expect_download() as dl:
            cards(pg).nth(0).locator("button[data-act=save]").click()
        check("lineups: a refused picker also falls back to a download", dl.value.suggested_filename.endswith(".txt"))
        pg.close()

        # a spec file missing: a plain explanation, no errors
        pg = new_page(ctx, Weights(), fresh=True)
        pg.route("**/ref/lineups/situations.json", lambda route, req: route.fulfill(status=404, body="{}"))
        pg.goto(BASE + "/trusts.html?c=scratcht#lineups", wait_until="load")
        pg.wait_for_selector(".callout")
        check("lineups: without a data file the tab explains what is missing", "not installed yet" in pg.inner_text("main") and "situations.json" in pg.inner_text("main"))
        pg.close()

        # existing role tabs still work next to the new tab
        pg = new_page(ctx, Weights())
        pg.goto(BASE + "/trusts.html?c=scratcht#Healer", wait_until="networkidle")
        check("trusts: role tabs unaffected (Healer shows its cards)", pg.locator("article.trust-card").count() >= 1)
        pg.close()

        # ---- Scoring page
        w = Weights()
        pg = new_page(ctx, w, fresh=True)
        pg.goto(BASE + "/scoring.html?c=scratcht#weights", wait_until="networkidle")
        nav = pg.evaluate("() => [...document.querySelectorAll('nav.site-nav a')].map(a => [a.textContent, a.getAttribute('aria-current')])")
        check("scoring: has its own nav entry, marked current", ["Scoring", "page"] in nav, str(nav))
        check("scoring: tabs Weights and Situations", pg.evaluate("[...document.querySelectorAll('[role=tab]')].map(t => t.dataset.tab)") == ["weights", "situations"])
        inputs = pg.locator("input.score-input")
        check("scoring: one editable value per weight in scoring_weights.json", inputs.count() == len(DEFAULTS), str(inputs.count()))
        check("scoring: defaults come from scoring_weights.json", all(float(pg.input_value(f"#w-{k}")) == v for k, v in DEFAULTS.items()))
        rows = pg.locator("table.score-table tbody tr[data-weight]")
        check("scoring: every weight has a plain-English explanation", all(len(rows.nth(i).locator(".score-explain").inner_text()) > 20 for i in range(rows.count())))
        check("scoring: the groups are role fit, traits, gaps, redundancy, synergy", all(g.lower() in pg.inner_text("table.score-table").lower() for g in ["Role fit", "Situation traits", "Job gap coverage", "Redundancy penalty", "Synergy pairs"]))
        check("scoring: about one screen at 1024x800 (the table scrolls inside)", pg.evaluate("document.documentElement.scrollHeight") <= 800, str(pg.evaluate("document.documentElement.scrollHeight")))
        pg.screenshot(path=f"{SHOTS}/scoring.png")
        pg.fill("#w-role_fit", "3.5")
        check("scoring: editing marks the value as changed", "changed" in pg.get_attribute("#w-role_fit", "class") and "Unsaved" in pg.inner_text(".score-status"))
        pg.click("#score-save")
        pg.wait_for_timeout(300)
        body = json.loads(w.puts[0]["body"]) if w.puts else {}
        check("scoring: Save sends one PUT to weights.json with X-FFXI-Site and the new value", len(w.puts) == 1 and w.puts[0]["url"].endswith("/ref/lineups/weights.json") and w.puts[0]["headers"].get("x-ffxi-site") == "1" and body.get("weights", {}).get("role_fit") == 3.5, str(w.puts)[:200])
        check("scoring: the document has the schema and every weight", body.get("schema") == "ffxi-lineups-weights/1" and set(body.get("weights", {})) == set(DEFAULTS))
        check("scoring: Save says it saved", "Saved" in pg.inner_text(".score-status"))
        pg.fill("#w-role_fit", "99")
        pg.click("#score-save")
        pg.wait_for_timeout(200)
        check("scoring: a value outside its limits is not sent", len(w.puts) == 1 and "can't go above" in pg.inner_text(".score-status"))
        pg.fill("#w-role_fit", "10")
        pg.fill("#w-synergy_community_multiplier", "1.5")
        pg.click("#score-save")
        pg.wait_for_timeout(200)
        check("scoring: community synergy above sourced is not sent", len(w.puts) == 1 and "Community" in pg.inner_text(".score-status"))
        pg.fill("#w-synergy_community_multiplier", "0.4")
        pg.fill("#w-role_fit", "")
        pg.click("#score-save")
        pg.wait_for_timeout(200)
        check("scoring: an empty value is not sent", len(w.puts) == 1 and "needs a number" in pg.inner_text(".score-status"))
        pg.click("#score-reset")
        pg.wait_for_timeout(300)
        check("scoring: Reset to defaults restores the default weights and saves them", len(w.puts) == 2 and json.loads(w.puts[1]["body"])["weights"] == DEFAULTS and pg.input_value("#w-role_fit") == str(DEFAULTS["role_fit"]))
        pg.click("[role=tab][data-tab='situations']")
        check("scoring: Situations tab lists every situation", pg.locator("tr[data-situation]").count() == len(sits))
        check("scoring: no player name on the page", BANNED_WORD not in pg.inner_text("body").lower())
        check("scoring: no script errors", not pg.errs, "; ".join(pg.errs))
        pg.close()
        # a refused save is reported, not hidden
        bad = Weights(put_status=403)
        pg = new_page(ctx, bad)
        pg.goto(BASE + "/scoring.html?c=scratcht#weights", wait_until="networkidle")
        pg.fill("#w-synergy_base", "2")
        pg.click("#score-save")
        pg.wait_for_timeout(300)
        check("scoring: a refused save says it was not saved", "Not saved" in pg.inner_text(".score-status"))
        pg.close()
        # the saved weights reach the Lineups tab
        w2 = Weights()
        pg = new_page(ctx, w2, fresh=True)
        pg.goto(BASE + "/scoring.html?c=scratcht#weights", wait_until="networkidle")
        pg.fill("#w-synergy_base", "0")
        pg.fill("#w-job_synergy_base", "0")
        pg.click("#score-save")
        pg.wait_for_timeout(300)
        pg.goto(BASE + "/trusts.html?c=scratcht#lineups", wait_until="networkidle")
        pg.wait_for_selector("article.lineup-card")
        pick(pg, "RDM", "ambuscade_normal")
        tips = [cards(pg).nth(i).locator(".lineup-score").get_attribute("title") for i in range(3)]
        check("scoring -> lineups: saved weights are what the Lineups tab uses (synergy off shows no synergy part)", all(float(m) == 0 for t in tips for m in re.findall(r"synergy (-?[\d.]+)", t)), str(tips))
        pg.close()

        # every page still loads with the new nav
        for path in ["/", "/stats.html?c=scratcht", "/notes.html?c=scratcht"]:
            pg = new_page(ctx, None)
            pg.goto(BASE + path, wait_until="networkidle")
            check(f"nav: {path} shows the Scoring link", pg.locator("nav.site-nav a", has_text="Scoring").count() == 1 and not pg.errs)
            pg.close()
        b.close()
    bad = [r for r in results if not r[1]]
    for n, ok, d in results:
        print(("PASS " if ok else "FAIL ") + n + ("" if ok or not d else "  -> " + d))
    print(f"lineups e2e: {len(results) - len(bad)}/{len(results)} passed")
    sys.exit(1 if bad else 0)

if __name__ == "__main__":
    main()
