#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-only
# SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
"""Battle Stats: parse Windower 4 Logger .log files and answer five combat questions.

Read-only toward the game: this module only reads text log files that the Windower Logger plugin already wrote.
It makes no network calls. Nothing about the log is guessed: a line that is not recognised as a battle line is
dropped silently and never counted or shown.

Two layers:
  parse_log(text, char_name, ref)       -> one parsed log: battle events, fights, areas
  build_stats(logs, ...)                -> the JSON payload for the page (Q1-Q5), from one or more parsed logs
"""
import collections
import datetime
import os
import re

SCHEMA = "ffxi-battle-stats/1"
TS_RE = re.compile(r"^\[(\d{2}):(\d{2}):(\d{2})\] ")
FILE_DATE_RE = re.compile(r"_(\d{4})\.(\d{2})\.(\d{2})(?:[ _(].*)?\.log$", re.I)
LOG_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.()+-]{0,95}\.log$")
THE_RE = re.compile(r"^[Tt]he (?=\S)")
GAP_SECONDS = 90          # a quiet gap this long inside a log starts a new fight
ENGAGED_WINDOW = 12       # an enemy counts as still engaged if seen within this many battle events
MIN_PRESENT = 3           # a trust counts as "in the lineup" for a fight with at least this many events there
DOT_RE = re.compile(r"^(Dia|Bio|Poison|Burn|Frost|Choke|Rasp|Shock|Drown|Kaustra)\b", re.I)
SKILL_ELEMENTAL = 36      # Windower res: skill id of Elemental Magic (nukes)
TIER_LABEL = {"field": "Field / CP", "nm": "NM (named enemy)", "bf": "Battlefield / BCNM"}
TIER_ORDER = ["field", "nm", "bf"]
DAMAGE_TYPES = [
    ("melee", "Melee"), ("crit", "Crits"), ("ranged", "Ranged"), ("ws", "Weapon skills"),
    ("nuke", "Nukes / Magic"), ("addl", "Enspell / Additional effect"), ("sc", "Skillchains"), ("dot", "DoTs"),
]


def pkey(name):
    """Comparison key for a name: no '(UC)' style suffix, no spaces or punctuation, lower case."""
    s = re.sub(r"\s*\(.*?\)", "", name or "")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def decode_log(data):
    """Windower writes the file in the system code page: UTF-8 if it is valid, otherwise Shift-JIS (cp932)."""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp932", "replace")


def log_date_from_name(name):
    m = FILE_DATE_RE.search(name or "")
    if not m:
        return None
    try:
        return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
    except ValueError:
        return None


def clean_bf_name(raw):
    """Battlefield names come wrapped in auto-translate brackets that decode as junk; keep the star (if any) and the words."""
    s = re.sub(r"^[^A-Za-z0-9\u2605\u2606]+", "", raw)
    s = re.sub(r"[^A-Za-z0-9.!?)']+$", "", s)
    return s.strip() or "Battlefield"


# Trust names as the combat log prints them, where that differs from the Trust spell name by more than spaces or a
# "(UC)" suffix (pkey already folds those). Source: the party_name field of the Trust spells in Windower 4 res/spells.lua
# (the same names are in the Windower Trusts addon's data), keyed by spell id. Where the log name is also another trust's
# own name (the "II" / "[S]" / "(UC)" variants print the base name), the summon line in the log
# ("<char> starts casting <spell> on <char>.") decides which trust it is; see _trust_of.
TRUST_LOG_NAMES = {
    954: "InvincibleShld",    # I. Shield (UC)
    956: "JakohWahcondalo",   # Jakoh (UC)
    992: "ArkHM",            # AAHM
    993: "ArkEV",            # AAEV
    994: "ArkMR",            # AAMR
    995: "ArkTT",            # AATT
    996: "ArkGK",            # AAGK
    1004: "Excenmille",      # Excenmille [S]
    1008: "NajaSalaheem",    # Naja (UC)
    1009: "Lion",            # Lion II
    1010: "Zeid",            # Zeid II
    1011: "Prishe",          # Prishe II
    1012: "Nashmeira",       # Nashmeira II
    1013: "Lilisette",       # Lilisette II
    1014: "Tenzen",          # Tenzen II
    1015: "Mumor",           # Mumor II
    1016: "Ingrid",          # Ingrid II
    1017: "Arciela",         # Arciela II
    1018: "Iroha",           # Iroha II
    1019: "Shantotto",       # Shantotto II
}
RESULT_ARROW = "\u2192"   # result lines on a multi-part chat line can start with this arrow ("\x07\u2192Lumber Jill resists the spell.")


def load_ref(web_root):
    """Reference data the parser may use (all local files): trust names, weapon skill names, spell skills."""
    import json
    ref = {"trusts": {}, "ws": set(), "spell_skill": {}}
    base = os.path.join(web_root, "ref")

    def recs(fn):
        try:
            with open(os.path.join(base, fn), encoding="utf-8") as f:
                return json.load(f).get("records", [])
        except (OSError, ValueError):
            return []
    by_id = {}
    for r in recs("trusts.json"):
        if isinstance(r, dict) and r.get("en"):
            k = pkey(r["en"])
            ref["trusts"][k] = {"name": re.sub(r"\s*\(.*?\)", "", r["en"]).strip(), "job": r.get("mainJob"), "role": r.get("role"), "key": k}
            by_id[r.get("id")] = k
    # log name -> [(spell key, is the spell's own name?)]: every trust under its spell name, plus its combat-log name
    names = collections.defaultdict(list)
    for k in ref["trusts"]:
        names[k].append((k, True))
    for sid, log_name in TRUST_LOG_NAMES.items():
        k = by_id.get(sid)
        lk = pkey(log_name)
        if k and lk != k and (k, False) not in names[lk]:
            names[lk].append((k, False))
    ref["trust_names"] = dict(names)
    for r in recs("weapon_skills.json"):
        if isinstance(r, dict) and r.get("en"):
            ref["ws"].add(r["en"].lower())
    for r in recs("spells.json"):
        if isinstance(r, dict) and r.get("en") and r.get("type") != "Trust":
            ref["spell_skill"][r["en"].lower()] = r.get("skill")
    ref["sig"] = "%d-%d-%d" % (len(ref["trusts"]), len(ref["ws"]), len(ref["spell_skill"]))
    return ref


# ------------------------------------------------------------------ parsing
R = re.compile
P_RANGED_HIT = R(r"^(.+?)'s ranged attack strikes true, pummeling (.+?) for (\d+) points? of damage!$")
P_RANGED_CRIT = R(r"^(.+?)'s ranged attack scores a critical hit!$")
P_RANGED_MISS = R(r"^(.+?)'s ranged attack misses\.$")
P_CRIT = R(r"^(.+?) scores a critical hit!$")
P_HIT = R(r"^(.+?) hits (.+?) for (\d+) points? of damage\.$")
P_USES_MISS = R(r"^(.+?) uses (.+?), but misses (.+?)\.$")
P_MISS = R(r"^(.+?) misses (.+?)\.$")
P_PARRY = R(r"^(.+?) parries (.+?)'s attack with (?:his|her|its|their) weapon\.$")
P_EVADES = R(r"^(.+?) evades\.$")
P_COUNTER = R(r"^(.+?)'s attack is countered by (.+?)\. (.+?) takes (\d+) points? of damage\.$")
P_COUNTER_SH = R(r"^(.+?)'s attack is countered by (.+?)\. (\d+) of (.+?)'s shadows? absorbs? the damage and disappears\.$")
P_SHADOW = R(r"^(\d+) of (.+?)'s shadows? absorbs? the damage and disappears\.$")
P_SPIKES = R(r"^(.+?)'s spikes deal (\d+) points? of damage to (.+?)\.$")
P_ADDL = R(r"^Additional effect: (.+?) takes (\d+) additional points? of damage\.$")
P_ADDL_ST = R(r"^Additional effect: ([a-z][a-z ]*)\.$")
P_SC = R(r"^Skillchain: (.+?)\.$")
P_READIES = R(r"^(.+?) readies (.+?)\.$")
P_USES = R(r"^(.+?) uses (.+?)(?: on (.+?))?\.(?: .*)?$")
P_CASTS = R(r"^(.+?) casts (.+?)\.$")
P_START = R(r"^(.+?) starts casting (.+?)(?: on (.+?))?\.$")
P_INTERRUPT = R(r"^(.+?)'s casting is interrupted\.$")
P_DEFEATS = R(r"^(.+?) defeats (.+?)\.$")
P_FALLS = R(r"^(.+?) falls to the ground\.$")
P_NOEFFECT = R(r"^(.+?)'s (.+?) has no effect on (.+?)\.$")
P_TAKES = R(r"^(?:Magic Burst! )?(.+?) takes (\d+) points? of damage\.$")
P_MBTAKES = R(r"^Magic Burst! (.+?) takes (\d+) points? of damage\.$")
P_RECOVERS = R(r"^(.+?) recovers (\d+) (HP|MP)\.$")
# "completely resists" is the full-resist wording (e.g. "The Harpimaira completely resists the spell.").
P_RESISTS = R(r"^(.+?)(?: completely)? resists the spell\.$")
P_GAINS = R(r"^(.+?) (?:gains|receives) the effect of (.+?)\.$")
P_REMOVES = R(r"^(.+?) successfully removes (.+?)'s (.+?)\.$")
P_DISAPPEAR = R(r"^(.+?)'s (.+?) effect disappears!$")
P_AFFLICT = R(r"^(.+?) (?:is|are) ((?!no longer)[a-zA-Z' -]+?)\.$")
P_AREA = R(r"^=== Area: (.+?) ===$")
P_CI_ZONE = R(r"^\[CharacterInfo\] zone: (.+?)(?: \(\d+\))?$")
P_BF_ENTER = R(r"^Entering the battlefield for (.+?)!$")
P_BF_CLEAR = R(r"^Battlefield clear time: ")
P_BANTER = R(r"^\((.+?)\) ")

COMBAT_KINDS = {"dmg", "hit", "miss", "evade", "enf", "defeat", "ko"}


class _Ctx:
    """Parser state for one log."""

    def __init__(self, char, ref):
        self.char = char
        self.ref = ref
        self.party = {pkey(char)}
        self.summoned = set()      # spell keys of trusts the character summoned in this log
        self.foes = set()
        self.article = collections.defaultdict(set)   # name -> {True, False}: written with "the" in the log?
        self.events = []
        self.fights = []
        self.areas = []


def _trust_keys(ref):
    """Every name key that can be a trust in the log: spell names and combat-log names."""
    if not ref:
        return set()
    return set(ref.get("trust_names") or ref["trusts"])


def _trust_of(name, ref, summoned=None):
    """The ref/trusts.json record for a name as printed in the log, or None.

    A log name can belong to more than one trust (Shantotto II is printed "Shantotto"). Then the trust the character
    summoned in this log decides; without such a summon line the trust whose own spell name it is wins."""
    if not ref or not name:
        return None
    k = pkey(name)
    cands = (ref.get("trust_names") or {}).get(k)
    if not cands:
        return ref["trusts"].get(k)
    if len(cands) > 1 and summoned:
        hit = [c for c in cands if c[0] in summoned]
        if len(hit) == 1:
            return ref["trusts"].get(hit[0][0])
    own = [c for c in cands if c[1]]
    return ref["trusts"].get((own or cands)[0][0])


def _log_keys_of(spell_key, ref):
    """The spell key plus every combat-log name key that can stand for this trust."""
    out = {spell_key}
    for lk, cands in ((ref or {}).get("trust_names") or {}).items():
        if any(c[0] == spell_key for c in cands):
            out.add(lk)
    return out


# Lines that name a combatant. _prescan reads the actor (and, where the line has one, the target) from each of them, so a
# trust that only shoots, casts or uses abilities is still recognised as part of the party.
_ACTOR_PATTERNS = (
    ("P_RANGED_HIT", 1, 2), ("P_RANGED_CRIT", 1, None), ("P_RANGED_MISS", 1, None),
    ("P_CRIT", 1, None), ("P_HIT", 1, 2), ("P_USES_MISS", 1, 3), ("P_MISS", 1, 2),
    ("P_PARRY", 1, 2), ("P_EVADES", 1, None), ("P_COUNTER", 2, 3), ("P_COUNTER_SH", 2, 1),
    ("P_SPIKES", 1, 3), ("P_READIES", 1, None), ("P_USES", 1, 3), ("P_CASTS", 1, None), ("P_START", 1, 3),
    ("P_INTERRUPT", 1, None), ("P_DEFEATS", 1, 2), ("P_NOEFFECT", 1, 3),
)


