-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for CharacterInfo 0.3.1: login bag readiness. Incoming 0x01D (Inventory Finish) decoder, the bag
-- write decision (keep / wait / write), the 69-item Mog Case scenario seen on 2026-12-20, genuinely empty bags,
-- the Mog House outside-MH guard, and no new outgoing packets. Plain Lua 5.1; no Windower needed.
-- Run from the repository root: lua tools/addon-tests/test_bag_readiness.lua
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

-- 0x01D layout (Windower 4 libs/packets/fields.lua): header 4 bytes, Flag @04, Bag @05, junk @06-07, bag bits @08..0A, junk @0B
local function pkt01d(flag, bag, bits)
  local b = {0x1D, 0x06, 0x00, 0x00, flag, bag, 0, 0, 0, 0, 0, 0}
  for _, i in ipairs(bits or {}) do local k = 9 + math.floor(i / 8); b[k] = b[k] + 2 ^ (i % 8) end
  local out = {}; for i, v in ipairs(b) do out[i] = string.char(v) end
  return table.concat(out)
end

-- 1. decoder
local p = D.p01d(pkt01d(0, 7, {}))
check('p01d: Flag 0 Bag 7 (Case) -> case finished, not all', p and p.flag == 0 and p.bag == 7 and p.done[7] and not p.all)
p = D.p01d(pkt01d(1, 0x12, {}))
check('p01d: Flag 1 Bag 0x12 -> all bags finished, 0x12 not a bag', p and p.all and not p.done[0x12])
p = D.p01d(pkt01d(0, 6, {0, 5, 7, 8, 17}))
check('p01d: bag bits 0,5,7,8,17 decoded (+ bag 6 from Bag byte)', p and p.done[0] and p.done[5] and p.done[6] and p.done[7] and p.done[8] and p.done[17] and not p.done[1] and not p.done[16])
check('p01d: short / nil refused', D.p01d('abc') == nil and D.p01d(nil) == nil)

-- 2. decision
local dec = B.bag_decision
check('login, Case not loaded, empty read, case.json on disk -> wait (no empty overwrite)',
  dec({access = 'Everywhere', in_mh = false, empty = true, file_exists = true, loaded = false}) == 'wait')
for _, nm in ipairs({'satchel', 'sack', 'wardrobe', 'wardrobe8'}) do
  check('login, ' .. nm .. ' not loaded, empty, file on disk -> wait',
    dec({access = 'Everywhere', in_mh = false, empty = true, file_exists = true, loaded = false}) == 'wait')
end
check('not loaded, no file yet -> wait (no bogus first file)', dec({access = 'Everywhere', empty = true, file_exists = false, loaded = false}) == 'wait')
check('not loaded, partly streamed (non-empty), automatic -> wait', dec({access = 'Everywhere', empty = false, file_exists = true, loaded = false}) == 'wait')
check('manual //ci update, non-empty unconfirmed bag -> write', dec({access = 'Everywhere', empty = false, file_exists = true, loaded = false, manual = true}) == 'write')
check('manual //ci update, empty unconfirmed bag -> wait', dec({access = 'Everywhere', empty = true, file_exists = true, loaded = false, manual = true}) == 'wait')
check('loaded after 0x01D, items -> write', dec({access = 'Everywhere', empty = false, file_exists = true, loaded = true}) == 'write')
check('loaded and genuinely empty -> write (used 0)', dec({access = 'Everywhere', empty = true, file_exists = true, loaded = true}) == 'write')
check('Mog House bag outside MH, empty, file -> keep (old guard)', dec({access = 'Mog House', in_mh = false, empty = true, file_exists = true, loaded = true}) == 'keep')
check('Mog House bag inside MH, empty, loaded -> write', dec({access = 'Mog House', in_mh = true, empty = true, file_exists = true, loaded = true}) == 'write')
check('Mog House bag outside MH, items, loaded -> write', dec({access = 'Mog House', in_mh = false, empty = false, file_exists = true, loaded = true}) == 'write')

-- 3. scenario: Case with 69 items, literal per-slot write once loaded
local res = {bags = {[7] = {id = 7, api = 'case', en = 'Case', access = 'Everywhere'}}, items = {}}
local function ctx_for(bag)
  return {J = J, res = res, items = function() return bag end, info = {mog_house = false}, char = {name = 'Testchar', key = 'testchar'},
    version = '0.3.1', trigger = 'packet', now = 0, iso = function() return '2026-12-20T10:46:29+01:00' end}
end
local unloaded = {max = 80, count = 0, enabled = true}
local loaded = {max = 80, count = 69, enabled = true}
for s = 1, 69 do loaded[s] = {id = 1000 + (s % 7), count = (s % 3) + 1} end   -- repeated ids stay separate slots
local loaded_flag = {}
local function step(bag, trigger)
  local empty = (tonumber(bag.max) or 0) == 0 or (tonumber(bag.count) or 1) == 0
  return dec({access = 'Everywhere', in_mh = false, empty = empty, file_exists = true, loaded = (loaded_flag.all or loaded_flag[7]) and true or false, manual = trigger == 'manual'})
end
check('scenario: login read before 0x01D -> wait', step(unloaded, 'login') == 'wait')
local pp = D.p01d(pkt01d(0, 7, {}))
for i in pairs(pp.done) do loaded_flag[i] = true end
check('scenario: after 0x01D for Case -> write', step(loaded, 'packet') == 'write')
local doc = B.bag(ctx_for(loaded), 7)
check('scenario: case.json has used 69 and 69 literal slot entries', doc and doc.used == 69 and #doc.items == 69 and doc.items[1].slot == 1 and doc.items[69].slot == 69)
local e = B.bag(ctx_for({max = 80, count = 0, enabled = true}), 7)
check('genuinely empty loaded bag -> used 0, items []', e and e.used == 0 and #e.items == 0 and J.encode(e):find('"items":%[%]') ~= nil)

-- 4. source checks
local f = io.open(root .. '/characterinfo/characterinfo.lua'); local src = f:read('*a'); f:close()
check('characterinfo.lua: version 0.3.1 or later (0.4.0 includes the fix)', src:find("_addon.version = '0%.[345]%.%d+'") ~= nil)
check('characterinfo.lua: 0x01D handled in incoming chunk via D.p01d', src:find('elseif id == 0x01D then', 1, true) and src:find('D.p01d(', 1, true))
local injects = 0; for _ in src:gmatch('packets%.inject%(') do injects = injects + 1 end
check('characterinfo.lua: no new outgoing packets (only the 3 existing menu requests)', injects == 3, injects)
check('characterinfo.lua: no 0x01D / item packet sent', not src:find("packets.new%('outgoing', 0x01") and not src:find("packets.new%('outgoing', 0x020"))
check('characterinfo.lua: waiting bags stay dirty', src:find('dirty_bags = waiting_bags', 1, true) ~= nil)
check('characterinfo.lua: readiness reset on logout', src:find("'logout', function() bag_loaded = {}", 1, true) ~= nil)

print(('addon bag readiness tests: %d/%d passed'):format(n - fails, n))
if fails > 0 then os.exit(1) end
