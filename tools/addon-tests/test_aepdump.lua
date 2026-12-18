-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for the temporary //ci aepdump debug command: ci_aepdump ring/recording/rendering on synthetic
-- packets, plus a source check that the addon only listens to incoming 0x08E/0x08F. Plain Lua 5.1; no Windower needed.
-- Run from the repository root: lua tools/addon-tests/test_aepdump.lua
local here = arg and arg[0] and arg[0]:match('^(.*)[/\\]') or '.'
local root = here .. '/../..'
package.path = root .. '/characterinfo/?.lua;' .. package.path
local A = require('ci_aepdump')

local fails, n = 0, 0
local function check(name, cond, detail)
  n = n + 1
  if cond then print('PASS ' .. name) else fails = fails + 1; print('FAIL ' .. name .. (detail and (' - ' .. tostring(detail)) or '')) end
end
local function bytes(t) local s = {} for i, v in ipairs(t) do s[i] = string.char(v) end return table.concat(s) end
local function le16(v) return {v % 256, math.floor(v / 256) % 256} end

-- synthetic 0x08E, 0x68 bytes: points 60; levels HP 50, MP 7, STR 1, VIT 30, INT 20, MND 30; costs HP 6, STR 1
local function p08e(points, lv, cost)
  local t = {}; for i = 1, 0x68 do t[i] = 0 end
  t[1] = 0x8E; t[2] = 0x68
  local p = le16(points); t[0x04 + 1] = p[1]; t[0x05 + 1] = p[2]
  for id = 0, 31 do t[0x08 + id + 1] = lv[id] or 0 end
  for id = 0, 31 do local c = le16(cost[id] or 0); t[0x28 + 2 * id + 1] = c[1]; t[0x28 + 2 * id + 2] = c[2] end
  return bytes(t)
