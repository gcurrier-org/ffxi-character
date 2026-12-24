-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for CharacterInfo 0.3.0: incoming 0x08E (Alter Ego Points) and 0x08F (Celestite State) decoders,
-- alter_ego_points.json and celestite.json builders, stale / not-yet-captured / locked states, and exact match
-- against Scratcht's verified 2026-12-18 in-game capture. Plain Lua 5.1; no Windower needed.
-- Run from the repository root: lua tools/addon-tests/test_aep_celestite.lua
local here = arg and arg[0] and arg[0]:match('^(.*)[/\\]') or '.'
local root = here .. '/../..'
package.path = root .. '/characterinfo/?.lua;' .. package.path
local D = require('ci_decode')
local B = require('ci_build')
local J = require('ci_json')

local fails, n = 0, 0
local function check(name, cond, detail)
  n = n + 1
  if cond then print('PASS ' .. name) else fails = fails + 1; print('FAIL ' .. name .. (detail and (' - ' .. tostring(detail)) or '')) end
end

-- Real verified 2026-12-18 capture from Scratcht (Southern San d'Oria):
local REAL_08E_HEX = (
  '8E340300000000000000000000000000' ..
  '320C0A0A1E0A1E1E0100190000000000' ..
  '00000000000000000000000000000000' ..
  '00000000000000000600020002000200' ..
  '04000200040004000100010003000000' ..
  '00000000000000000000000000000000' ..
  '0000000000000000'
)
local REAL_08F_HEX = (
  '8F5803007E0000000000000000000000' ..
  '00000000000000000000000000000000' ..
  '00000000000000000000000000000000' ..
  '00000000000000000100000000000000' ..
  '00000400000000000000000001000000' ..
  '00000000000001000000000000000000' ..
  '01000000000000000000010000000000' ..
  '00000000010000000000000000000500' ..
  '00000000000000000100000000000000' ..
  '00000600000000000000000001000000' ..
  '00000000000002000000000000000000'
)

-- 1. Spent-points math (BG-Wiki: 1-10=1, 11-20=2, 21-30=3, 31-40=4, 41-50=5, 51-60=6; max 210)
check('spent_for_level(0)=0, (1)=1, (10)=10', D.aep_spent_for_level(0) == 0 and D.aep_spent_for_level(1) == 1 and D.aep_spent_for_level(10) == 10)
check('spent_for_level(12)=14, (25)=45, (30)=60', D.aep_spent_for_level(12) == 14 and D.aep_spent_for_level(25) == 45 and D.aep_spent_for_level(30) == 60)
check('spent_for_level(50)=150, (60)=210', D.aep_spent_for_level(50) == 150 and D.aep_spent_for_level(60) == 210)

-- 2. p08e decoder on real Scratcht capture
local p8e = D.p08e(D.unhex(REAL_08E_HEX))
check('p08e: decodes 104-byte capture, unspent=0', p8e ~= nil and p8e.unspent == 0)
local expect_8e = {
  [8] = {50, 6}, [9] = {12, 2}, [10] = {10, 2}, [11] = {10, 2}, [12] = {30, 4},
  [13] = {10, 2}, [14] = {30, 4}, [15] = {30, 4}, [16] = {1, 1}, [17] = {0, 1}, [18] = {25, 3},
}
local all_ok = true
for id, ex in pairs(expect_8e) do
  local u = p8e.upgrades[id]
  if not (u and u.level == ex[1] and u.nextCost == ex[2]) then all_ok = false end
end
check('p08e: all 11 rows match verified Scratcht values (NO +1 offset)', all_ok)
check('p08e: short/nil rejected', D.p08e(nil) == nil and D.p08e('short') == nil and D.p08e(string.rep('\0', 0x67)) == nil)

-- 3. p08f decoder on real Scratcht capture
local p8f = D.p08f(D.unhex(REAL_08F_HEX))
check('p08f: decodes 176-byte capture', p8f ~= nil and #p8f.owned == 6 and #p8f.sets == 6)
check('p08f: owned bits 1..6', p8f.owned[1] == 1 and p8f.owned[6] == 6)
local expect_eq = {4, 1, 1, 5, 6, 2}
local eq_ok = true
for k = 1, 6 do
  local s1 = p8f.sets[k].slots[1]
  local s2 = p8f.sets[k].slots[2]
  if not (s1.level == 1 and s1.celestiteIndex == expect_eq[k] and s2.level == 0 and s2.celestiteIndex == 0) then eq_ok = false end
end
check('p08f: all 6 sets slot #1 Lv1 + exact equipped indexes, slots #2-#10 locked', eq_ok)
check('p08f: short/nil rejected', D.p08f(nil) == nil and D.p08f(string.rep('\0', 0xAF)) == nil)

-- 4. ci_build.alter_ego_points + celestite
local ITEMS = {
  [29425] = {en = 'Celestite (Acc.)'}, [29426] = {en = 'Celestite (Evasion)'},
  [29427] = {en = 'Celestite (Attack)'}, [29428] = {en = 'Celestite (Defense)'},
  [29429] = {en = 'Celestite (M. Atk.)'}, [29430] = {en = 'Celestite (M. Def.)'},
}
local function make_ctx(state, kis, live_seen, aep_res)
  return {
    res = {items = ITEMS, alter_ego_points = aep_res},
    J = J, iso = function(t) return 'T' .. tostring(t) end, version = '0.3.0',
    trigger = 'packet', now = 2000, char = {name = 'Testchar', key = 'testchar'},
    state = state or {}, key_items = kis, live_seen = live_seen,
  }
end

-- 4a. Live capture
local doc, st = B.alter_ego_points(make_ctx({p08e = {hex = REAL_08E_HEX, t = 1900}}, {3361, 3375}, {p08e = true, p08f = true}, nil))
check('aep build: status ok, unlocked true, cap 1000, unspent 0', st == 'ok' and doc.unlocked == true and doc.cap == 1000 and doc.unspent == 0)
check('aep build: 11 upgrades, totalSpent 420, fallback names/maxLevel work', #doc.upgrades == 11 and doc.totalSpent == 420 and doc.upgrades[1].name == 'Max HP' and doc.upgrades[1].maxLevel == 60 and doc.upgrades[1].totalBonus == 250 and doc.upgrades[2].totalBonus == 24)
check('aep build: JSON encodes cleanly', J.encode(doc):find('"totalSpent": *420') ~= nil)

-- 4b. Stale (cached from disk, not seen live since load)
local sdoc, sst = B.alter_ego_points(make_ctx({p08e = {hex = REAL_08E_HEX, t = 1500}}, {3361}, {p08e = false, p08f = false}, nil))
check('aep build: stale when cached but not seen live', sst == 'stale' and sdoc.updatedAt == 'T1500' and sdoc.capturedAt == 'T1500' and sdoc.totalSpent == 420)

-- 4c. Not yet captured (unlocked vs locked)
local ndoc, nst = B.alter_ego_points(make_ctx({}, {3361}, {p08e = false}, nil))
check('aep build: unlocked but not yet captured -> not_received + note', nst == 'not_received' and ndoc.unlocked == true and ndoc.unspent == J.null and #ndoc.upgrades == 0 and ndoc.note:find('zone once') ~= nil)
local ldoc, lst = B.alter_ego_points(make_ctx({}, {8, 20}, {p08e = false}, nil))
check('aep build: locked (no KI 3361) -> ok + unlocked false', lst == 'ok' and ldoc.unlocked == false and ldoc.note:find('not unlocked') ~= nil)

-- 4d. Celestite live capture
local cdoc, cst = B.celestite(make_ctx({p08f = {hex = REAL_08F_HEX, t = 1900}}, {3361, 3375}, {p08e = true, p08f = true}, nil))
check('celestite build: status ok, unlocked true, 6 owned, 6 sets', cst == 'ok' and cdoc.unlocked == true and #cdoc.owned == 6 and #cdoc.sets == 6)
check('celestite build: Tank slot #1 Lv1 Defense, slots #2-#4 locked', cdoc.sets[1].name == 'Tank' and #cdoc.sets[1].slots == 4 and cdoc.sets[1].slots[1].level == 1 and cdoc.sets[1].slots[1].locked == false and cdoc.sets[1].slots[1].celestiteName == 'Celestite (Defense)' and cdoc.sets[1].slots[2].locked == true and cdoc.sets[1].slots[2].celestiteName == J.null)
check('celestite build: Support slot #1 Evasion', cdoc.sets[6].name == 'Support' and cdoc.sets[6].slots[1].celestiteItemId == 29426 and cdoc.sets[6].slots[1].celestiteName == 'Celestite (Evasion)')
check('celestite build: JSON encodes cleanly', J.encode(cdoc):find('"celestiteName": *"Celestite %(Defense%)"') ~= nil)

-- 4e. Celestite stale + not_received + locked
local csdoc, csst = B.celestite(make_ctx({p08f = {hex = REAL_08F_HEX, t = 1500}}, {3375}, {p08f = false}, nil))
check('celestite build: stale when cached but not seen live', csst == 'stale' and csdoc.updatedAt == 'T1500')
local cndoc, cnst = B.celestite(make_ctx({}, {3375}, {p08f = false}, nil))
check('celestite build: unlocked but not captured -> not_received', cnst == 'not_received' and cndoc.unlocked == true)
local cldoc, clst = B.celestite(make_ctx({}, {3361}, {p08f = false}, nil))
check('celestite build: locked (no KI 3375) -> ok + unlocked false', clst == 'ok' and cldoc.unlocked == false)

-- 5. Source safety checks on characterinfo.lua (strictly read-only toward game, no temp debug code left)
local src = assert(io.open(root .. '/characterinfo/characterinfo.lua')):read('*a')
check('characterinfo.lua: version 0.3.x or 0.4.x', src:find("_addon.version = '0%.[345]%.%d+'") ~= nil)
check('characterinfo.lua: no aepdump debug code left', not src:find('aepdump') and not src:find('ci_aepdump'))
check('characterinfo.lua: no outgoing 0x0C1/0x0C2/0x0C5/0x0C6/0x08E/0x08F', not src:find("outgoing', *0x0[Cc][1256]") and not src:find("outgoing', *0x08[EeFf]"))
check('characterinfo.lua: passive incoming 0x08E and 0x08F wired', src:find('id == 0x08E') ~= nil and src:find('id == 0x08F') ~= nil)

print(string.format('addon 0x08E/0x08F tests: %d/%d passed', n - fails, n))
os.exit(fails == 0 and 0 or 1)
