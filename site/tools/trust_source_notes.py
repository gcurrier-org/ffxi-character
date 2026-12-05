#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Notes for trusts that have no Trust Guide row, compiled only from the wiki text (dev-time helper for
tools/make_trust_notes.py).

Everything a record says is the cleaned text of a source line: the FFXIclopedia trust page (Notes, role, job) and the
BG-Wiki "Trusts" section (Job, Spells, Abilities, Weapon Skills, Special, Synergy). Nothing is paraphrased or added;
only wiki markup is removed and sub-bullets are joined onto their parent line. Lines that are not behaviour (how to get
the trust) are left out and logged in the audit. Where a page flags its own line ({{Verification}}, {{question}},
{{Information Needed}}) the marker stays in the text as "(unverified)" / "(more information needed)" and the line is
listed in "unconfirmed" with the reason. A field no source states is left empty and listed in "unconfirmed".
"""
import re

FFX, BG = "ffxiclopedia", "bg-wiki"
JOBS = {"Warrior": "WAR", "Monk": "MNK", "White Mage": "WHM", "Black Mage": "BLM", "Red Mage": "RDM", "Thief": "THF",
        "Paladin": "PLD", "Dark Knight": "DRK", "Beastmaster": "BST", "Bard": "BRD", "Ranger": "RNG", "Samurai": "SAM",
        "Ninja": "NIN", "Dragoon": "DRG", "Summoner": "SMN", "Blue Mage": "BLU", "Corsair": "COR", "Puppetmaster": "PUP",
        "Dancer": "DNC", "Scholar": "SCH", "Geomancer": "GEO", "Rune Fencer": "RUN"}
ABBR = set(JOBS.values())
ROLE_MAP = {"Active Support": "Support", "Passive Support": "Special", "Support (Passive)": "Special",
            "Melee": "Melee Fighter", "Melee Fighter/Tank": "Melee Fighter"}
UNVERIFIED = re.compile(r"\{\{\s*(verification|question)\s*\}\}", re.I)
MOREINFO = re.compile(r"\{\{\s*(information needed|information)\s*\}\}", re.I)
FLAGS = {"(unverified)": "flags this line as needing verification", "(more information needed)": "asks for more information on this line"}
NAVBOX = re.compile(r"\{\{\s*(UnityTrust|PassiveTrust|Trust II|Trust UC|Trust|KeyItem|TrustNavBox|spoiler2?|Spoiler3|Disambig3)\s*\}\}", re.I)
ICON = re.compile(r"\{\{\s*(fire|ice|wind|earth|lightning|thunder|water|light|dark|piercing|slashing|blunt|"
                  r"Fragmentation|Distortion|Fusion|Gravitation|Liquefaction|Induration|Detonation|Scission|Impaction|"
                  r"Reverberation|Transfixion|Compression)\s*\}\}(\s*)(\S*)", re.I)
ACQUIRE = re.compile(r"\b(learn(?:ed|s)?\b|Trust permit|[Oo]btain|[Aa]cquir|[Cc]ipher|speak(?:ing)? to|[Tt]rade[sd]? |"
                     r"Record of Eminence|[Rr]eward|[Ii]n possession of)")
ACTS = re.compile(r"\b(uses?|casts?|will|attacks?|heals?|gains?|possess(?:es)?|holds?)\b", re.I)
LIST_HEADS = {"weapon skills", "weapon skill", "spells", "job abilities", "abilities", "job traits", "traits", "ws"}
LIST_WORDS = {"uses", "use", "the", "following", "weapon", "skills", "skill", "ws", "casts", "cast", "spells", "and", "abilities",
              "job", "also", "can", "will", "i", "ii", "iii", "iv", "v", "vi", "up", "to"}
EXTLINK = re.compile(r"\[\[?https?://[^\s\]]+(?: ([^\]]*))?\]\]?")


def _icons(m):
    name, sp, nxt = m.group(1), m.group(2), m.group(3)
    if nxt.lower().strip(".,:;()").startswith(name.lower()):
        return nxt
    return name.capitalize() + (sp or " ") + nxt


def clean(s):
    """Wikitext -> plain text. Keeps every word of the line; only markup goes (verification flags become words)."""
    s = re.sub(r"<ref[^>]*/>", "", s)
    s = re.sub(r"<ref[^>]*>.*?</ref>", "", s, flags=re.S)
    s = EXTLINK.sub(lambda m: "" if (m.group(1) or "").strip().lower() in ("", "official synergy hint", "source") else m.group(1), s)
    s = re.sub(r"\[\[(?:File|Image):[^\]]*\]\]", "", s)
    s = re.sub(r"\{\{\s*H:text\|[^|{}]*\|([^{}]*)\}\}", r"\1", s)
    s = re.sub(r"\{\{\s*[Ll]ocation(?: Tooltip)?\|([^|{}]*)\|([^|{}]*)\}\}", r"\1 (\2)", s)
    s = re.sub(r"\{\{\s*[Ll]ocation(?: Tooltip)?\|([^|{}]*)\}\}", r"\1", s)
    s = re.sub(r"\{\{\s*PAGENAME\s*\}\}", "this trust", s)
    s = UNVERIFIED.sub(" (unverified)", s)
    s = MOREINFO.sub(" (more information needed)", s)
    s = NAVBOX.sub("", s)
    s = ICON.sub(_icons, s)
    s = re.sub(r"\{\{[^{}]*\}\}", "", s)
    s = re.sub(r"\[\[:?(?:Category:)?(?:[^\]|]*\|)?([^\]]*)\]\]", r"\1", s)
    s = re.sub(r"'''?", "", s)
    s = re.sub(r"</?(?:br|small|span|sup|sub|b|i|u|center|div|big|nowiki)[^>]*>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.;:)])", r"\1", s)
    s = re.sub(r"\(\s+", "(", s)
    s = re.sub(r"\.\s*\.", ".", s)
    return s.strip(" *")


def _join(parent, sub):
    """Parent line + a sub-bullet, without doubling punctuation."""
    parent = parent.rstrip()
    if parent.endswith(":") or parent[-1:] in '.!?)"':
        return parent + " " + sub
    return parent + ": " + sub


def _end(t):
    t = re.sub(r"\s+", " ", t).strip()
    return t + "." if t and t[-1] not in '.!?)"' else t


def items(text):
    """Bullet list -> [{text, heading, raw, list}]. A bold heading line ("'''Spells:'''" or "*'''Spells:'''") opens a
    section whose bullets are items; deeper bullets are joined onto the item above them."""
    out, heading, base, last = [], "", 1, None
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        lvl = len(re.match(r"^[*:#]*", line).group(0))
        body = line[lvl:].strip()
        m = re.match(r"^'''([^']+?):?'''\s*(?:\([^)]*\))?\s*:?\s*$", body)
        if m:  # heading-only line
            heading, base, last = clean(m.group(1)).rstrip(":").strip(), lvl + 1, None
            continue
        if heading and lvl < base:
            heading, base = "", 1
        ih = re.match(r"^'''([^']+?):?'''\s*(?:\([^)]*\))?\s*:?\s*(.+)$", body)  # inline heading
        t = clean(ih.group(2) if ih else body)
        if not t or re.fullmatch(r"\((?:unverified|more information needed)\)\.?", t):
            continue
        if last is not None and lvl > last["lvl"]:
            bare = bool(re.fullmatch(r"\[\[[^\]]+\]\](?:\s*\([^)]*\))?", body))  # a sub-bullet that is just a name
            if bare and last.get("names"):
                last["text"] = last["text"].rstrip(".") + ", " + t
            elif bare:
                last["text"] = last["text"].rstrip(".").rstrip(":") + ": " + t
            else:
                last["text"] = _join(last["text"] if last["text"].endswith(":") else _end(last["text"]), t)
            last["names"] = bare
            last["raw"] += "\n" + line
            continue
        if lvl == 0 and last is not None and last["lvl"] == 0 and not heading:
            last["text"] += " " + t; last["raw"] += "\n" + line
            continue
        h = clean(ih.group(1)).rstrip(":").strip() if ih else heading
        last = {"text": t, "heading": h, "raw": line, "lvl": lvl, "own": bool(ih)}
        out.append(last)
    merged = []
    for it in out:
        h = it["heading"]
        islist = bool(h) and h.lower() in LIST_HEADS
        if islist and not it["own"] and merged and merged[-1]["heading"] == h and merged[-1].get("list") and not merged[-1]["own"]:
            merged[-1]["text"] = merged[-1]["text"].rstrip(".") + ", " + it["text"]
            merged[-1]["raw"] += "\n" + it["raw"]
            continue
        if h and h.lower() not in ("notable", "notes", "other", "general"):
            it = dict(it, text=f"{h}: {it['text']}")
        it["list"] = islist
        merged.append(it)
    for it in merged:
        it["text"] = _end(it["text"])
        it["flags"] = [k for k in FLAGS if k in it["text"]]
    return merged


def fields(txt):
    d = {}
    for m in re.finditer(r"\n\|\s*([A-Za-z ]+?)\s*=(.*?)(?=\n\|\s*[A-Za-z ]+?\s*=|\n\}\}|\Z)", "\n" + txt, re.S):
        d[m.group(1).strip().lower()] = m.group(2).strip()
    return d


def jobs_of(v):
    """'[[Black Mage]] / [[Warrior]]' or '[[NIN]]/[[WAR]]' -> ('BLM', 'WAR'); None for a part that is not a job."""
    if not v:
        return None, None
    v = re.sub(r'"[^"]*"', "", re.sub(r"\{\{[^{}]*\}\}", "", v))
    parts = [clean(p).strip() for p in re.split(r"\s*/\s*", v)]
    out = []
    for p in parts[:2]:
        p = re.sub(r"\s*\(.*\)$", "", p)
        out.append(JOBS.get(p) or (p.upper() if p.upper() in ABBR else None))
    return (out + [None, None])[0], (out + [None, None])[1]


def words(s):
    return {w for w in re.findall(r"[a-z0-9]{4,}", s.lower())}


def names_in(raw):
    return [clean(m.group(0)).lower() for m in re.finditer(r"\[\[(?!File:|Image:)[^\]]+\]\]", raw)]


def list_sentence(label, raw):
    t = clean(raw.replace("\n", ", "))
    t = re.sub(r"(?:\s*/)+\s*(?=,|$|\()", "", t)
    t = re.sub(r"\s*,\s*,+", ",", t).strip(" ,")
    return f"{label}: {t}." if t else ""


TAG_RULES = [  # (UI tag, regex on the cleaned source text) - every hit is a word the source itself uses
    ("heal", r"\bCure\b|\bCuraga\b|Curing Waltz|Divine Waltz|Vivifying Waltz|\bRegen\b"),
    ("raise", r"\bRaise\b|\bArise\b"),
    ("buff", r"\bHaste\b|\bRefresh\b|\bPhalanx\b|\bProtect(?:ra)?\b|\bShell(?:ra)?\b|\bMarch\b|\bMadrigal\b|\bMinuet\b|\bBallad\b|"
             r"\bPaeon\b|\bMinne\b|\bPrelude\b|Phantom Roll|\bIndi-|\bGeo-|\bFlurry\b|\bAdloquium\b"),
    ("debuff", r"\bDia\b|\bBio\b|\bSlow\b|\bParalyze\b|\bSilence\b|\bGravity\b|\bBlind\b|\bBind\b|\bDistract\b|\bFrazzle\b|\bAddle\b|"
               r"\bDispel\b|\bElegy\b|\bHojo\b|\bKurayami\b|\bJubaku\b|\bAisha\b|\bDokumori\b|\bLullaby\b|Box Step|Quickstep|Stutter Step|Feather Step|\bDefense Down\b|\bPoison\b|\bSleep\b|\bRepose\b"),
    ("stun", r"\bStun\b|Violent Flourish"),
    ("mb", r"[Mm]agic [Bb]urst|[Ee]lemental (?:magic|nukes?)|\b(?:Fire|Blizzard|Aero|Stone|Thunder|Water) (?:I{1,3}|IV|V|VI)\b|"
           r"\b(?:Fir|Blizz|Aer|Ston|Thund|Wat)a(?:ga|ja)\b|-(?:ga|ja) [Ss]pells|\bFlare(?: II)?\b|\bFreeze(?: II)?\b|\bTornado(?: II)?\b|\bQuake(?: II)?\b"),
    ("aoe", r"\b[Aa]o[Ee]\b|[Cc]onal\b|\b(?:Fir|Blizz|Aer|Ston|Thund|Wat)a(?:ga|ja)\b|\bCuraga\b"),
    ("sc", r"[Ss]killchain"),
    ("th", r"Treasure Hunter"),
    ("undead", r"\bBanish|Undead Killer|\b[Uu]ndead\b"),
]
OTHERS = re.compile(r"\b(party|members?|player|others|tank|alliance|allies|summoner)\b", re.I)
NEGATION = re.compile(r"\b(not|never|doesn't|does not|won't|cannot|can't|no longer|unlike|without)\b", re.I)


def tags_for(role, lines):
    """UI filter tags from the cleaned source lines; a negated line never adds a tag."""
    tags = ["tank"] if role == "Tank" else []
    ok = [l for l in lines if not NEGATION.search(l) and not any(fl in l for fl in FLAGS)]  # negated or flagged lines add no tag
    txt = "\n".join(ok)
    # support tags need the spell/ability list or a line about other people (not a self-heal or self-buff)
    party = "\n".join(l for l in ok if re.match(r"(Spells|Abilities|Weapon skills): ", l) or OTHERS.search(l))
    for tag, rx in TAG_RULES:
        if re.search(rx, party if tag in ("heal", "buff", "raise") else txt) and tag not in tags:
            tags.append(tag)
    if "buff" in tags and re.search(r"on (?:him|her)self only|only (?:casts?|uses?)[^.]* on (?:him|her)self", "\n".join(lines), re.I):
        tags.remove("buff")
    return tags


def build_record(name, rid, ffx_page, bg_section, bg_role, roles, ffx_url, bg_url, stamp, ffx_sid, log):
    """One record for a trust without a guide row. ffx_page / bg_section are raw wikitext (or None)."""
    prov, unconf, lines = {}, [], []
    f = fields(ffx_page) if ffx_page else {}
    b = fields(bg_section) if bg_section else {}
    # role: FFXIclopedia first, then BG-Wiki's role table
    role = None
    fr = clean(f.get("role", "")) if f.get("role") else ""
    fr = re.split(r"\s*\|\s*", fr)[0]
    fr = ROLE_MAP.get(fr, fr)
    if fr in roles:
        role, prov["role"] = fr, [FFX]
    elif bg_role in roles:
        role, prov["role"] = bg_role, [BG]
    else:
        why = "FFXIclopedia gives no role" + (f" (it says {fr!r})" if fr else "") + "; BG-Wiki " + (
            f"files it under {bg_role!r}, which is not a role" if bg_role else "gives no role")
        unconf.append({"field": "role", "reason": why})
    # job: FFXIclopedia first unless that page flags its own job line; BG-Wiki fills what it lacks
    fjob = f.get("job", "")
    fflag = bool(UNVERIFIED.search(fjob))
    many = len(re.findall(r"\[\[[^\]]+\]\]", fjob)) > 2  # "[[White Mage]] / [[Black Mage]]/[[Samurai]]": not a main/sub pair
    fj, bj = jobs_of(fjob), jobs_of(b.get("job"))
    main = sub = None
    if fj[0] and many and bj[0]:
        main, sub, prov["job"] = bj[0], bj[1], [BG]
        log("fixed", name, "job", clean(fjob), f"{bj[0]}/{bj[1]}", "FFXIclopedia lists more than two jobs, so it gives no main/support pair; BG-Wiki does")
    elif fj[0] and not fflag:
        main, sub, prov["job"] = fj[0], fj[1], [FFX]
        if not sub and bj[1] and bj[0] == main:
            sub, prov["job"] = bj[1], [FFX, BG]
    elif bj[0]:
        main, sub, prov["job"] = bj[0], bj[1], [BG]
        if fflag:
            log("fixed", name, "job", f"{fj[0]}/{fj[1]} (FFXIclopedia, flagged for verification)", f"{bj[0]}/{bj[1]}",
                "FFXIclopedia flags its job line as unverified; BG-Wiki states the job")
    elif fj[0]:
        main, sub, prov["job"] = fj[0], fj[1], [FFX]
        unconf.append({"field": "job", "reason": "FFXIclopedia flags the job as needing verification and BG-Wiki gives none"})
    else:
        unconf.append({"field": "job", "reason": "neither FFXIclopedia nor BG-Wiki gives a main job for this trust"})
    # summary: the BG-Wiki spell / ability / weapon skill lists (FFXIclopedia list lines when BG-Wiki has none)
    sents, sk = [], []
    for key, label in (("spells", "Spells"), ("abilities", "Abilities"), ("weapon skills", "Weapon skills")):
        if b.get(key) and clean(b[key]).lower().strip(". ") not in ("", "none", "-", "n/a"):
            s = list_sentence(label, b[key]); sents.append(s); sk.append([BG]); lines.append(s)
    notes = re.split(r"'''Dialogue'''|''Dialogue''|==\s*Dialogue", f.get("notes", ""))[0] if f else ""
    fitems = items(notes)
    traits, tk = [], []

    def add(t, kind, flags):
        for fl in flags:
            unconf.append({"field": f"traits[{len(traits)}]", "reason": ("FFXIclopedia " if kind == FFX else "BG-Wiki ") + FLAGS[fl]})
        traits.append(t); tk.append([kind]); lines.append(t)

    if not sents:
        for it in fitems:
            if it["list"]:
                sents.append(it["text"]); sk.append([FFX]); lines.append(it["text"]); it["used"] = True
    summary_txt = " ".join(sents).lower()
    for it in fitems:
        if it.get("used"):
            continue
        t = it["text"]
        if ACQUIRE.search(t) and not ACTS.search(t):
            log("dropped", name, "trait", t, why="how to obtain the trust, not behaviour")
            continue
        nm = names_in(it["raw"])
        resid = " " + re.sub(r"[^a-z]+", " ", t.lower()) + " "
        for n in nm:
            resid = resid.replace(" " + re.sub(r"[^a-z]+", " ", n).strip() + " ", " ")
        resid = [w for w in resid.split() if w not in LIST_WORDS]
        if nm and all(n in summary_txt for n in nm) and not resid:
            log("dropped", name, "trait", t, why="the same list is in the summary (BG-Wiki)")
            continue
        add(t, FFX, it["flags"])
    for key, prefix in (("special", ""), ("synergy", "Synergy: ")):
        for it in items(b.get(key, "")):
            w = words(it["text"])
            dup = next((x for x, k in zip(traits, tk) if k == [FFX] and w and len(w & words(x)) / len(w) >= 0.7), None)
            if dup:
                log("dropped", name, "trait (BG-Wiki)", prefix + it["text"], why="same fact as the FFXIclopedia line: " + dup)
                continue
            add(prefix + it["text"], BG, it["flags"])
    if not sents and not traits:
        unconf.append({"field": "summary", "reason": "neither FFXIclopedia nor BG-Wiki describes what this trust does"})
    prov["summary"], prov["traits"], prov["tip"] = sk, tk, None
    prov["tags"] = "keyword rules over the cited source lines (tools/trust_source_notes.py TAG_RULES)"
    src = ([ffx_sid] if ffx_page else []) + (["bg-wiki-trusts"] if bg_section else [])
    if not src:
        unconf.append({"field": "all", "reason": "no FFXIclopedia page and no BG-Wiki section found for this trust"})
    return {"id": rid, "en": name, "role": role, "mainJob": main, "subJob": sub, "summary": " ".join(sents),
            "traits": traits, "tags": tags_for(role, lines), "tip": "", "note": "", "src": src, "unconfirmed": unconf,
            "page": ({"kind": FFX, "url": ffx_url, "retrievedAt": stamp} if ffx_page else None),
            "pageBg": ({"kind": BG, "url": bg_url, "retrievedAt": stamp} if bg_section else None),
            "provenance": prov, "basis": "source-text"}
