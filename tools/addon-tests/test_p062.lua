-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for CharacterInfo 0.2.4: the incoming 0x062 decoder (ci_decode.p062) on synthetic fixtures and the
-- skills.json rank fields with their last-good guard (ci_build.skills). Plain Lua 5.1; no Windower needed.
-- Run from the repository root: lua tools/addon-tests/test_p062.lua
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
local function fixture(name)
  local f = assert(io.open(here .. '/fixtures/' .. name, 'rb')); local h = f:read('*a'):gsub('%s', ''); f:close()
  return D.unhex(h), h
end

-- decoder -------------------------------------------------------------------------------------------------------
local d = D.p062((fixture('p062-ranks.hex')))
check('p062: ten craft entries, skill ids 48..57', d and #d.crafts == 10 and d.crafts[1].id == 48 and d.crafts[10].id == 57)
local by = {}; for _, c in ipairs(d and d.crafts or {}) do by[c.id] = c end
check('p062: Alchemy 9, rank 0 (Amateur), not capped', by[55] and by[55].level == 9 and by[55].rank == 0 and by[55].capped == false)
check('p062: Cooking 10, rank 1 (Recruit)', by[56] and by[56].level == 10 and by[56].rank == 1 and not by[56].capped)
check('p062: Woodworking 1 and Leathercraft 1', by[49].level == 1 and by[53].level == 1)
local c = D.p062((fixture('p062-capped.hex')))
local cb = {}; for _, x in ipairs(c.crafts) do cb[x.id] = x end
check('p062: capped flag is bit 15 (Alchemy 10 capped, Cooking 20 capped)', cb[55].capped and cb[55].level == 10 and cb[56].capped and cb[56].level == 20 and cb[56].rank == 1)
local e = D.p062((fixture('p062-bitedges.hex')))
local eb = {}; for _, x in ipairs(e.crafts) do eb[x.id] = x end
check('p062: bit edges (rank bits 0-4, level bits 5-14)', eb[57].rank == 31 and eb[57].level == 1023 and eb[57].capped and eb[48].rank == 10 and eb[48].level == 110 and eb[49].rank == 9 and eb[49].level == 100 and not eb[49].capped and eb[55].rank == 5 and eb[55].level == 58)
check('p062: an all-zero buffer is refused', D.p062((fixture('p062-zeros.hex'))) == nil)
check('p062: a short packet is refused', D.p062((fixture('p062-short.hex'))) == nil)
check('p062: nil and non-strings are refused', D.p062(nil) == nil and D.p062(42) == nil)

-- skills.json -------------------------------------------------------------------------------------------------
local RANKS = {[0] = {en = 'Amateur'}, [1] = {en = 'Recruit'}, [2] = {en = 'Initiate'}}
local SK = {[48] = {en = 'Fishing'}, [49] = {en = 'Woodworking'}, [55] = {en = 'Alchemy'}, [56] = {en = 'Cooking'}, [1] = {en = 'Hand-to-Hand'}}
local function ctx(state)
  return {res = {skills = SK, synth_ranks = RANKS}, J = J, iso = function(t) return 'T' .. tostring(t) end, version = '0.2.4',
    trigger = 'manual', now = 1000, char = {name = 'Testchar', key = 'testchar'}, state = state,
    player = {skills = {fishing = 0, woodworking = 1, alchemy = 9, cooking = 10, hand_to_hand = 5}}}
end
local function skill(doc, id) for _, s in ipairs(doc.skills) do if s.id == id then return s end end end

local doc = B.skills(ctx({}))
check('skills.json without any 0x062 (0.2.3-style): no rank fields, no craftRanks', skill(doc, 55).rank == nil and skill(doc, 55).capped == nil and doc.craftRanks == nil and skill(doc, 55).level == 9)

local _, h = fixture('p062-ranks.hex')
local st = {p062 = {hex = h:sub(1, 2 * D.P062_SIZE), t = 900}}
doc = B.skills(ctx(st))
check('skills.json with 0x062: rank, rankName and capped per craft', skill(doc, 55).rank == 0 and skill(doc, 55).rankName == 'Amateur' and skill(doc, 55).capped == false
  and skill(doc, 56).rankName == 'Recruit' and doc.craftRanks and doc.craftRanks.at == 'T900' and doc.craftRanks.source == 'packet 0x062')
check('skills.json: combat skills get no rank fields', skill(doc, 1).rank == nil)
local out = J.encode(doc)
check('skills.json encodes (rankName/capped present)', out:find('"rankName": *"Recruit"') and out:find('"capped": *false'), out:sub(1, 200))

-- last-good: a zero buffer never replaces the stored packet (the addon only stores what p062() accepts) and a
-- damaged stored value gives no fields rather than zeros
local zeros = (fixture('p062-zeros.hex'))
local stored = st.p062
if D.p062(zeros) then st.p062 = {hex = D.hex(zeros, 0, D.P062_SIZE), t = 1000} end
check('last-good: a zero buffer is not stored, the previous ranks stay', st.p062 == stored and B.skills(ctx(st)).skills[1] ~= nil and skill(B.skills(ctx(st)), 56).rank == 1)
doc = B.skills(ctx({p062 = {hex = string.rep('00', D.P062_SIZE), t = 5}}))
check('last-good: a zeroed cache entry gives no rank fields (never zeros)', skill(doc, 55).rank == nil and doc.craftRanks == nil)
doc = B.skills(ctx({p062 = {hex = 'zz', t = 5}}))
check('last-good: a damaged cache entry gives no rank fields', skill(doc, 55).rank == nil)

-- the addon only reads 0x062: the event handler stores, nothing is injected for it
local src = assert(io.open(root .. '/characterinfo/characterinfo.lua')):read('*a')
local line = src:match("[^\n]*id == 0x062[^\n]*")
check('characterinfo.lua: 0x062 is handled in the incoming chunk event only, stored via D.p062', line and line:find("D.p062%(original%)") and not line:find('inject'), line)
check('characterinfo.lua: no outgoing 0x062 anywhere', not src:find("packets.new%('outgoing', *0x062") and not src:find("outgoing', *0x62"))
do local a, b, c = src:match("_addon.version = '(%d+)%.(%d+)%.(%d+)'"); local v = a and (tonumber(a) * 10000 + tonumber(b) * 100 + tonumber(c)) or 0; check('characterinfo.lua: version >= 0.2.4', v >= 204, v) end

print(string.format('addon 0x062 tests: %d/%d passed', n - fails, n))
os.exit(fails == 0 and 0 or 1)