end
local e1 = p08e(60, {[8] = 50, [9] = 7, [10] = 1, [12] = 30, [14] = 20, [15] = 30}, {[8] = 6, [10] = 1})
check('synthetic 0x08E is 0x68 bytes', #e1 == 0x68, #e1)

-- synthetic 0x08F, 0xB0 bytes: owns bit 1 and bit 4 (items 29425, 29428); set 1 slot bytes 3,3,2,1; slot 1 = index 4
local function p08f()
  local t = {0x8F, 0xB0, 0, 0}
  for i = 1, 32 do t[#t + 1] = 0 end
  t[4 + 1] = 0x12                                   -- bits 1 and 4
  for i = 1, 20 do t[#t + 1] = 0 end                -- record 0
  for k = 1, 6 do
    local lv = (k == 1) and {3, 3, 2, 1} or {}
    for s = 1, 10 do t[#t + 1] = lv[s] or 0 end
    for s = 1, 10 do t[#t + 1] = (k == 1 and s == 1) and 4 or 0 end
  end
  return bytes(t)
end
local f1 = p08f()
check('synthetic 0x08F is 0xB0 bytes', #f1 == 0xB0, #f1)

local st = A.new(); st.loadedIso = 'L'
check('nothing recorded yet', st.n[0x08E] == 0 and #st.ring[0x08E] == 0)
check('other ids are ignored', A.record(st, 0x061, e1, {}) == false and A.record(st, 0x08E, nil, {}) == false)
A.record(st, 0x08E, e1, {iso = 'T1', zone = 241, zoneName = 'Mog House'})
A.record(st, 0x08F, f1, {iso = 'T2', zone = 241, zoneName = 'Mog House'})
check('counts', st.n[0x08E] == 1 and st.n[0x08F] == 1)
for i = 1, 14 do A.record(st, 0x08E, p08e(60 - i, {}, {}), {iso = 'R' .. i, zone = 230}) end
check('ring keeps the last ' .. A.RING, #st.ring[0x08E] == A.RING and st.n[0x08E] == 15)
check('ring keeps the newest and drops the oldest', st.ring[0x08E][#st.ring[0x08E]].seq == 15 and st.ring[0x08E][1].seq == 15 - A.RING + 1)

local pv = A.preview_08e(e1)
check('0x08E preview: unspent 60', pv:find('unspent points %(uint16 @0x04%): 60') ~= nil, pv)
check('0x08E preview: HP byte 50 / +1 51, next cost 6', pv:find('8  Max HP%s+50%s+51%s+6') ~= nil, pv)
check('0x08E preview: MP 7, STR 1, VIT 30, INT 20, MND 30', pv:find('Max MP%s+7') and pv:find('STR%s+1') and pv:find('VIT%s+30') and pv:find('INT%s+20') and pv:find('MND%s+30'), pv)
check('0x08E preview: zero unused ids are not listed', pv:find('unused id 3%)') == nil, pv)
check('0x08E preview: Combat Skills and Magic Skills listed', pv:find('Combat Skills') and pv:find('Magic Skills'))
check('0x08E preview: short packet does not error', A.preview_08e('\142\0'):find('too short') ~= nil)

local names = {[29425] = 'Celestite (Acc.)', [29428] = 'Celestite (Defense)'}
local pf = A.preview_08f(f1, function(i) return names[i] end)
check('0x08F preview: owned bits 1 and 4 named', pf:find('29425 Celestite %(Acc%.%) %(bit 1%)') and pf:find('29428 Celestite %(Defense%) %(bit 4%)'), pf)
check('0x08F preview: set 1 slot bytes 3 3 2 1', pf:find('set 1 Tank%s+slot bytes: 3 3 2 1 0 0 0 0 0 0') ~= nil, pf)
check('0x08F preview: set 1 slot 1 equipped index 4 = item 29428', pf:find('equipped:%s+4 Celestite %(Defense%)') ~= nil, pf)
check('0x08F preview: all six sets', pf:find('set 6 Support') ~= nil)
check('0x08F preview: short packet does not error', A.preview_08f('\143'):find('too short') ~= nil)

local txt = A.render(st, {version = '0.2.4', generatedIso = 'G', itemName = function(i) return names[i] end})
check('render: header and both packets', txt:find('//ci aepdump') and txt:find('0x08E Alter Ego Points: seen 15 time%(s%)') and txt:find('0x08F Celestite State: seen 1 time%(s%)'), txt:sub(1, 400))
check('render: timestamps, zone and length recorded', txt:find('at T2  zone 241 Mog House  length 176 bytes') ~= nil, txt)
check('render: hex dump with offsets', txt:find('\n  0000  8E 68 00 00 2E 00') ~= nil, txt)
local empty = A.render(A.new(), {})
check('render: says when nothing was received', empty:find('0x08E Alter Ego Points: seen 0 time%(s%).-none received since the addon was loaded') ~= nil)
local sum = table.concat(A.summary(st), '\n')
check('summary: counts and last sizes', sum:find('0x08E seen 15 time%(s%), last 104 bytes') and sum:find('0x08F seen 1 time%(s%), last 176 bytes'), sum)
check('summary: not seen', table.concat(A.summary(A.new()), '\n'):find('0x08F not seen since the addon was loaded') ~= nil)

-- source checks on characterinfo.lua
local src = assert(io.open(root .. '/characterinfo/characterinfo.lua')):read('*a')
check('characterinfo.lua: requires ci_aepdump', src:find("require%('ci_aepdump'%)") ~= nil)
check('characterinfo.lua: //ci aepdump command wired', src:find("cmd == 'aepdump' then cmd_aepdump%(%)") ~= nil)
local blk = src:match("\nlocal function cmd_aepdump%(%)(.-)\nend\n")
check('characterinfo.lua: cmd_aepdump found', blk ~= nil)
check('characterinfo.lua: aepdump never injects or sends', blk ~= nil and not blk:find('inject') and not blk:find('send_command') and not blk:find('outgoing'), blk)
check('characterinfo.lua: aepdump writes aep_dump.txt in the addon folder', blk ~= nil and blk:find("addon_path.-'aep_dump%.txt'") ~= nil)
check('characterinfo.lua: aepdump does not touch manifest or data folders', blk ~= nil and not blk:find('manifest') and not blk:find('output_root') and not blk:find('ch%.dir'))
local lis = src:match("(windower%.register_event%('incoming chunk', function%(id, original%)\n  if id == 0x08E or id == 0x08F then.-\nend%)\n)")
check('characterinfo.lua: passive incoming listener for 0x08E/0x08F', lis ~= nil and not lis:find('inject') and not lis:find('return'))
check('characterinfo.lua: no outgoing 0x0C1/0x0C2/0x0C5/0x0C6 anywhere', not src:find("outgoing', *0x0[Cc][1256]"))
check('characterinfo.lua: version unchanged 0.2.4', src:find("_addon.version = '0.2.4'") ~= nil)

print(string.format('aepdump tests: %d/%d passed', n - fails, n))
os.exit(fails == 0 and 0 or 1)
