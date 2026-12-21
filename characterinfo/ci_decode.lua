-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_decode.lua  Pure packet decoders for CharacterInfo (no Windower calls; testable offline).
-- `d` is the ORIGINAL packet string as passed to the 'incoming chunk' event (4-byte header included), so a
-- fields.lua offset o is byte o+1 of the string. Layouts: Windower libs/packets/fields.lua (line refs in README).
-- Arithmetic only (no bit library needed).
local M = {}
local floor = math.floor

local function u8(d, o) return d:byte(o + 1) or 0 end
local function u16(d, o) return u8(d, o) + 256 * u8(d, o + 1) end
local function s16(d, o) local v = u16(d, o); if v >= 32768 then v = v - 65536 end return v end
local function u32(d, o) return u16(d, o) + 65536 * u16(d, o + 2) end
local function s32(d, o) local v = u32(d, o); if v >= 2147483648 then v = v - 4294967296 end return v end
M.u8, M.u16, M.s16, M.u32, M.s32 = u8, u16, s16, u32, s32

function M.hex(d, o, n)
  local t = {}
  for i = 0, n - 1 do t[#t + 1] = string.format('%02x', u8(d, o + i)) end
  return table.concat(t)
end
function M.unhex(h)
  return (h:gsub('%x%x', function(x) return string.char(tonumber(x, 16)) end))
end
-- bit `pos` of a byte string (LSB first within each byte, bytes in order): verified against fullstatdump counts
function M.bit(bytes, pos)
  local b = bytes:byte(floor(pos / 8) + 1) or 0
  return floor(b / 2 ^ (pos % 8)) % 2 == 1
end
function M.bits_set(bytes, nbits)
  local out = {}
  for i = 0, nbits - 1 do if M.bit(bytes, i) then out[#out + 1] = i end end
  return out
end
local function bitfield(v, lo, n) return floor(v / 2 ^ lo) % 2 ^ n end
M.bitfield = bitfield
function M.size_ok(d, need) return type(d) == 'string' and #d >= need end

-- 0x061 Char Stats (fields.lua incoming 0x061)
local ATTR = {'str', 'dex', 'vit', 'agi', 'int', 'mnd', 'chr'}
local ELEM = {'fire', 'ice', 'wind', 'earth', 'lightning', 'water', 'light', 'dark'}
function M.p061(d)
  if not M.size_ok(d, 0x58) then return nil end
  local r = {base = {}, added = {}, resist = {}}
  for i, k in ipairs(ATTR) do
    r.base[k] = u16(d, 0x14 + 2 * (i - 1))
    r.added[k] = s16(d, 0x22 + 2 * (i - 1))
  end
  r.attack, r.defense = u16(d, 0x30), u16(d, 0x32)
  for i, k in ipairs(ELEM) do r.resist[k] = s16(d, 0x34 + 2 * (i - 1)) end
  r.nationRank = u16(d, 0x46)
  r.homePointZone = u16(d, 0x4A)
  r.nation = u8(d, 0x50)
  if #d >= 0x5C then
    local w = u32(d, 0x58)                         -- Unity word; bit order per fields.lua, NOT live-verified
    r.unity = {id = bitfield(w, 0, 5), rank = bitfield(w, 5, 5), points = bitfield(w, 10, 17)}
  end
  if #d >= 0x66 then r.masterLevel = u8(d, 0x65) end
  return r
end

-- 0x063 Set Update, order 2 = merit points / limit points
function M.p063(d)
  if not M.size_ok(d, 0x0D) then return nil end
  if u16(d, 0x04) ~= 2 then return nil end
  return {limitPoints = u16(d, 0x08), meritPoints = u8(d, 0x0A) % 128, maxMerits = u8(d, 0x0C)}
end

-- 0x113 / 0x118 currencies; fields = ci_currency_fields table
local SIZE = {['signed int'] = 4, ['unsigned int'] = 4, ['unsigned short'] = 2, ['signed short'] = 2, ['unsigned char'] = 1, ['signed char'] = 1, ['char'] = 1}
local READ = {['signed int'] = s32, ['unsigned int'] = u32, ['unsigned short'] = u16, ['signed short'] = s16, ['unsigned char'] = u8,
  ['signed char'] = function(d, o) local v = u8(d, o); return v >= 128 and v - 256 or v end, ['char'] = u8}
function M.currencies(id, d, fields)
  local out = {}
  for _, f in ipairs(fields) do
    if f[1] == id then
      local size = SIZE[f[4]]
      if size and #d >= f[3] + size then out[f[2]] = READ[f[4]](d, f[3]) end
    end
  end
  return out
end

-- 0x034 NPC Interaction 2 (menu open): params data[32] at 0x08, menu id u16 at 0x2C, zone at 0x2A
function M.p034(d)
  if not M.size_ok(d, 0x2E) then return nil end
  local words = {}
  for k = 0, 7 do words[k + 1] = u32(d, 0x08 + 4 * k) end
  return {params = d:sub(0x08 + 1, 0x08 + 32), words = words, zone = u16(d, 0x2A), menuId = u16(d, 0x2C), npcIndex = u16(d, 0x28)}
end
-- Home Points (menus 8700-8704): index i registered <=> bit 32+i (words p1..p4, i=0..127)
-- [travel.md 5.2 / 3.1]. p5 is gil and p6 is the constant 0xFFF; those bits are not crystals.
-- NavRouter "bits with no catalog row" at 128+ are those two words, not missing Home Points.
-- LSB and spec/catalog/hp.json stop at index 121 (slot 67 does not exist).
function M.home_points(params)
  local out = {}
  for i = 0, 127 do if M.bit(params, 32 + i) then out[#out + 1] = i end end
  return out
end
-- Survival Guides (menus 8500/8501): offset o registered <=> bit 96+o (words p3..p6)    [travel.md 5.3]
function M.survival_guides(params)
  local out = {}
  for o = 0, 127 do if M.bit(params, 96 + o) then out[#out + 1] = o end end
  return out
end
-- Adoulin / Ulbuka Waypoints (menus 5000-5008 per waypoint, 10121 Lower Jeuno).
-- Verified on retail 2026-11-28: menu 5005 in zone 256 (Western Adoulin), params words
--   p0 = KU<<16 | menuParams<<12 | waypointIndex   (KU 1730 was the Kinetic Units count in the verified capture; menuParams bit 3 = "confirm destination")
--   p1 = learned bits offsets 0..31, p3 = 32..63, p4 = 64..95, p5 = 96..127, p6 = 128..159   (offset = LandSandBoat waypointInfo[idx][1])
--   p2 = rune mask (all ones except bit 0 = no warp-rune key items), p7 = unknown (kept in raw)
-- Event id 5005 = LSB waypointInfo[6] (Rent-a-Room, offset 5), whose offset bit is set. Layout otherwise taken from
-- LandSandBoat scripts/globals/waypoint.lua. A menu is only decoded when ALL of these hold, so unrelated menus that
-- share the id in another zone can never be mistaken for a Waypoint list:
--   zone == the zone of waypointIndex, p2 bit 0 clear, KU <= 50000, every set learned bit is a known offset.
local WP_GROUPS = {  -- {zone, first index, last index}
  {256, 1, 9}, {257, 21, 29}, {260, 31, 34}, {261, 41, 44}, {262, 51, 55}, {265, 61, 66},
  {263, 71, 74}, {266, 81, 85}, {267, 91, 95}, {245, 100, 101}}
local WP_OFFSET_RANGES = {{0, 8}, {15, 23}, {32, 35}, {38, 41}, {64, 68}, {70, 75}, {96, 99}, {102, 106}, {128, 131}, {134, 138}}
local WP_ZONE_OF_INDEX, WP_OFFSETS = {}, {}
for _, g in ipairs(WP_GROUPS) do for i = g[2], g[3] do WP_ZONE_OF_INDEX[i] = g[1] end end
for _, r in ipairs(WP_OFFSET_RANGES) do for o = r[1], r[2] do WP_OFFSETS[o] = true end end
M.WAYPOINT_MENU_IDS = {5000, 5001, 5002, 5003, 5004, 5005, 5006, 5007, 5008, 10121}
function M.waypoint_menu(m)
  local w = m and m.words
  if type(w) ~= 'table' or #w < 8 then return nil end
  local p0 = w[1]
  local idx = p0 % 4096
  local zone = WP_ZONE_OF_INDEX[idx]
  if not zone or m.zone ~= zone then return nil end
  if w[3] % 2 ~= 0 then return nil end
  local ku = floor(p0 / 65536)
  if ku > 50000 then return nil end
  local offsets = {}
  for _, e in ipairs({{2, 0}, {4, 32}, {5, 64}, {6, 96}, {7, 128}}) do
    local v = w[e[1]]
    for b = 0, 31 do
      if floor(v / 2 ^ b) % 2 == 1 then
        if not WP_OFFSETS[e[2] + b] then return nil end
        offsets[#offsets + 1] = e[2] + b
      end
    end
  end
  return {index = idx, zone = zone, kineticUnits = ku, menuParams = floor(p0 / 4096) % 16, offsets = offsets}
end
function M.sg_riw(words) return floor(words[2] / 0x2000) % 2 == 1 end  -- p1 & 0x2000, as NavRouter decodes it

-- 0x056 Quest/Mission log part: type at 0x24, 32 data bytes at 0x04
function M.p056(d)
  if not M.size_ok(d, 0x26) then return nil end
  return {type = u16(d, 0x24), data = d:sub(0x04 + 1, 0x04 + 32)}
end

-- 0x008 Zone visited list: bit[384] at 0x04 (48 bytes)
function M.p008(d)
  if not M.size_ok(d, 0x04 + 48) then return nil end
  return {data = d:sub(0x04 + 1, 0x04 + 48)}
end

-- 0x062 Skills Update (fields.lua incoming 0x062, Windower libs/packets/fields.lua lines 3121-3138):
--   _junk1 char[124] at 0x04; combat_skill x 0x30 at 0x80 (u16: Level bit[15], Capped boolbit);
--   craft_skill x 0x0A at 0xE0, skill ids 0x30.. (48 Fishing .. 57 Synergy), each u16 with
--   Rank bit[5] (bits 0-4, res.synth_ranks id), Level bit[10] (bits 5-14), Capped boolbit (bit 15); _junk2 at 0xF4.
-- Bits are taken LSB first, as for every other bit field this addon decodes (see M.bit). Incoming only: never sent.
M.P062_SIZE = 0xF4
M.P062_CRAFT_FIRST = 0x30
function M.p062(d)
  if not M.size_ok(d, M.P062_SIZE) then return nil end
  local any = false                                 -- a buffer of zeros is not a skills packet (never report zeros)
  for o = 0x80, 0xF3, 2 do if u16(d, o) ~= 0 then any = true; break end end
  if not any then return nil end
  local crafts = {}
  for i = 0, 9 do
    local w = u16(d, 0xE0 + 2 * i)
    crafts[#crafts + 1] = {id = M.P062_CRAFT_FIRST + i, rank = bitfield(w, 0, 5), level = bitfield(w, 5, 10), capped = bitfield(w, 15, 1) == 1}
  end
  return {crafts = crafts}
end

-- 0x08E Alter Ego Points (incoming only; Windower/Lua PR #2594, PR #2542, atom0s/XiPackets 0x008E, LandSandBoat 0x08e;
-- verified in game 2026-12-18 against Scratcht's Alter Ego Points menu: raw level byte at 0x08+id is the exact menu level,
-- with NO +1 offset):
--   0x04 uint16  unspent Alter Ego Points (cap 1000)
--   0x06 uint16  padding
--   0x08 uint8[32]  upgrade level per id (ids 8..18 in use: Max HP, Max MP, STR..CHR, Combat Skills, Magic Skills)
--   0x28 uint16[32] points required for the next level per id
M.P08E_SIZE = 0x68
M.AEP_IDS = {8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18}
function M.aep_spent_for_level(level)
  local lv = tonumber(level) or 0
  if lv <= 0 then return 0 end
  local total = 0
  for i = 1, lv do total = total + floor((i - 1) / 10) + 1 end
  return total
end
function M.p08e(d)
  if not M.size_ok(d, M.P08E_SIZE) then return nil end
  local upgrades = {}
  for _, id in ipairs(M.AEP_IDS) do
    upgrades[id] = {id = id, level = u8(d, 0x08 + id), nextCost = u16(d, 0x28 + 2 * id)}
  end
  return {unspent = u16(d, 0x04), upgrades = upgrades}
end

-- 0x08F Celestite State (incoming only; Windower/Lua PR #2593, LandSandBoat 0x08f; verified in game 2026-12-18 against
-- Scratcht's Trust Ascension menu):
--   0x04 data[32]  256-bit owned bitfield, LSB first; bit n set => item id 0x72F0 + n (29424 + n)
--   0x24 data[20]  record 0 (unused by client)
--   0x38 + 20*(k-1)  sets k = 1..6 (Tank, Melee Fighter, Ranged Fighter, Offensive Caster, Healer, Support):
--     +0x00 uint8[10] slot levels (0 = locked, 1..15 = slot level)
--     +0x0A uint8[10] equipped Celestite index (0 = empty, >0 => item id 0x72F0 + index)
M.P08F_SIZE = 0xB0
M.CELESTITE_BASE_ID = 0x72F0
M.CELESTITE_SETS = {'Tank', 'Melee Fighter', 'Ranged Fighter', 'Offensive Caster', 'Healer', 'Support'}
function M.p08f(d)
  if not M.size_ok(d, M.P08F_SIZE) then return nil end
  local raw_bits = M.bits_set(d:sub(0x04 + 1, 0x04 + 32), 256)
  local owned = {}
  for _, b in ipairs(raw_bits) do if b > 0 then owned[#owned + 1] = b end end
  local sets = {}
  for k = 1, 6 do
    local base = 0x38 + 20 * (k - 1)
    local slots = {}
    for s = 1, 10 do
      slots[s] = {slot = s, level = u8(d, base + s - 1), celestiteIndex = u8(d, base + 10 + s - 1)}
    end
    sets[k] = {id = k, name = M.CELESTITE_SETS[k], slots = slots}
  end
  return {owned = owned, sets = sets}
end

-- Incoming 0x01D Inventory Finish (Windower 4 libs/packets/fields.lua): Flag @0x04 (0 = one bag finished updating,
-- 1 = finished loading all bags), Bag @0x05 (0x12 when Flag is 1), bag bits @0x08 for bags 0..17 (true = finished;
-- false does not necessarily mean unfinished). Read only.
M.P01D_SIZE = 0x0C
function M.p01d(d)
  if type(d) ~= 'string' or #d < 0x0B then return nil end
  local flag, bag = u8(d, 0x04), u8(d, 0x05)
  local done = {}
  for i = 0, 17 do
    local byte = u8(d, 0x08 + math.floor(i / 8))
    if math.floor(byte / 2 ^ (i % 8)) % 2 == 1 then done[i] = true end
  end
  if flag == 0 and bag <= 17 then done[bag] = true end
  return {flag = flag, bag = bag, all = (flag == 1), done = done}
end

return M