def _prescan(lines, st):
    ref = st.ref
    ref_keys = _trust_keys(ref)
    banter, actors = set(), set()
    ck = pkey(st.char)
    pats = [(globals()[n], a, t) for n, a, t in _ACTOR_PATTERNS]
    for raw in lines:
        a = raw.split("\x07")[0]
        m = P_BANTER.match(a)
        if m:
            banter.add(pkey(m.group(1)))
            continue
        ms = P_START.match(a)
        if ms and pkey(_nm(ms.group(1))[0]) == ck and ms.group(3) and pkey(_nm(ms.group(3))[0]) == ck:
            k = pkey(ms.group(2))
            if k and (k in ref_keys or k in banter):
                st.summoned.add(k)
                st.party |= _log_keys_of(k, ref) if k in (ref["trusts"] if ref else {}) else {k}
        for pat, ai, ti in pats:
            m = pat.match(a)
            if not m:
                continue
            actors.add(pkey(_nm(m.group(ai))[0]))
            if ti is not None and m.group(ti):
                actors.add(pkey(_nm(m.group(ti))[0]))
            break
    st.party |= {k for k in actors if k in ref_keys}
    # who is an enemy: the other side of a hit / miss / defeat / ranged attack / missed ability that involves the party
    for raw in lines:
        a = raw.split("\x07")[0]
        for pat, xi, yi in ((P_USES_MISS, 1, 3), (P_RANGED_HIT, 1, 2), (P_HIT, 1, 2), (P_MISS, 1, 2), (P_DEFEATS, 1, 2)):
            m = pat.match(a)
            if m:
                break
        else:
            continue
        x, y = _nm(m.group(xi), st)[0], _nm(m.group(yi), st)[0]
        if pkey(x) in st.party and pkey(y) not in st.party:
            st.foes.add(y)
        elif pkey(y) in st.party and pkey(x) not in st.party:
            st.foes.add(x)


def _nm(raw, st=None):
    s = raw.strip()
    if s.startswith(RESULT_ARROW):
        s = s[len(RESULT_ARROW):].lstrip()
    if s.startswith("Magic Burst! "):
        s = s[13:]
    m = THE_RE.match(s)
    if m:
        s = s[m.end():]
        if st is not None:
            st.article[s].add(True)
        return s, True
    if st is not None:
        st.article[s].add(False)
    return s, False


def parse_log(text, char, ref=None, file_name="", file_date=None):
    """Parse one Logger file. Returns a dict (see the end of this function)."""
    lines = text.replace("\r", "").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    # timestamps
    stamped = 0
    body = []
    tsv = []
    for raw in lines:
        m = TS_RE.match(raw)
        if m:
            stamped += 1
            tsv.append(int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)))
            body.append(raw[m.end():])
        else:
            tsv.append(None)
            body.append(raw)
    nonblank = sum(1 for x in lines if x.strip())
    has_ts = nonblank > 0 and stamped >= max(1, int(nonblank * 0.5))
    # make the clock monotonic across midnight
    if has_ts:
        day = 0
        last = None
        for i, v in enumerate(tsv):
            if v is None:
                continue
            if last is not None and v + 43200 < last % 86400 + 0 and v < last % 86400 - 43200:
                day += 86400
            last = v + day
            tsv[i] = v + day
    else:
        tsv = [None] * len(lines)
    st = _Ctx(char, ref)
    _prescan(body, st)
    ref_ws = ref["ws"] if ref else set()
    ev = st.events

    def party(n):
        return pkey(n) in st.party

    state = {"area": None, "area_n": -1, "bf": None, "fight": None, "ctx": None, "pending_ready": {}, "pending_cast": None,
             "last_ws": None, "last_hit": None, "last_ln": 0, "ctxs": {}, "dot_by": {}, "last_seen": {}, "fight_n": 0}

    def add(kind, ts, line, **kw):
        e = {"i": len(ev), "ts": ts, "n": line, "k": kind}
        e.update(kw)
        # fight bookkeeping
        f = state["fight"]
        if kind in COMBAT_KINDS and kw.get("e"):
            foe = kw["e"]
            if f is None or f["closed"]:
                f = _open_fight(st, state, ts, len(ev))
            f["enemies"][foe] += 1
            state["last_seen"][foe] = len(ev)
        e["f"] = f["id"] if f is not None else None
        if f is not None:
            f["last_i"] = len(ev)
        ev.append(e)
        return e

    def close_fight():
        f = state["fight"]
        if f is not None:
            f["closed"] = True

    def _clear_defeated(foe):
        state["last_seen"].pop(foe, None)
        pet_prefix = foe + "'s "
        for k in [k for k in state["last_seen"] if k.startswith(pet_prefix)]:
            state["last_seen"].pop(k, None)

    def engaged_others(foe):
        n = len(ev)
        pet_prefix = foe + "'s "
        return any(k != foe and not k.startswith(pet_prefix) and n - i <= ENGAGED_WINDOW for k, i in state["last_seen"].items())

    prev_ts = None
    for idx, a_line in enumerate(body):
        ts = tsv[idx]
        ln = idx + 1
        if not a_line.strip():
            continue
        if has_ts and ts is not None and prev_ts is not None and ts - prev_ts > GAP_SECONDS:
            close_fight()
        if ts is not None:
            prev_ts = ts
        segs = a_line.split("\x07")
        a, b = segs[0], (segs[1] if len(segs) > 1 else None)
        # a multi-target move or heal continues on the next few lines ("X takes N points of damage." with no source)
        if state["ctx"] is not None:
            state["ctxs"][state["ctx"][0]] = (state["ctx"], state["last_ln"])
        state["last_ln"] = ln
        state["ctx"] = None

        def getctx(kind, ln=ln):
            c = state["ctxs"].get(kind)
            return c[0] if c and ln - c[1] <= 4 else None

        m = P_AREA.match(a) or P_CI_ZONE.match(a)
        if m:
            close_fight()
            state["area"], state["bf"] = m.group(1), None
            state["area_n"] += 1
            st.areas.append({"n": state["area_n"], "name": m.group(1), "line": ln})
            state["last_seen"].clear()
            continue
        m = P_BF_ENTER.match(a)
        if m:
            close_fight()
            state["bf"] = clean_bf_name(m.group(1))
            continue
        if P_BF_CLEAR.match(a):
            close_fight()
            if state["bf"] is None:
                _recover_mid_entry_feared(st, state)
            state["bf"] = None
            continue
        if P_BANTER.match(a):
            continue

        # ---- melee / ranged
        m = P_RANGED_HIT.match(a)
        if m:
            x, y = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0]
            if party(x):
                state["last_hit"] = (x, len(ev))
                add("dmg", ts, ln, a=x, e=y, amt=int(m.group(3)), sub="ranged")
            continue
        m = P_RANGED_CRIT.match(a)
        if m and b:
            mb = P_TAKES.match(b)
            x = _nm(m.group(1), st)[0]
            if mb and party(x):
                y = _nm(mb.group(1), st)[0]
                state["last_hit"] = (x, len(ev))
                add("dmg", ts, ln, a=x, e=y, amt=int(mb.group(2)), sub="ranged", crit=True)
            continue
        m = P_RANGED_MISS.match(a)
        if m:
            x = _nm(m.group(1), st)[0]
            if party(x):
                add("miss", ts, ln, a=x, e=None, sub="ranged")
            continue
        m = P_CRIT.match(a)
        if m and b:
            mb = P_TAKES.match(b)
            if mb:
                x, y = _nm(m.group(1), st)[0], _nm(mb.group(1), st)[0]
                if party(x) and not party(y):
                    state["last_hit"] = (x, len(ev))
                    add("dmg", ts, ln, a=x, e=y, amt=int(mb.group(2)), sub="crit")
                elif party(y) and not party(x):
                    st.foes.add(x)
                    add("hit", ts, ln, src=x, v=y, e=x, amt=int(mb.group(2)), sub="crit")
            continue
        m = P_USES_MISS.match(a)
        if m:
            x, nmv, y = _nm(m.group(1), st)[0], m.group(2), _nm(m.group(3), st)[0]
            if party(x):
                add("miss", ts, ln, a=x, e=y, sub="ws", nm=nmv)
            elif party(y):
                add("evade", ts, ln, v=y, src=x, e=x, sub="miss", nm=nmv)
                state["ctx"] = ("hit", x, "move", nmv)
            continue
        m = P_HIT.match(a)
        if m:
            x, y = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0]
            n = int(m.group(3))
            if party(x) and not party(y):
                state["last_hit"] = (x, len(ev))
                add("dmg", ts, ln, a=x, e=y, amt=n, sub="melee")
            elif party(y) and not party(x):
                st.foes.add(x)
                add("hit", ts, ln, src=x, v=y, e=x, amt=n, sub="melee")
            continue
        m = P_COUNTER.match(a)
        if m:
            x, y, v = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0], _nm(m.group(3), st)[0]
            if party(v):
                add("hit", ts, ln, src=y, v=v, e=y, amt=int(m.group(4)), sub="counter")
            continue
        m = P_COUNTER_SH.match(a)
        if m:
            x, y = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0]
            if party(x):
                add("evade", ts, ln, v=x, src=y, e=y, sub="shadow")
            continue
        m = P_SHADOW.match(a)
        if m:
            v = _nm(m.group(2), st)[0]
            if party(v):
                add("evade", ts, ln, v=v, src=None, e=None, sub="shadow")
            continue
        m = P_PARRY.match(a)
        if m:
            v, y = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0]
            if party(v):
                add("evade", ts, ln, v=v, src=y, e=y, sub="parry")
            continue
        m = P_EVADES.match(a)
        if m:
            v = _nm(m.group(1), st)[0]
            if party(v):
                add("evade", ts, ln, v=v, src=None, e=None, sub="evades")
            continue
        m = P_MISS.match(a)
        if m:
            x, y = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0]
            if party(x) and not party(y):
                add("miss", ts, ln, a=x, e=y, sub="melee")
            elif party(y) and not party(x):
                st.foes.add(x)
                add("evade", ts, ln, v=y, src=x, e=x, sub="miss")
            continue
        m = P_SPIKES.match(a)
        if m:
            x, y = _nm(m.group(1), st)[0], _nm(m.group(3), st)[0]
            n = int(m.group(2))
            if party(x) and not party(y):
                add("dmg", ts, ln, a=x, e=y, amt=n, sub="spikes")
            elif party(y) and not party(x):
                add("hit", ts, ln, src=x, v=y, e=x, amt=n, sub="spikes")
            continue
        m = P_ADDL.match(a)
        if m:
            y = _nm(m.group(1), st)[0]
            lh = state["last_hit"]
            if not party(y):
                who = lh[0] if lh and len(ev) - lh[1] <= 6 else None
                add("dmg", ts, ln, a=who, e=y, amt=int(m.group(2)), sub="addl")
            else:
                add("hit", ts, ln, src=None, v=y, e=None, amt=int(m.group(2)), sub="addl")
            continue
        if P_ADDL_ST.match(a):
            continue
        m = P_SC.match(a)
        if m and b:
            mb = P_TAKES.match(b)
            if mb:
                y = _nm(mb.group(1), st)[0]
                lw = state["last_ws"]
                add("dmg", ts, ln, a=lw[0] if lw else None, e=y, amt=int(mb.group(2)), sub="sc", nm=m.group(1))
            continue
        m = P_READIES.match(a)
        if m:
            x = _nm(m.group(1), st)[0]
            state["pending_ready"][(x, m.group(2))] = len(ev)
            if not party(x):
                st.foes.add(x)
                state["last_seen"][x] = len(ev)
            continue
        m = P_USES.match(a)
        if m:
            x, nmv = _nm(m.group(1), st)[0], m.group(2)
            tgt = _nm(m.group(3), st)[0] if m.group(3) else None
            pr = state["pending_ready"].pop((x, nmv), None)
            if party(x):
                is_ws = pr is not None or nmv.lower() in ref_ws
                sub = "ws" if is_ws else "ja"
                got = False
                if b:
                    mb = P_TAKES.match(b)
                    mr = P_RECOVERS.match(b)
                    if mb and not party(_nm(mb.group(1), st)[0]):
                        y = _nm(mb.group(1), st)[0]
                        add("dmg", ts, ln, a=x, e=y, amt=int(mb.group(2)), sub=sub, nm=nmv)
                        if sub == "ws":
                            state["last_ws"] = (x, nmv)
                            state["last_hit"] = (x, len(ev) - 1)
                        state["ctx"] = ("dmg", x, sub, nmv)
                        got = True
                    elif mr:
                        add("heal", ts, ln, h=x, t=_nm(mr.group(1), st)[0], amt=int(mr.group(2)), res=mr.group(3), nm=nmv, sub="ability")
                        state["ctx"] = ("heal", x, "ability", nmv)
                        got = True
                if not got:
                    add("ability", ts, ln, a=x, nm=nmv, t=tgt, ws=bool(pr is not None))
                    if tgt and not party(tgt):
                        st.foes.add(tgt)
            else:
                st.foes.add(x)
                state["last_seen"][x] = len(ev)
                if b:
                    mb = P_TAKES.match(b)
                    if mb and party(_nm(mb.group(1), st)[0]):
                        add("hit", ts, ln, src=x, v=_nm(mb.group(1), st)[0], e=x, amt=int(mb.group(2)), sub="move", nm=nmv)
                        state["ctx"] = ("hit", x, "move", nmv)
            continue
        m = P_CASTS.match(a)
        if m:
            x, spell = _nm(m.group(1), st)[0], m.group(2)
            if not b:
                state["pending_cast"] = (x, spell, len(ev))
                continue
            _cast_result(st, state, add, party, ts, ln, x, spell, b)
            continue
        m = P_NOEFFECT.match(a)
        if m:
            x, spell, y = _nm(m.group(1), st)[0], m.group(2), _nm(m.group(3), st)[0]
            if party(x) and not party(y):
                add("enf", ts, ln, a=x, e=y, nm=spell, out="noeffect")
            state["pending_cast"] = None
            continue
        m = P_START.match(a)
        if m:
            x = _nm(m.group(1), st)[0]
            if party(x):
                add("start", ts, ln, a=x, nm=m.group(2), t=_nm(m.group(3), st)[0] if m.group(3) else None)
            continue
        m = P_INTERRUPT.match(a)
        if m:
            x = _nm(m.group(1), st)[0]
            if party(x):
                add("interrupt", ts, ln, a=x)
            continue
        m = P_DEFEATS.match(a)
        if m:
            x, y = _nm(m.group(1), st)[0], _nm(m.group(2), st)[0]
            if party(x) and not party(y):
                st.foes.add(y)
                add("defeat", ts, ln, a=x, e=y)
                _clear_defeated(y)
                if state["bf"] is None and not engaged_others(y):
                    close_fight()
            elif party(y) and not party(x):
                add("ko", ts, ln, v=y, src=x, e=x)
            continue
        m = P_FALLS.match(a)
        if m:
            y = _nm(m.group(1), st)[0]
            if party(y):
                add("ko", ts, ln, v=y, src=None, e=None)
            else:
                st.foes.add(y)
                add("defeat", ts, ln, a=state["dot_by"].get(y), e=y, sub="dot")
                _clear_defeated(y)
                if state["bf"] is None and not engaged_others(y):
                    close_fight()
            continue
        # ---- standalone lines (continuations of the line above)
        m = P_RECOVERS.match(a)
        if m:
            t = _nm(m.group(1), st)[0]
            pc = getctx("heal")
            if pc:
                add("heal", ts, ln, h=pc[1], t=t, amt=int(m.group(2)), res=m.group(3), nm=pc[3], sub=pc[2], cont=True)
                state["ctx"] = pc
            continue
        m = P_TAKES.match(a)
        if m:
            t, n = _nm(m.group(1), st)[0], int(m.group(2))
            pd, ph = getctx("dmg"), getctx("hit")
            if pd and not party(t):
                add("dmg", ts, ln, a=pd[1], e=t, amt=n, sub=pd[2], nm=pd[3], cont=True)
                state["ctx"] = pd
            elif ph and party(t):
                add("hit", ts, ln, src=ph[1], v=t, e=ph[1], amt=n, sub=ph[2], nm=ph[3], cont=True)
                state["ctx"] = ph
            elif not party(t):
                who = state["dot_by"].get(t)
                add("dmg", ts, ln, a=who, e=t, amt=n, sub="dottick")
            continue
        m = P_REMOVES.match(a)
        if m:
            continue

    # ---------- finish fights
    fights = _finish_fights(st, ev, has_ts)
    return {
        "name": file_name, "date": file_date or log_date_from_name(file_name), "has_ts": has_ts, "lines": len(lines),
        "events": ev, "fights": fights, "areas": st.areas, "party": sorted(st.party), "foes": sorted(st.foes),
        "article": {k: sorted(v) for k, v in st.article.items() if k in st.foes},
        "char": char, "summoned": sorted(st.summoned),
    }


def _open_fight(st, state, ts, i):
    state["fight_n"] += 1
    f = {"id": state["fight_n"], "area": state["area"], "area_n": state["area_n"], "bf": state["bf"], "first_i": i, "last_i": i,
         "closed": False, "enemies": collections.Counter()}
    st.fights.append(f)
    state["fight"] = f
    return f


def _cast_result(st, state, add, party, ts, ln, x, spell, b):
    """First line 'X casts S.' with its second segment b."""
    state["pending_cast"] = None
    mb = P_MBTAKES.match(b)
    if mb:
        y = _nm(mb.group(1), st)[0]
        if party(x) and not party(y):
            add("dmg", ts, ln, a=x, e=y, amt=int(mb.group(2)), sub="nuke", nm=spell, mb=True)
            state["ctx"] = ("dmg", x, "nuke", spell)
        return
    mt = P_TAKES.match(b)
    if mt:
        y, n = _nm(mt.group(1), st)[0], int(mt.group(2))
        if party(x) and not party(y):
            if DOT_RE.match(spell):
                add("dmg", ts, ln, a=x, e=y, amt=n, sub="dot", nm=spell)
                state["dot_by"][y] = x
                state["ctx"] = ("dmg", x, "dot", spell)
            else:
                add("dmg", ts, ln, a=x, e=y, amt=n, sub="nuke", nm=spell)
                state["ctx"] = ("dmg", x, "nuke", spell)
        elif party(y) and not party(x):
            st.foes.add(x)
            add("hit", ts, ln, src=x, v=y, e=x, amt=n, sub="spell", nm=spell)
            state["ctx"] = ("hit", x, "spell", spell)
        return
    mr = P_RECOVERS.match(b)
    if mr:
        add("heal", ts, ln, h=x, t=_nm(mr.group(1), st)[0], amt=int(mr.group(2)), res=mr.group(3), nm=spell, sub="spell")
        state["ctx"] = ("heal", x, "spell", spell)
        return
    ms = P_RESISTS.match(b)
    if ms:
        y = _nm(ms.group(1), st)[0]
        if party(x) and not party(y):
            add("enf", ts, ln, a=x, e=y, nm=spell, out="resist")
            if DOT_RE.match(spell):
                pass
        elif party(y) and not party(x):
            st.foes.add(x)
            add("evade", ts, ln, v=y, src=x, e=x, sub="resist", nm=spell)
        return
    mrem = P_REMOVES.match(b)
    if mrem:
        add("remove", ts, ln, h=x, t=_nm(mrem.group(2), st)[0], nm=spell, what=mrem.group(3))
        return
    md = P_DISAPPEAR.match(b)
    if md:
        tgt = _nm(md.group(1), st)[0]
        if party(tgt):
            add("remove", ts, ln, h=x, t=tgt, nm=spell, what=md.group(2))
        elif party(x):
            add("enf", ts, ln, a=x, e=tgt, nm=spell, out="land")
        return
    mg = P_GAINS.match(b)
    if mg:
        if party(x):
            tgt = _nm(mg.group(1), st)[0]
            if party(tgt):
                add("buff", ts, ln, a=x, t=tgt, nm=spell)
            else:
                add("enf", ts, ln, a=x, e=tgt, nm=spell, out="land")
        return
    ma = P_AFFLICT.match(b)
    if ma and party(x):
        y = _nm(ma.group(1), st)[0]
        if not party(y):
            add("enf", ts, ln, a=x, e=y, nm=spell, out="land")
        return
    return


# ★One to Be Feared (High-Tier Mission Battlefield, Sealion's Den) is fought against Omega and then Ultima.
# Sources: https://ffxiclopedia.fandom.com/wiki/%E2%98%85One_to_be_Feared (Zone: Sealion's Den; Enemies: Omega, Ultima)
# and the recorded runs whose log contains "Entering the battlefield for ★One to Be Feared!".
FEARED_BF_NAME = "★One to Be Feared"
FEARED_BF_AREA = "Sealion's Den"


def _recover_mid_entry_feared(st, state):
    """Group Omega then Ultima as ★One to Be Feared when the entry banner was not logged.

    When chat logging starts after the party has already entered the battlefield, the
    "Entering the battlefield for ..." line is missing, so the defeat of Omega closes its
    fight and Ultima becomes a separate named-enemy fight. The clear line still arrives.
    Only the conservative case is merged: no battlefield name is known, the zone is
    Sealion's Den or was never recorded, and the last two fights of this zone are an
    Omega-only fight followed by an Ultima-only fight, closed by this clear line.
    """
    if state["area"] not in (None, FEARED_BF_AREA):
        return
    fights = st.fights
    if len(fights) < 2:
        return
    first, second = fights[-2], fights[-1]
    if first["bf"] or second["bf"]:
        return
    if first["area_n"] != state["area_n"] or second["area_n"] != state["area_n"]:
        return
    if first["area"] != state["area"] or second["area"] != state["area"]:
        return
    if set(first["enemies"]) != {"Omega"} or set(second["enemies"]) != {"Ultima"}:
        return
    for e in st.events:
        if e.get("f") == second["id"]:
            e["f"] = first["id"]
    first["enemies"].update(second["enemies"])
    first["last_i"] = max(first["last_i"], second["last_i"])
    first["bf"] = FEARED_BF_NAME
    first["closed"] = True
    fights.pop()
    if state["fight"] is second:
        state["fight"] = first


def _finish_fights(st, ev, has_ts):
    ref = st.ref
    out = []
    byid = {f["id"]: f for f in st.fights}
    # events recorded before the first fight of an area belong to that area's first fight
    first_in_area = {}
    for f in st.fights:
        first_in_area.setdefault(f["area_n"], f["id"])
    area_of = []
    cur = -1
    areas_by_line = sorted(st.areas, key=lambda a: a["line"])
    j = 0
    for e in ev:
        while j < len(areas_by_line) and areas_by_line[j]["line"] <= e["n"]:
            cur = areas_by_line[j]["n"]
            j += 1
        area_of.append(cur)
    for e, an in zip(ev, area_of):
        if e["f"] is None and an in first_in_area:
            e["f"] = first_in_area[an]
    for f in st.fights:
        evs = [e for e in ev if e["f"] == f["id"]]
        combat = [e for e in evs if e["k"] in COMBAT_KINDS]
        tss = [e["ts"] for e in combat if e["ts"] is not None]
        art = st.article
        enemies = [k for k, _ in f["enemies"].most_common()]
        if f["bf"]:
            tier = "bf"
        else:
            named = [k for k in enemies if False in art.get(k, set()) and True not in art.get(k, set())]
            tier = "nm" if named else "field"
        kills = sum(1 for e in evs if e["k"] == "defeat")
        pdmg = sum(e["amt"] for e in evs if e["k"] == "dmg")
        edmg = sum(e["amt"] for e in evs if e["k"] == "hit")
        label = f["bf"] or f["area"] or "Zone not recorded in the log"
        ck = pkey(st.char)
        pres = _present(evs, st.char)
        seen_trusts = {dname(n, ref) for n, c in pres.items() if pkey(n) != ck and c >= 1 and _trust_of(n, ref, st.summoned) is not None}
        direct_trusts = {dname(n, ref) for n, c in pres.items() if pkey(n) != ck and c >= MIN_PRESENT}
        out.append({
            "id": f["id"], "area": f["area"], "area_n": f["area_n"], "bf": f["bf"], "label": label, "enemies": enemies, "tier": tier,
            "kills": kills, "party_dmg": pdmg, "enemy_dmg": edmg, "combat_events": len(combat),
            "start_ts": min(tss) if tss else None, "end_ts": max(tss) if tss else None,
            "_seen_trusts": seen_trusts | direct_trusts,
            "_direct_trusts": direct_trusts,
        })
    # Carry active party/trust lineup across consecutive chain kills within the same session/zone
    # (resets on zone/bf change, >10 min gap, or trust swap exceeding 5 active trusts).
    seg_indices = []
    seg_trusts = set()
    prev_key = None
    prev_end = None
    for idx, f in enumerate(out):
        key = (f["area_n"], f["bf"])
        seen = f["_seen_trusts"]
        gap_break = (prev_end is not None and f["start_ts"] is not None and (f["start_ts"] - prev_end) > 600)
        swap_break = bool(seg_trusts and seen and len(seg_trusts | seen) > 5)
        if key != prev_key or gap_break or swap_break:
            for si in seg_indices:
                out[si]["trusts"] = sorted(seg_trusts) if seg_trusts else sorted(out[si]["_direct_trusts"])
            seg_indices = [idx]
            seg_trusts = set(seen)
        else:
            seg_indices.append(idx)
            seg_trusts |= seen
        prev_key = key
        if f["end_ts"] is not None:
            prev_end = f["end_ts"]
    for si in seg_indices:
        out[si]["trusts"] = sorted(seg_trusts) if seg_trusts else sorted(out[si]["_direct_trusts"])
    for f in out:
        f.pop("_seen_trusts", None)
        f.pop("_direct_trusts", None)
        f.pop("area_n", None)
    return out


# ------------------------------------------------------------------ aggregation
def dname(name, ref):
    """Display name: a trust's reference name when the log name is its spell name, the log name itself when the trust is
    printed under a different combat-log name (ArkEV for AAEV), otherwise the name as it is."""
    if not name:
        return name
    if not ref:
        return name
    t = ref["trusts"].get(pkey(name))
    if t:
        return t["name"]
    return name


def _members_of(e):
    k = e["k"]
    if k in ("dmg", "miss", "buff", "enf", "ability", "defeat"):
        return [e.get("a")]
    if k in ("hit", "evade", "ko"):
        return [e.get("v")]
    if k in ("heal", "remove"):
        return [e.get("h")]
    return []


def _median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2.0


def _rnd(x, d=1):
    return None if x is None else round(x, d)


def build_stats(logs, char, ref=None, enc="all", enemy=None):
    """logs: parsed logs (already ordered and filtered by the caller; each may carry 'job'). enc: 'all' | 'area:<name>' | 'bf:<name>' | 'enemy:<name>'.
    Returns the full payload: summary, encounters, fights (for the Q1 picker) and q2..q5. Q1 comes from build_curve()."""
    sel = _select(logs, enc)
    allfights = [f for lg in sel["all"] for f in lg["fights"]]
    out = {"schema": SCHEMA, "char": char, "enc": enc}
    out["logs"] = [{"name": lg["name"], "date": lg["date"], "timestamps": lg["has_ts"]} for lg in logs]
    out["encounters"] = sel["encounters"]
    fl = sel["fights"]                     # [(log, fight)]
    evs = sel["events"]                    # [(log, event, fight)]
    out["summary"] = _summary(fl, evs, ref, logs)
    out["fights"] = [_fight_row(lg, f, i) for i, (lg, f) in enumerate(fl)]
    out["q2"] = _q2(fl, evs, char, ref, enemy=enemy)
    out["q3"] = _q3(fl, evs, char, ref)
    out["q4"] = _q4(fl, evs, char, ref)
    out["q5"] = _q5(fl, evs, ref)
    return out


def _fid(li, f):
    return "%d.%d" % (li, f["id"])


def _select(logs, enc):
    kind, _, val = (enc or "all").partition(":")
    encounters = {}
    for li, lg in enumerate(logs):
        for f in lg["fights"]:
            if f["combat_events"] < 1:
                continue
            keys = [("bf", f["bf"])] if f["bf"] else [("area", f["area"] or "")]
            for en in f["enemies"]:
                keys.append(("enemy", en))
            for k in keys:
                d = encounters.setdefault(k, {"fights": 0, "kills": 0, "tiers": collections.Counter(), "enemies": collections.Counter()})
                d["fights"] += 1
                d["kills"] += f["kills"]
                d["tiers"][f["tier"]] += 1
                for en in f["enemies"]:
                    d["enemies"][en] += 1
    encl = []
    for (k, v), d in encounters.items():
        label = v if v else "Zone not recorded in the log"
        if k == "enemy":
            tier = d["tiers"].most_common(1)[0][0]
            label = v
        encl.append({"key": "%s:%s" % (k, v), "kind": k, "label": label, "fights": d["fights"], "kills": d["kills"],
                     "enemies": [e for e, _ in d["enemies"].most_common(6)], "tier": d["tiers"].most_common(1)[0][0]})
    order = {"bf": 0, "area": 1, "enemy": 2}
    encl.sort(key=lambda x: (order[x["kind"]], -x["fights"], x["label"].lower()))
    fl, evs = [], []
    for li, lg in enumerate(logs):
        by = collections.defaultdict(list)
        for e in lg["events"]:
            by[e["f"]].append(e)
        for f in lg["fights"]:
            if f["combat_events"] < 1:
                continue
            ok = True
            if kind == "bf":
                ok = f["bf"] == val
            elif kind == "area":
                ok = (not f["bf"]) and (f["area"] or "") == val
            elif kind == "enemy":
                ok = val in f["enemies"]
            if not ok:
                continue
            f = dict(f)
            f["uid"] = _fid(li, f)
            f["li"] = li
            fl.append((lg, f))
            for e in by.get(f["id"], []):
                evs.append((lg, e, f))
    return {"all": logs, "encounters": encl, "fights": fl, "events": evs}


def _fight_row(lg, f, i):
    dur = (f["end_ts"] - f["start_ts"]) if (f["start_ts"] is not None and f["end_ts"] is not None) else None
    return {"id": f["uid"], "n": i + 1, "label": f["label"], "enemies": f["enemies"][:4], "tier": f["tier"], "kills": f["kills"],
            "party_dmg": f["party_dmg"], "enemy_dmg": f["enemy_dmg"], "events": f["combat_events"], "seconds": dur,
            "clock": f["start_ts"] % 86400 if f["start_ts"] is not None else None, "date": lg["date"]}


def _summary(fl, evs, ref, logs):
    pd = sum(e["amt"] for lg, e, f in evs if e["k"] == "dmg")
    ed = sum(e["amt"] for lg, e, f in evs if e["k"] == "hit")
    kills = sum(1 for lg, e, f in evs if e["k"] == "defeat")
    enemies = collections.Counter()
    for lg, f in fl:
        for en in f["enemies"]:
            enemies[en] += 1
    return {"fights": len(fl), "kills": kills, "party_damage": pd, "enemy_damage": ed,
            "enemies": [{"name": k, "fights": v} for k, v in enemies.most_common(12)],
            "timestamps": bool(logs) and all(lg["has_ts"] for lg in logs),
            "dates": sorted({lg["date"] for lg in logs if lg["date"]})}


# ---------------- Q1: intensity curve
_TIME_STEPS = [1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 90, 120, 180, 300, 600]
_EVENT_STEPS = [5, 10, 15, 20, 25, 40, 50, 75, 100, 150, 200, 300, 500, 1000]
_SKIP_POS = {"start", "interrupt"}


def build_curve(logs, char, ref=None, enc="all", fight=None):
    """Q1: Party damage vs enemy damage over time (real clock if every selected log has timestamps) or over battle events."""
    sel = _select(logs, enc)
    evs = sel["events"]
    fights = {f["uid"]: f for lg, f in sel["fights"]}
    if fight and fight != "all":
        evs = [t for t in evs if t[2]["uid"] == fight]
        if not evs:
            return {"schema": SCHEMA, "empty": True, "mode": "events", "buckets": []}
    seq = [t for t in evs if t[1]["k"] not in _SKIP_POS]
    use_ts = bool(seq) and all(t[0]["has_ts"] for t in seq) and all(t[1]["ts"] is not None for t in seq)
    pos = []
    breaks = []
    if use_ts:
        p, prev = 0, None
        for n, (lg, e, f) in enumerate(seq):
            if prev is not None:
                same = prev[0] is lg and prev[2]["uid"] == f["uid"]
                d = e["ts"] - prev[1]["ts"]
                if same and 0 <= d <= GAP_SECONDS:
                    p += d
                else:
                    p += 1
                    breaks.append(p)
            pos.append(p)
            prev = (lg, e, f)
        span = pos[-1] + 1 if pos else 1
        step = next((s for s in _TIME_STEPS if span / s <= 90), _TIME_STEPS[-1])
    else:
        pos = list(range(len(seq)))
        span = len(seq)
        step = next((s for s in _EVENT_STEPS if span / s <= 80), _EVENT_STEPS[-1])
        prev_f = None
        for n, (lg, e, f) in enumerate(seq):
            if prev_f is not None and f["uid"] != prev_f:
                breaks.append(n)
            prev_f = f["uid"]
    nb = (pos[-1] // step + 1) if pos else 0
    B = [{"party": 0, "enemy": 0, "ws": 0, "sc": 0, "mb": 0, "hits": [], "n": 0, "clock": None, "sc_names": [], "top_party": None, "top_enemy": None} for _ in range(nb)]
    for (lg, e, f), p in zip(seq, pos):
        b = B[p // step]
        b["n"] += 1
        if use_ts and b["clock"] is None:
            b["clock"] = e["ts"] % 86400
        k = e["k"]
        if k == "dmg":
            b["party"] += e["amt"]
            sub = e["sub"]
            if sub == "ws" and not e.get("cont"):
                b["ws"] += 1
            elif sub == "sc":
                b["sc"] += 1
                b["sc_names"].append(e.get("nm"))
            if e.get("mb"):
                b["mb"] += 1
            if not b["top_party"] or e["amt"] > b["top_party"][0]:
                b["top_party"] = [e["amt"], dname(e.get("a"), ref) or "party", e.get("nm") or sub, e["e"]]
        elif k == "hit":
            b["enemy"] += e["amt"]
            if not b["top_enemy"] or e["amt"] > b["top_enemy"][0]:
                b["top_enemy"] = [e["amt"], e.get("src") or "enemy", e.get("nm") or e["sub"], dname(e["v"], ref)]
    for b in B:
        b.pop("hits", None)
    # danger spikes: enemy damage buckets well above the usual
    ev_vals = [b["enemy"] for b in B if b["enemy"] > 0]
    spikes = []
    if len(ev_vals) >= 3:
        mean = sum(ev_vals) / len(ev_vals)
        sd = (sum((x - mean) ** 2 for x in ev_vals) / len(ev_vals)) ** 0.5
        thr = max(mean + 1.5 * sd, 2 * mean)
        cand = [i for i, b in enumerate(B) if b["enemy"] >= thr]
        cand.sort(key=lambda i: -B[i]["enemy"])
        spikes = sorted(cand[:3])
    # in-sync windows: weapon skills, skillchains and magic bursts landing together
    sync = [i for i, b in enumerate(B) if b["ws"] + 2 * b["sc"] + 2 * b["mb"] >= 4]
    windows = []
    for i in sync:
        if windows and i - windows[-1][1] <= 1:
            windows[-1][1] = i
        else:
            windows.append([i, i])
    win_out = []
    for a, z in windows:
        part = B[a:z + 1]
        win_out.append({"from": a, "to": z, "ws": sum(b["ws"] for b in part), "sc": sum(b["sc"] for b in part), "mb": sum(b["mb"] for b in part),
                        "sc_names": sorted({n for b in part for n in b["sc_names"] if n}), "party": sum(b["party"] for b in part)})
    win_out.sort(key=lambda w: -w["party"])
    sync_total = len(win_out)
    win_out = sorted(win_out[:8], key=lambda w: w["from"]) if len(win_out) > 8 else win_out
    win_out.sort(key=lambda w: -w["party"])
    peak_p = max(range(nb), key=lambda i: B[i]["party"]) if nb else None
    peak_e = max(range(nb), key=lambda i: B[i]["enemy"]) if nb and any(b["enemy"] for b in B) else None
    for b in B:
        b["sc_names"] = sorted({n for n in b["sc_names"] if n})
    label = "All selected fights"
    if fight and fight != "all" and fight in fights:
        f = fights[fight]
        label = "%s - %s" % (f["label"], ", ".join(f["enemies"][:3]))
    return {"schema": SCHEMA, "empty": nb == 0, "mode": "time" if use_ts else "events", "step": step, "unit": "s" if use_ts else "events",
            "sync_total": sync_total, "buckets": B, "breaks": sorted({b // step for b in breaks if b // step < nb and b // step > 0}), "spikes": spikes, "sync": win_out,
            "peak_party": peak_p, "peak_enemy": peak_e, "label": label, "fight": fight or "all",
            "fights": len({t[2]["uid"] for t in evs}), "party_total": sum(b["party"] for b in B), "enemy_total": sum(b["enemy"] for b in B)}


# ---------------- Q1 (v1.2.0): Per-mob synced fight timeline
_DOT_SPELLS = {
    "dia": "Dia", "dia ii": "Dia", "dia iii": "Dia", "diaga": "Dia", "diaga ii": "Dia",
    "bio": "Bio", "bio ii": "Bio", "bio iii": "Bio",
    "poison": "Poison", "poison ii": "Poison", "poisonga": "Poison",
    "burn": "Burn", "choke": "Choke", "shock": "Shock",
    "drown": "Drown", "rasp": "Rasp", "frost": "Frost",
    "kaustra": "Helix",
}
_HELIX_RE = re.compile(r"^(?:geo|hydro|anemo|pyro|cryo|iono|nocto|lumino)helix(?:\s+ii)?$", re.I)
_REQUIEM_RE = re.compile(r"^foe requiem(?:\s+[ivx]+)?$", re.I)
_DOT_WEAR_RE = re.compile(
    r"^(?:\[\d{2}:\d{2}:\d{2}\]\s*)?(?:.*?\x07)?(?:The\s+)?(.+?)'s\s+"
    r"(Dia|Bio|Poison|Burn|Choke|Shock|Drown|Rasp|Frost|Helix|(?:Geo|Hydro|Anemo|Pyro|Cryo|Iono|Nocto|Lumino)helix|Requiem)"
    r"\s+effect\s+(?:wears off|disappears)!?\.?$",
    re.I,
)
_DOT_NO_POISON_RE = re.compile(
    r"^(?:\[\d{2}:\d{2}:\d{2}\]\s*)?(?:The\s+)?(.+?)\s+is no longer poisoned\.?$",
    re.I,
)
_DOT_IS_POISONED_RE = re.compile(
    r"(?:Magic Burst!\s+)?(?:The\s+)?(.+?)\s+is poisoned\.?$",
    re.I,
)
_DOT_RECEIVES_RE = re.compile(
    r"(?:Magic Burst!\s+)?(?:The\s+)?(.+?)\s+receives the effect of\s+([A-Za-z0-9' \-]+?)\.?$",
    re.I,
)
_ISO_HMS_RE = re.compile(r"(\d{2}):(\d{2}):(\d{2})$")


def clean_target_name(raw):
    """Strip result arrow, leading 'Magic Burst! ', and leading 'The '."""
    s = (raw or "").strip()
    if s.startswith(RESULT_ARROW):
        s = s[len(RESULT_ARROW):].lstrip()
    if s.lower().startswith("magic burst! "):
        s = s[13:].lstrip()
    return THE_RE.sub("", s).strip()


def _dot_family(spell):
    if not spell:
        return None
    low = spell.strip().lower()
    if low in _DOT_SPELLS:
        return _DOT_SPELLS[low]
    if _HELIX_RE.match(low):
        return "Helix"
    if _REQUIEM_RE.match(low):
        return "Requiem"
    return None


def _adaptive_timeline_step(max_dur):
    """Choose readable time bin width (seconds) based on max fight duration."""
    if max_dur <= 120:
        return 5
    if max_dur <= 300:
        return 15
    if max_dur <= 600:
        return 20
    return 30


def _hms_to_rel_sec(event_ts, t0):
    """Convert ISO event_ts ('YYYY-MM-DDTHH:MM:SS') to elapsed seconds from fight t0 (handling midnight wrap)."""
    if not event_ts or t0 is None:
        return None
    m = _ISO_HMS_RE.search(event_ts)
    if not m:
        return None
    sec = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
    base_day = (t0 // 86400) * 86400
    cand = base_day + sec
    if cand + 43200 < t0:
        cand += 86400
    elif cand - 43200 > t0:
        cand -= 86400
    return cand - t0


def _event_matches_enemy(e, enemy_key):
    for field in ("e", "src", "t"):
        v = e.get(field)
        if v and clean_target_name(v).lower() == enemy_key:
            return True
    return False


def _extract_dot_intervals(mob_name, mob_key, fight_meta, log_events_file, mob_evs):
    """Derive DoT active intervals [(start_rel, end_rel)] per DoT family for one fight of mob_name.
    Uses observed cast/inflict -> wear-off/disappears/defeat/fight-end events only (never fabricates ticks)."""
    t0 = fight_meta["t0"]
    dur = fight_meta["dur"]
    min_n = fight_meta["min_n"]
    max_n = fight_meta["max_n"]
    open_dots = {}   # family -> start_rel
    intervals = collections.defaultdict(list)
    tiers = collections.defaultdict(set)
    casts = collections.Counter()

    def _start(fam, rel, tier_name=None):
        if rel is None:
            return
        rel = max(0, min(dur, rel))
        if tier_name:
            tiers[fam].add(tier_name)
        casts[fam] += 1
        if fam not in open_dots:
            open_dots[fam] = rel

    def _close(fam, rel):
        if fam in open_dots:
            s = open_dots.pop(fam)
            e = max(s, min(dur, rel if rel is not None else dur))
            intervals[fam].append((s, e))

    def _close_all(rel):
        for fam in list(open_dots.keys()):
            _close(fam, rel)

    if log_events_file:
        for row in log_events_file:
            ln = row["line_no"]
            if ln < min_n or ln > max_n:
                continue
            rel = _hms_to_rel_sec(row.get("event_ts"), t0)
            if rel is None:
                continue
            rt = row.get("raw_text") or ""
            et = row.get("event_type") or ""
            sp = row.get("ability_or_spell") or ""
            tgt = clean_target_name(row.get("target") or "")
            tgt_low = tgt.lower()

            # Defeat closes all open DoTs on this mob
            if et == "defeat" and tgt_low == mob_key:
                _close_all(rel)
                continue

            # Explicit wear-off / disappears / no longer poisoned on this mob
            mw = _DOT_WEAR_RE.match(rt)
            if mw:
                who = clean_target_name(mw.group(1)).lower()
                fam = _dot_family(mw.group(2)) or (mw.group(2).capitalize() if mw.group(2).lower() == "helix" else None)
                if who == mob_key and fam:
                    _close(fam, rel)
                continue
            mnp = _DOT_NO_POISON_RE.match(rt)
            if mnp:
                who = clean_target_name(mnp.group(1)).lower()
                if who == mob_key:
                    _close("Poison", rel)
                continue

            # Tracked DoT spell cast / infliction on this mob
            fam = _dot_family(sp)
            if fam:
                if "resists the spell" in rt.lower() or "has no effect" in rt.lower():
                    continue
                if tgt_low == mob_key:
                    _start(fam, rel, sp)
                    continue
                # Fallback check on raw_text result segment if target was None
                if "\x07" in rt:
                    seg_b = rt.split("\x07", 1)[1].strip()
                    mp = _DOT_IS_POISONED_RE.search(seg_b)
                    if mp and clean_target_name(mp.group(1)).lower() == mob_key and fam == "Poison":
                        _start("Poison", rel, sp)
                        continue
                    mr = _DOT_RECEIVES_RE.search(seg_b)
                    if mr and clean_target_name(mr.group(1)).lower() == mob_key:
                        _start(fam, rel, sp)
                        continue
    else:
        # Fallback when build_timeline is called directly from parse_log without SQLite log_events
        for e in mob_evs:
            ts = e.get("ts")
            if ts is None:
                continue
            rel = max(0, min(dur, ts - t0))
            k = e.get("k")
            if k == "defeat" and clean_target_name(e.get("e") or "").lower() == mob_key:
                _close_all(rel)
            elif k == "dmg" and e.get("sub") == "dot":
                fam = _dot_family(e.get("nm"))
                if fam:
                    _start(fam, rel, e.get("nm"))
            elif k == "enf" and e.get("res") == "land":
                fam = _dot_family(e.get("nm"))
                if fam:
                    _start(fam, rel, e.get("nm"))

    # Any DoT still active at end of fight closes at dur
    _close_all(dur)
    return intervals, tiers, casts


def build_timeline(logs, char, ref=None, enemy=None, min_dur=0, log_events_by_file=None, enc="all"):
    """Q1 (v1.2.0): Per-mob synced fight timeline (t = 0:00), averaged by active_fights(t),
    with 4 party damage layers + enemy damage, Magic Burst & Skillchain markers, and aligned DoT uptime strip."""
    sel = _select(logs, enc)
    by_fight = _by_fight(sel["events"])
    min_dur = max(0, int(min_dur or 0))
    log_events_by_file = log_events_by_file or {}

    # Catalog all enemies across selected fights
    catalog = {}  # lower_name -> {"name": display, "total": 0, "timed": [], "skipped": 0}
    for lg, f in sel["fights"]:
        f_evs = by_fight.get(f["uid"], [])
        seen_in_fight = set()
        for raw_e in (f.get("enemies") or []):
            ename = clean_target_name(raw_e)
            if not ename:
                continue
            ekey = ename.lower()
            if ekey in seen_in_fight:
                continue
            seen_in_fight.add(ekey)
            rec = catalog.get(ekey)
            if rec is None:
                rec = {"name": ename, "total": 0, "timed": [], "skipped": 0}
                catalog[ekey] = rec
            rec["total"] += 1
            mob_evs = [e for e in f_evs if _event_matches_enemy(e, ekey)]
            has_valid_ts = bool(lg.get("has_ts")) and f.get("start_ts") is not None and f.get("end_ts") is not None
            combat_ts = [e["ts"] for e in mob_evs if e.get("ts") is not None and e.get("k") in ("dmg", "hit", "defeat", "enf", "ability", "miss", "evade")]
            if not combat_ts:
                combat_ts = [e["ts"] for e in mob_evs if e.get("ts") is not None]
            if not has_valid_ts or not combat_ts:
                rec["skipped"] += 1
                continue
            t0 = min(combat_ts)
            t1 = max(combat_ts)
            dur = max(0, int(t1 - t0))
            line_nos = [e["n"] for e in mob_evs if isinstance(e.get("n"), int)]
            rec["timed"].append({
                "uid": f["uid"],
                "source_file": lg["name"],
                "t0": t0,
                "t1": t1,
                "dur": dur,
                "min_n": min(line_nos) if line_nos else 0,
                "max_n": max(line_nos) if line_nos else 0,
                "evs": mob_evs,
            })

    enemies_out = sorted(
        [
            {
                "name": rec["name"],
                "total_fights": rec["total"],
                "timed_fights": len(rec["timed"]),
                "skipped_null_ts": rec["skipped"],
                "min_dur": min((x["dur"] for x in rec["timed"]), default=None),
                "max_dur": max((x["dur"] for x in rec["timed"]), default=None),
            }
            for rec in catalog.values()
        ],
        key=lambda x: (-x["timed_fights"], -x["total_fights"], x["name"].lower()),
    )

    if not enemies_out:
        return {
            "schema": SCHEMA,
            "empty": True,
            "reason": "no_fights",
            "enemy": None,
            "enemies": [],
            "min_dur_filter": min_dur,
            "summary": None,
            "step": 5,
            "buckets": [],
            "dots": [],
            "markers": {"mb_count": 0, "mb_avg": 0, "sc_count": 0, "sc_avg": 0},
        }

    # Select requested enemy or default to most-fought enemy with valid timestamps
    chosen_rec = None
    if enemy:
        chosen_rec = catalog.get(clean_target_name(enemy).lower())
    if chosen_rec is None:
        chosen_rec = catalog[enemies_out[0]["name"].lower()]

    timed_all = chosen_rec["timed"]
    included = [x for x in timed_all if x["dur"] >= min_dur]
    excluded_short = len(timed_all) - len(included)

    if not included:
        reason = "no_timestamps" if not timed_all else "filtered_out"
        return {
            "schema": SCHEMA,
            "empty": True,
            "reason": reason,
            "enemy": chosen_rec["name"],
            "enemies": enemies_out,
            "min_dur_filter": min_dur,
            "summary": {
                "total_fights": chosen_rec["total"],
                "timed_fights": len(timed_all),
                "skipped_null_ts": chosen_rec["skipped"],
                "excluded_short": excluded_short,
                "included_fights": 0,
                "min_dur": min((x["dur"] for x in timed_all), default=None),
                "max_dur": max((x["dur"] for x in timed_all), default=None),
                "avg_dur": _rnd(sum(x["dur"] for x in timed_all) / len(timed_all), 1) if timed_all else None,
                "median_dur": _rnd(_median([x["dur"] for x in timed_all]), 1) if timed_all else None,
            },
            "step": 5,
            "buckets": [],
            "dots": [],
            "markers": {"mb_count": 0, "mb_avg": 0, "sc_count": 0, "sc_avg": 0},
        }

    durs = [x["dur"] for x in included]
    max_dur = max(durs)
    step = _adaptive_timeline_step(max_dur)
    nb = (max_dur // step) + 1

    bins = []
    for bi in range(nb):
        t_start = bi * step
        t_end = (bi + 1) * step
        act = sum(1 for x in included if x["dur"] >= t_start)
        bins.append({
            "t_start": t_start,
            "t_end": t_end,
            "active_fights": act,
            "raw_physical": 0,
            "raw_magical": 0,
            "raw_addl": 0,
            "raw_sc": 0,
            "raw_enemy": 0,
            "mb": [],
            "sc": [],
        })

    ekey = chosen_rec["name"].lower()
    all_mb_vals = []
    all_sc_vals = []
    total_mb = 0
    total_sc = 0

    # Per-fight DoT intervals
    fight_dots = []  # list of (fight_dur, intervals_dict)
    dot_tiers = collections.defaultdict(set)
    dot_casts = collections.Counter()

    for fm in included:
        t0 = fm["t0"]
        seen_mb_lines = set()
        for e in fm["evs"]:
            ts = e.get("ts")
            if ts is None:
                continue
            rel = max(0, int(ts - t0))
            bi = min(nb - 1, rel // step)
            b = bins[bi]
            k = e.get("k")
            if k == "dmg":
                amt = int(e.get("amt") or 0)
                sub = e.get("sub") or ""
                if sub == "sc":
                    b["raw_sc"] += amt
                    total_sc += 1
                    all_sc_vals.append(amt)
                    b["sc"].append({
                        "actor": dname(e.get("a"), ref) or "Party",
                        "ability": e.get("nm") or "Skillchain",
                        "value": amt,
                        "t": rel,
                    })
                elif sub == "addl":
                    b["raw_addl"] += amt
                elif sub in ("nuke", "dot", "spikes"):
                    b["raw_magical"] += amt
                else:
                    b["raw_physical"] += amt
                if e.get("mb"):
                    seen_mb_lines.add(e.get("n"))
                    total_mb += 1
                    if amt > 0:
                        all_mb_vals.append(amt)
                    b["mb"].append({
                        "actor": dname(e.get("a"), ref) or "Party",
                        "ability": e.get("nm") or "Magic Burst",
                        "value": amt,
                        "t": rel,
                    })
            elif k == "hit":
                b["raw_enemy"] += int(e.get("amt") or 0)

        # Also check log_events for any Magic Burst enfeeble lines (e.g. Flash / Poison II MB) in this fight
        sf_rows = log_events_by_file.get(fm["source_file"])
        if sf_rows:
            for row in sf_rows:
                ln = row["line_no"]
                if ln < fm["min_n"] or ln > fm["max_n"] or ln in seen_mb_lines:
                    continue
                if "magic burst!" in (row.get("raw_text") or "").lower():
                    tgt = clean_target_name(row.get("target") or "").lower()
                    if tgt == ekey:
                        rel = _hms_to_rel_sec(row.get("event_ts"), t0)
                        if rel is not None and 0 <= rel <= fm["dur"] + step:
                            bi = min(nb - 1, max(0, rel) // step)
                            val = int(row.get("value") or 0)
                            total_mb += 1
                            if val > 0:
                                all_mb_vals.append(val)
                            bins[bi]["mb"].append({
                                "actor": dname(row.get("actor"), ref) or "Party",
                                "ability": row.get("ability_or_spell") or "Magic Burst",
                                "value": val,
                                "t": max(0, rel),
                                "kind": "enfeeble" if val == 0 else "damage",
                            })

        ivs, tiers, casts = _extract_dot_intervals(chosen_rec["name"], ekey, fm, sf_rows, fm["evs"])
        fight_dots.append((fm["dur"], ivs))
        for fam, tset in tiers.items():
            dot_tiers[fam].update(tset)
        for fam, cnt in casts.items():
            dot_casts[fam] += cnt

    # Finalize bin averages by active_fights(t)
    buckets_out = []
    for b in bins:
        act = max(1, b["active_fights"])
        raw_party = b["raw_physical"] + b["raw_magical"] + b["raw_addl"] + b["raw_sc"]
        mb_vals = [x["value"] for x in b["mb"] if x["value"] > 0]
        sc_vals = [x["value"] for x in b["sc"] if x["value"] > 0]
        buckets_out.append({
            "t_start": b["t_start"],
            "t_end": b["t_end"],
            "active_fights": b["active_fights"],
            "physical": _rnd(b["raw_physical"] / act, 1),
            "magical": _rnd(b["raw_magical"] / act, 1),
            "addl": _rnd(b["raw_addl"] / act, 1),
            "sc": _rnd(b["raw_sc"] / act, 1),
            "party_total": _rnd(raw_party / act, 1),
            "enemy": _rnd(b["raw_enemy"] / act, 1),
            "raw": {
                "physical": b["raw_physical"],
                "magical": b["raw_magical"],
                "addl": b["raw_addl"],
                "sc": b["raw_sc"],
                "party_total": raw_party,
                "enemy": b["raw_enemy"],
            },
            "mb": b["mb"],
            "mb_count": len(b["mb"]),
            "mb_avg": _rnd(sum(mb_vals) / len(mb_vals), 1) if mb_vals else 0,
            "sc_events": b["sc"],
            "sc_count": len(b["sc"]),
            "sc_avg": _rnd(sum(sc_vals) / len(sc_vals), 1) if sc_vals else 0,
        })

    # Finalize aligned DoT uptime strip
    dots_out = []
    for fam in sorted(dot_casts.keys(), key=lambda f: (-dot_casts[f], f)):
        pcts = []
        active_counts = []
        for bi, b in enumerate(bins):
            t_start = b["t_start"]
            t_end = b["t_end"]
            act = max(1, b["active_fights"])
            up = 0
            for fdur, ivs in fight_dots:
                if fdur < t_start:
                    continue
                if any(s < t_end and e >= t_start for s, e in ivs.get(fam, [])):
                    up += 1
            active_counts.append(up)
            pcts.append(_rnd(100.0 * up / act, 1))
        avg_uptime = _rnd(sum(pcts) / len(pcts), 1) if pcts else 0.0
        dots_out.append({
            "family": fam,
            "tiers": sorted(dot_tiers[fam]),
            "casts": dot_casts[fam],
            "avg_uptime_pct": avg_uptime,
            "bins": pcts,
            "active_counts": active_counts,
        })

    return {
        "schema": SCHEMA,
        "empty": False,
        "reason": None,
        "enemy": chosen_rec["name"],
        "enemies": enemies_out,
        "min_dur_filter": min_dur,
        "step": step,
        "summary": {
            "total_fights": chosen_rec["total"],
            "timed_fights": len(timed_all),
            "skipped_null_ts": chosen_rec["skipped"],
            "excluded_short": excluded_short,
            "included_fights": len(included),
            "min_dur": min(durs),
            "max_dur": max_dur,
            "avg_dur": _rnd(sum(durs) / len(durs), 1),
            "median_dur": _rnd(_median(durs), 1),
            "party_total_raw": sum(b["raw"]["party_total"] for b in buckets_out),
            "enemy_total_raw": sum(b["raw"]["enemy"] for b in buckets_out),
        },
        "buckets": buckets_out,
        "dots": dots_out,
        "markers": {
            "mb_count": total_mb,
            "mb_avg": _rnd(sum(all_mb_vals) / len(all_mb_vals), 1) if all_mb_vals else 0,
            "sc_count": total_sc,
            "sc_avg": _rnd(sum(all_sc_vals) / len(all_sc_vals), 1) if all_sc_vals else 0,
        },
        "q2": _q2(sel["fights"], sel["events"], char, ref, enemy=chosen_rec["name"]),
    }


# ---------------- shared helpers for Q2-Q5
def _job_of(name, lg, f, char, ref):
    """The character: the job on that fight (job_history.json at the fight's time, else status.json). A trust: ref/trusts.json by name.
    Anyone else: unknown, never guessed."""
    if pkey(name) == pkey(char):
        return f.get("job") if "job" in f else lg.get("job")
    t = _trust_of(name, ref, lg.get("summoned") if lg else None)
    return t["job"] if t else None


def _lineup_char_job(rr):
    """The character's job across the fights of one lineup: the one used in most of them (ties: the earlier fight)."""
    seen = collections.Counter()
    order = []
    for r in rr:
        j = r["f"].get("job") if "job" in r["f"] else r["lg"].get("job")
        if j:
            if j not in seen:
                order.append(j)
            seen[j] += 1
    return max(order, key=lambda j: (seen[j], -order.index(j))) if order else None


def _char_jobs(fl):
    """Distinct jobs the character played in these fights, in time order."""
    out = []
    for lg, f in fl:
        j = f.get("job") if "job" in f else lg.get("job")
        if j and j not in out:
            out.append(j)
    return out


def _present(evs_f, char):
    """Party members with at least MIN_PRESENT events in a fight (the character is always present)."""
    c = collections.Counter()
    for e in evs_f:
        for m in _members_of(e):
            if m:
                c[m] += 1
    return c


def _by_fight(evs):
    d = collections.defaultdict(list)
    for lg, e, f in evs:
        d[f["uid"]].append(e)
    return d


def _member_stats(events, ref):
    """Contribution of each party member over a list of events."""
    M = collections.defaultdict(lambda: collections.Counter())
    for e in events:
        k = e["k"]
        if k == "dmg" and e.get("a"):
            m = M[e["a"]]
            m["dmg"] += e["amt"]
            if e["sub"] == "ws" and not e.get("cont"):
                m["ws"] += 1
            if e["sub"] == "sc":
                m["sc"] += 1
            if e.get("mb"):
                m["mb"] += 1
        elif k == "hit":
            m = M[e["v"]]
            m["taken"] += e["amt"]
            if e["sub"] in ("melee", "crit", "counter"):
                m["melee_hits"] += 1
        elif k == "evade":
            M[e["v"]]["avoided"] += 1
        elif k == "heal" and e.get("res") == "HP":
            M[e["h"]]["healed"] += e["amt"]
            if not e.get("cont"):
                M[e["h"]]["heal_casts"] += 1
        elif k in ("buff", "enf"):
            M[e["a"]]["support"] += 1
        elif k == "remove":
            M[e["h"]]["removals"] += 1
        elif k == "ability" and e.get("nm") in ("Provoke", "Flash", "Flashbulb", "Foil"):
            M[e["a"]]["hate"] += 1
    return M


# ---------------- Q2: lineup results (v1.4.0: per-enemy, timestamped-only when available, descriptive)
def _build_lineup_entry(key, rr, ck, char, ref):
    allev = [e for r in rr for e in r["events"]]
    M = _member_stats(allev, ref)
    tot_dmg = sum(m["dmg"] for m in M.values())
    members = []
    for name, m in sorted(M.items(), key=lambda kv: -kv[1]["dmg"]):
        is_char = pkey(name) == ck
        if not is_char and dname(name, ref) not in key:
            continue
        faced = m["melee_hits"] + m["avoided"]
        tref = _trust_of(name, ref, rr[0]["lg"].get("summoned"))
        members.append({
            "name": dname(name, ref), "is_char": is_char,
            "job": _lineup_char_job(rr) if is_char else _job_of(name, rr[0]["lg"], rr[0]["f"], char, ref),
            "ref_role": tref["role"] if tref else None, "leads": [], "dmg": m["dmg"],
            "dmg_pct": _rnd(100.0 * m["dmg"] / tot_dmg) if tot_dmg else 0,
            "taken": m["taken"], "avoided": m["avoided"], "faced": faced,
            "healed": m["healed"], "heal_casts": m["heal_casts"], "support": m["support"],
            "ws": m["ws"], "sc": m["sc"], "mb": m["mb"], "removals": m["removals"],
        })
    if len(members) >= 2:
        for fld, text in (
            ("dmg", "most damage"),
            ("taken", "drew the most damage"),
            ("healed", "most healing"),
            ("support", "most buffs and debuffs"),
            ("ws", "most weapon skills"),
        ):
            top = max(members, key=lambda x: x[fld])
            if top[fld] > 0 and sum(1 for x in members if x[fld] == top[fld]) == 1:
                top["leads"].append(text)
    paces = [r["pace"] for r in rr if r["pace"] is not None]
    secs = [r["secs"] for r in rr if r["secs"] is not None]
    nk = sum(r["kills"] for r in rr)
    deaths = sum(r["deaths"] for r in rr)
    return {
        "trusts": list(key),
        "fights": len(rr),
        "kills": nk,
        "pace": _rnd(sum(paces) / len(paces)) if paces else None,
        "secs_per_kill": _rnd(sum(secs) / len(secs)) if secs else None,
        "median_secs_per_kill": _rnd(_median(secs)) if secs else None,
        "taken_per_kill": _rnd(sum(r["taken"] for r in rr) / max(nk, 1), 0),
        "dmg_per_kill": _rnd(sum(r["f"]["party_dmg"] for r in rr) / max(nk, 1), 0),
        "deaths": deaths,
        "enemies": [e for e, _ in collections.Counter(en for r in rr for en in r["f"]["enemies"]).most_common(4)],
        "members": members,
    }


def _q2(fl, evs, char, ref, enemy=None):
    byf = _by_fight(evs)
    ck = pkey(char)
    enemy_key = clean_target_name(enemy).lower() if enemy else None
    enemy_label = None

    filtered_fl = []
    for lg, f in fl:
        if enemy_key:
            matched = None
            for en in f.get("enemies") or []:
                if clean_target_name(en).lower() == enemy_key:
                    matched = en
                    break
            if not matched:
                continue
            if enemy_label is None:
                enemy_label = matched
        filtered_fl.append((lg, f))

    if enemy_key and enemy_label is None:
        enemy_label = enemy

    all_rows = []
    for lg, f in filtered_fl:
        evf = byf.get(f["uid"], [])
        if isinstance(f.get("trusts"), list):
            trusts = sorted(set(f["trusts"]))
        else:
            pres = _present(evf, char)
            trusts = sorted({dname(n, ref) for n, c in pres.items() if pkey(n) != ck and c >= MIN_PRESENT})
        kills = max(f["kills"], 0)
        if not kills:
            continue
        taken = f["enemy_dmg"]
        dur = (f["end_ts"] - f["start_ts"]) if (f["start_ts"] is not None and f["end_ts"] is not None) else None
        deaths = sum(1 for e in evf if e.get("k") == "ko")
        all_rows.append({
            "f": f, "lg": lg, "trusts": trusts, "kills": kills,
            "pace": f["combat_events"] / max(kills, 1),
            "secs": (dur / max(kills, 1)) if dur is not None else None,
            "taken": taken, "deaths": deaths, "events": evf,
        })

    timed_rows = [r for r in all_rows if r["secs"] is not None]
    untimed_rows = [r for r in all_rows if r["secs"] is None]
    # v1.4.0: use timestamped fights whenever at least one fight has timestamps;
    # only fall back to battle events per kill if zero fights have timestamps.
    if timed_rows:
        use_time = True
        rows = timed_rows
        skipped_no_ts = len(untimed_rows)
    else:
        use_time = False
        rows = all_rows
        skipped_no_ts = 0

    sort_key = (
        (lambda x: (x["median_secs_per_kill"] if x["median_secs_per_kill"] is not None else 1e9, -x["fights"], x["taken_per_kill"]))
        if use_time
        else (lambda x: (x["pace"] if x["pace"] is not None else 1e9, -x["fights"], x["taken_per_kill"]))
    )

    tiers = []
    for tier in TIER_ORDER:
        tr = [r for r in rows if r["f"]["tier"] == tier]
        if not tr:
            continue
        lin = collections.defaultdict(list)
        for r in tr:
            lin[tuple(r["trusts"])].append(r)
        lineups = [_build_lineup_entry(key, rr, ck, char, ref) for key, rr in lin.items()]
        lineups.sort(key=sort_key)
        # per-enemy comparison (same enemy, at least two different lineups)
        by_enemy = []
        for en in [e for e, _ in collections.Counter(en for r in tr for en in r["f"]["enemies"][:1]).most_common(8)]:
            er = [r for r in tr if r["f"]["enemies"][:1] == [en]]
            g = collections.defaultdict(list)
            for r in er:
                g[tuple(r["trusts"])].append(r)
            if len(g) < 2:
                continue
            L = []
            for key, rr in g.items():
                paces = [r["pace"] for r in rr if r["pace"] is not None]
                secs = [r["secs"] for r in rr if r["secs"] is not None]
                L.append({
                    "trusts": list(key), "fights": len(rr),
                    "pace": _rnd(sum(paces) / len(paces)) if paces else None,
                    "secs_per_kill": _rnd(sum(secs) / len(secs)) if secs else None,
                    "median_secs_per_kill": _rnd(_median(secs)) if secs else None,
                    "taken_per_kill": _rnd(sum(r["taken"] for r in rr) / max(sum(r["kills"] for r in rr), 1), 0),
                    "deaths": sum(r["deaths"] for r in rr),
                })
            L.sort(key=sort_key)
            by_enemy.append({"enemy": en, "lineups": L})
        tiers.append({
            "tier": tier, "label": TIER_LABEL[tier], "fights": len(tr),
            "kills": sum(r["kills"] for r in tr), "lineups": lineups,
            "by_enemy": by_enemy, "metric": "secs_per_kill" if use_time else "pace",
        })

    # Flat lineup list across all tiers (used for per-enemy Q2 view)
    flat_lin = collections.defaultdict(list)
    for r in rows:
        flat_lin[tuple(r["trusts"])].append(r)
    flat_lineups = [_build_lineup_entry(key, rr, ck, char, ref) for key, rr in flat_lin.items()]
    flat_lineups.sort(key=sort_key)

    cj = _char_jobs(filtered_fl)
    return {
        "tiers": tiers,
        "lineups": flat_lineups,
        "enemy": enemy_label,
        "metric": "seconds per kill" if use_time else "battle events per kill",
        "skipped_no_ts": skipped_no_ts,
        "timed_fights": len(timed_rows),
        "total_fights": len(all_rows),
        "fights": len(rows),
        "kills": sum(r["kills"] for r in rows),
        "main_job": cj[0] if cj else None,
        "char_jobs": cj,
    }

# ---------------- Q3: best damage type by job
def _cat_of(e):
    sub = e["sub"]
    if sub == "melee":
        return "melee"
    if sub == "crit":
        return "crit"
    if sub == "ranged":
        return "ranged"
    if sub == "ws":
        return "ws"
    if sub == "nuke":
        return "nuke"
    if sub == "addl":
        return "addl"
    if sub == "sc":
        return "sc"
    if sub in ("dot", "dottick"):
        return "dot"
    return "other"


def _q3(fl, evs, char, ref):
    jobs = collections.OrderedDict()
    unattrib = 0
    present = collections.defaultdict(set)
    for lg, e, f in evs:
        if e["k"] != "dmg":
            continue
        a = e.get("a")
        if not a:
            unattrib += e["amt"]
            continue
        base_job = _job_of(a, lg, f, char, ref) or "Unknown"
        job = base_job if pkey(a) == pkey(char) else (f"{base_job} (Trust)" if base_job != "Unknown" else "Unknown")
        J = jobs.setdefault(job, {"job": job, "members": collections.Counter(), "cats": collections.defaultdict(lambda: {"total": 0, "n": 0, "max": 0}), "total": 0})
        c = J["cats"][_cat_of(e)]
        c["total"] += e["amt"]
        if not e.get("cont"):
            c["n"] += 1
        c["max"] = max(c["max"], e["amt"])
        J["total"] += e["amt"]
        J["members"][dname(a, ref)] += e["amt"]
        present[job].add(f["uid"])
    out_jobs = []
    for job, J in jobs.items():
        out_jobs.append({"job": job, "members": [m for m, _ in J["members"].most_common()], "fights": len(present[job]), "total": J["total"],
                         "per_fight": _rnd(J["total"] / max(len(present[job]), 1), 0),
                         "cats": {k: v for k, v in J["cats"].items()}})
    out_jobs.sort(key=lambda j: -j["total"])
    leaders = []
    for key, label in DAMAGE_TYPES + [("other", "Other (job abilities, spikes)")]:
        rank = []
        for j in out_jobs:
            c = j["cats"].get(key)
            if c and c["total"] > 0:
                rank.append({"job": j["job"], "members": j["members"][:3], "total": c["total"], "n": c["n"], "max": c["max"], "fights": j["fights"],
                             "per_fight": _rnd(c["total"] / max(j["fights"], 1), 0)})
        rank.sort(key=lambda r: -r["per_fight"])
        tot = sum(r["total"] for r in rank)
        for r in rank:
            r["share"] = _rnd(100.0 * r["total"] / tot) if tot else 0
        leaders.append({"key": key, "label": label, "rank": rank, "total": tot})
    return {"jobs": out_jobs, "leaders": leaders, "unattributed": unattrib, "job_count": len([j for j in out_jobs if j["job"] != "Unknown"]),
            "main_job": (_char_jobs(fl) or [None])[0], "char_jobs": _char_jobs(fl)}


# ---------------- Q4: survivability and healing pressure
def _q4(fl, evs, char, ref):
    ck = pkey(char)
    mem = collections.defaultdict(lambda: collections.Counter())
    srcs = collections.defaultdict(lambda: collections.Counter())
    heals = collections.defaultdict(lambda: {"hp": 0, "casts": 0, "max": 0, "targets": collections.Counter(), "spells": collections.Counter()})
    rem = collections.defaultdict(lambda: {"n": 0, "spells": collections.Counter(), "what": collections.Counter()})
    hits, kos = [], []
    byvictim = collections.defaultdict(list)
    for lg, e, f in evs:
        k = e["k"]
        if k == "hit":
            v = e["v"]
            m = mem[v]
            m["taken"] += e["amt"]
            m["n_" + ("melee" if e["sub"] in ("melee", "crit", "counter") else "other")] += 1
            m["max"] = max(m["max"], e["amt"])
            srcs[v][e["sub"] if e["sub"] in ("melee", "crit") else ("moves" if e["sub"] == "move" else ("spells" if e["sub"] == "spell" else "other"))] += e["amt"]
            hits.append((e["amt"], v, e.get("src") or "enemy", e.get("nm") or e["sub"], f["label"], e))
            byvictim[(v, f["uid"])].append(e)
        elif k == "evade":
            mem[e["v"]]["avoid_" + e["sub"]] += 1
            mem[e["v"]]["avoided"] += 1
        elif k == "heal" and e.get("res") == "HP":
            h = heals[e["h"]]
            h["hp"] += e["amt"]
            h["max"] = max(h["max"], e["amt"])
            h["targets"][e["t"]] += e["amt"]
            h["spells"][e["nm"]] += e["amt"]
            if not e.get("cont"):
                h["casts"] += 1
            mem[e["t"]]["healed_in"] += e["amt"]
        elif k == "remove":
            r = rem[e["h"]]
            r["n"] += 1
            r["spells"][e["nm"]] += 1
            r["what"][e["what"]] += 1
        elif k == "ko":
            kos.append({"victim": dname(e["v"], ref), "by": e.get("src"), "fight": f["label"]})
    members = []
    total_taken = sum(m["taken"] for m in mem.values())
    for name, m in mem.items():
        if m["taken"] == 0 and m["avoided"] == 0:
            continue
        faced = m["n_melee"] + m["avoided"]
        members.append({"name": dname(name, ref), "is_char": pkey(name) == ck, "taken": m["taken"], "share": _rnd(100.0 * m["taken"] / total_taken) if total_taken else 0,
                        "hits": m["n_melee"] + m["n_other"], "melee_hits": m["n_melee"], "avoided": m["avoided"], "faced": faced,
                        "avoid_pct": _rnd(100.0 * m["avoided"] / faced) if faced else None, "max_hit": m["max"],
                        "shadows": m["avoid_shadow"], "parries": m["avoid_parry"], "healed_in": m["healed_in"],
                        "by_source": dict(srcs[name])})
    members.sort(key=lambda x: -x["taken"])
    healers = []
    total_healed = sum(h["hp"] for h in heals.values())
    for name, h in heals.items():
        healers.append({"name": dname(name, ref), "hp": h["hp"], "casts": h["casts"], "avg": _rnd(h["hp"] / max(h["casts"], 1), 0), "max": h["max"],
                        "targets": [{"name": dname(t, ref), "hp": v} for t, v in h["targets"].most_common(5)],
                        "spells": [{"name": s, "hp": v} for s, v in h["spells"].most_common(4)]})
    healers.sort(key=lambda x: -x["hp"])
    removers = []
    for name, r in rem.items():
        removers.append({"name": dname(name, ref), "n": r["n"], "spells": [{"name": s, "n": n} for s, n in r["spells"].most_common()],
                         "what": [{"name": s, "n": n} for s, n in r["what"].most_common(6)]})
    removers.sort(key=lambda x: -x["n"])
    hits.sort(key=lambda t: -t[0])
    top_hits = [{"amt": a, "victim": dname(v, ref), "src": src, "move": mv, "fight": fl_} for a, v, src, mv, fl_, _ in hits[:5]]
    # burst: the most damage one party member took in 8 enemy hits in a row inside one fight
    bursts = []
    for (v, uid), es in byvictim.items():
        for i in range(len(es)):
            w = es[i:i + 8]
            bursts.append((sum(x["amt"] for x in w), v, len(w), w[0].get("src")))
    bursts.sort(key=lambda t: -t[0])
    seen, top_bursts = set(), []
    for amt, v, n, src in bursts:
        if v in seen:
            continue
        seen.add(v)
        top_bursts.append({"amt": amt, "victim": dname(v, ref), "hits": n, "src": src})
        if len(top_bursts) >= 3:
            break
    ch = next((m for m in members if m["is_char"]), None)
    return {"members": members, "total_taken": total_taken, "char_taken": ch["taken"] if ch else 0, "char_share": ch["share"] if ch else 0,
            "healers": healers, "total_healed": total_healed, "removers": removers, "kos": kos, "top_hits": top_hits, "bursts": top_bursts}


# ---------------- Q5: enfeeble and debuff reliability
def _q5(fl, evs, ref):
    spell_skill = ref["spell_skill"] if ref else {}
    nukes = {e.get("nm") for lg, e, f in evs if e["k"] == "dmg" and e["sub"] == "nuke"}
    rows = collections.defaultdict(lambda: {"land": 0, "resist": 0, "noeffect": 0, "casters": collections.Counter(),
                                          "tiers": collections.defaultdict(lambda: collections.Counter()),
                                          "enemies": collections.defaultdict(lambda: collections.Counter())})
    for lg, e, f in evs:
        k = e["k"]
        if k == "enf":
            nm, out = e["nm"], e["out"]
            if out == "resist" and not DOT_RE.match(nm):
                sk = spell_skill.get(nm.lower())
                if sk == SKILL_ELEMENTAL or (sk is None and nm in nukes):
                    continue  # a resisted nuke is not an enfeeble
        elif k == "dmg" and e["sub"] == "dot" and not e.get("cont"):
            nm, out = e["nm"], "land"
        else:
            continue
        r = rows[nm]
        r[out] += 1
        who = e.get("a")
        if who:
            r["casters"][dname(who, ref)] += 1
        r["tiers"][f["tier"]][out] += 1
        en = e.get("e")
        if en:
            r["enemies"][en][out] += 1
    spells = []
    for nm, r in rows.items():
        n = r["land"] + r["resist"] + r["noeffect"]
        rate = 100.0 * r["land"] / n if n else None
        tiers = {}
        for t, c in r["tiers"].items():
            tn = c["land"] + c["resist"] + c["noeffect"]
            tiers[t] = {"n": tn, "land": c["land"], "resist": c["resist"], "noeffect": c["noeffect"], "rate": _rnd(100.0 * c["land"] / tn) if tn else None}
        worst = sorted(((en, c) for en, c in r["enemies"].items() if c["resist"] + c["noeffect"] > 0),
                       key=lambda kv: -(kv[1]["resist"] + kv[1]["noeffect"]))[:2]
        spells.append({"spell": nm, "kind": "DoT" if DOT_RE.match(nm) else "Enfeeble", "n": n, "land": r["land"], "resist": r["resist"], "noeffect": r["noeffect"],
                       "rate": _rnd(rate), "casters": [c for c, _ in r["casters"].most_common(3)], "tiers": tiers,
                       "worst": [{"enemy": en, "resist": c["resist"], "noeffect": c["noeffect"], "n": c["land"] + c["resist"] + c["noeffect"]} for en, c in worst]})
    spells.sort(key=lambda x: -x["n"])
    tier_tot = {}
    for t in TIER_ORDER:
        L = sum(sp["tiers"].get(t, {}).get("land", 0) for sp in spells)
        N = sum(sp["tiers"].get(t, {}).get("n", 0) for sp in spells)
        if N:
            tier_tot[t] = {"label": TIER_LABEL[t], "n": N, "land": L, "rate": _rnd(100.0 * L / N)}
    N = sum(sp["n"] for sp in spells)
    L = sum(sp["land"] for sp in spells)
    return {"spells": spells, "tiers": tier_tot, "total": N, "land": L, "rate": _rnd(100.0 * L / N) if N else None}


# ------------------------------------------------------------------ log folder service
def sniff_timestamps(path):
    """True if most of the first lines of a log carry a Windower '[HH:MM:SS] ' stamp (cheap look at the first 16 KB)."""
    try:
        with open(path, "rb") as f:
            head = f.read(16384)
    except OSError:
        return False
    lines = [x for x in head.decode("utf-8", "replace").replace("\r", "").split("\n")[:-1] if x.strip()]
    return bool(lines) and sum(1 for x in lines if TS_RE.match(x)) * 2 >= len(lines)


class JobResolver:
    """The character's job on a given fight, from the site's own data only:
    1) <Name>-data/job_history.json (CharacterInfo 0.4.0): the latest entry at or before the fight's time. The entries' timestamps are local
       wall-clock times with a numeric offset; the Logger's [HH:MM:SS] stamps are local wall-clock too, so the offset is dropped and the two are compared
       directly (the log's date comes from its file name, and the parser already carries the clock across midnight);
    2) otherwise status.json mainJob.abbr, whatever the log date: used when the history is missing, empty, has nothing at or before the fight,
       or the log has no timestamps.
    Trust jobs come from ref/trusts.json (see _job_of); any other combatant stays unknown, never guessed. No other file is read."""

    def __init__(self, ddir):
        import json, bisect, hashlib
        self.fallback = None
        self.history = []   # [(datetime, "RDM")] oldest first
        try:
            with open(os.path.join(ddir, "status.json"), encoding="utf-8") as f:
                st = json.load(f)
            mj = (st.get("mainJob") or {}).get("abbr")
            if isinstance(mj, str) and re.match(r"^[A-Z]{3}$", mj):
                self.fallback = mj
        except (OSError, ValueError, AttributeError):
            pass
        try:
            with open(os.path.join(ddir, "job_history.json"), encoding="utf-8") as f:
                doc = json.load(f)
            ents = doc.get("entries") if isinstance(doc, dict) else doc
            rows = []
            for i, e in enumerate(ents if isinstance(ents, list) else []):
                try:
                    ts = e["timestamp"]
                    abbr = e["mainJob"]["abbr"]
                    when = datetime.datetime.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")
                except (KeyError, TypeError, ValueError):
                    continue
                if isinstance(abbr, str) and re.match(r"^[A-Z]{3}$", abbr):
                    rows.append((when, i, abbr))
            rows.sort()
            self.history = [(w, a) for w, _, a in rows]
        except (OSError, ValueError, AttributeError):
            pass
        self._times = [w for w, _ in self.history]
        self._bisect = bisect.bisect_right
        self.sig = hashlib.sha1(repr((self.fallback, [(w.isoformat(), a) for w, a in self.history])).encode()).hexdigest()[:12]

    @property
    def char_job(self):
        return self.fallback

    def job_at(self, when):
        """when: naive local datetime of the fight start, or None (no timestamps)."""
        if when is not None and self.history:
            i = self._bisect(self._times, when)
            if i:
                return self.history[i - 1][1]
        return self.fallback

    def assign(self, parsed):
        """Sets fight["job"] on every fight of a parsed log and parsed["job"] to the fallback."""
        try:
            base = datetime.datetime.strptime(parsed.get("date") or "", "%Y-%m-%d")
        except ValueError:
            base = None
        for f in parsed["fights"]:
            ts = f.get("start_ts")
            f["job"] = self.job_at(base + datetime.timedelta(seconds=ts) if (base is not None and ts is not None and parsed.get("has_ts")) else None)
        parsed["job"] = self.fallback



class LogStore:
    """Reads <data dir>/logs/*.log for one server; parsed logs are cached by (path, mtime, size, character, reference signature)."""

    def __init__(self, ref=None, max_cache=24):
        self.ref = ref
        self.cache = collections.OrderedDict()
        self.max_cache = max_cache

    def list_logs(self, logs_dir):
        out = []
        try:
            it = sorted(os.scandir(logs_dir), key=lambda e: e.name.lower())
        except OSError:
            return out
        for e in it:
            try:
                if e.is_symlink() or not e.is_file(follow_symlinks=False) or not LOG_NAME_RE.match(e.name):
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            out.append({"name": e.name, "size": st.st_size, "mtime": st.st_mtime, "path": e.path})
        return out

    def parse(self, entry, char, resolver=None):
        key = (entry["path"], entry["size"], entry["mtime"], char, self.ref["sig"] if self.ref else "", resolver.sig if resolver else "")
        hit = self.cache.get(key)
        if hit is not None:
            self.cache.move_to_end(key)
            return hit
        with open(entry["path"], "rb") as f:
            data = f.read()
        date = log_date_from_name(entry["name"]) or datetime.date.fromtimestamp(entry["mtime"]).isoformat()
        p = parse_log(decode_log(data), char, self.ref, entry["name"], date)
        if resolver:
            resolver.assign(p)
        self.cache[key] = p
        while len(self.cache) > self.max_cache:
            self.cache.popitem(last=False)
        return p
