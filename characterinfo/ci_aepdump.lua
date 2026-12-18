-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_aepdump.lua  TEMPORARY debug helper (working branch only): keeps the latest and a short ring of recent incoming
-- 0x08E (Alter Ego Points) and 0x08F (Celestite State) packets and formats //ci aepdump's text file.
-- Passive only: it reads packet bytes handed to it and never sends, injects or requests anything.
-- Layouts used for the preview are UNCONFIRMED until checked against the in-game menus:
--   0x08E: Windower/Lua PR #2594, PR #2542, atom0s/XiPackets world/server/0x008E, LandSandBoat s2c 0x08e
--   0x08F: Windower/Lua PR #2593, LandSandBoat s2c 0x08f (stub)
-- Pure Lua 5.1 apart from the optional name lookups passed in by the caller; testable offline.
local M = {}
local floor = math.floor

M.RING = 10                      -- recent packets kept per id
M.IDS = {[0x08E] = '0x08E', [0x08F] = '0x08F'}
M.P08E_SIZE = 0x68               -- XiPackets 0x008E: size 0x0068
M.P08F_SIZE = 4 + 32 + 20 + 6 * 20   -- 0xB0 = 176: header, Owned[32], record 0[20], 6 sets x 20

local function u8(d, o) return d:byte(o + 1) or 0 end
local function u16(d, o) return u8(d, o) + 256 * u8(d, o + 1) end

function M.hex(d)
  local t = {}
  for i = 1, #d do t[i] = string.format('%02X', d:byte(i)) end
  return table.concat(t, ' ')
end

-- hex dump with offsets (16 bytes per line), offsets count the 4-byte header like fields.lua
function M.hexdump(d)
  local out = {}
  for o = 0, #d - 1, 16 do
    local parts = {}
    for i = o, math.min(o + 15, #d - 1) do parts[#parts + 1] = string.format('%02X', d:byte(i + 1)) end
    out[#out + 1] = string.format('  %04X  %s', o, table.concat(parts, ' '))
  end
  return table.concat(out, '\n')
end

function M.new()
  return {loadedAt = nil, n = {[0x08E] = 0, [0x08F] = 0}, ring = {[0x08E] = {}, [0x08F] = {}}, other = {}}
end

-- Record one incoming packet. meta = {t = epoch, iso = text, zone = id, zoneName = text, loggedIn = bool, trigger = text}
function M.record(state, id, d, meta)
  if not M.IDS[id] or type(d) ~= 'string' then return false end
  meta = meta or {}
  local e = {seq = state.n[id] + 1, t = meta.t, iso = meta.iso, zone = meta.zone, zoneName = meta.zoneName,
    loggedIn = meta.loggedIn, len = #d, data = d, hex = M.hex(d)}
  state.n[id] = e.seq
  local r = state.ring[id]
  r[#r + 1] = e
  while #r > M.RING do table.remove(r, 1) end
  return true
end

local AEP_NAMES = {[8] = 'Max HP', [9] = 'Max MP', [10] = 'STR', [11] = 'DEX', [12] = 'VIT', [13] = 'AGI',
  [14] = 'INT', [15] = 'MND', [16] = 'CHR', [17] = 'Combat Skills', [18] = 'Magic Skills'}
M.AEP_NAMES = AEP_NAMES
local SET_NAMES = {'Tank', 'Melee Fighter', 'Ranged Fighter', 'Offensive Caster', 'Healer', 'Support'}
M.SET_NAMES = SET_NAMES

function M.preview_08e(d)
  local out = {}
  if #d < 8 then out[#out + 1] = '  (too short to preview)'; return table.concat(out, '\n') end
  out[#out + 1] = string.format('  unspent points (uint16 @0x04): %d      padding @0x06: %04X', u16(d, 0x04), u16(d, 0x06))
  out[#out + 1] = '  upgrades (level byte @0x08+id, next cost uint16 @0x28+2*id); PR #2594 says "the menu shows it plus 1" (unconfirmed):'
  out[#out + 1] = '    id  name             level byte  byte+1  next cost'
  local ids = {}
  for id = 0, 31 do
    local lv = (#d > 0x08 + id) and u8(d, 0x08 + id) or nil
    local cost = (#d > 0x28 + 2 * id + 1) and u16(d, 0x28 + 2 * id) or nil
    if AEP_NAMES[id] or (lv and lv ~= 0) or (cost and cost ~= 0) then ids[#ids + 1] = id end
  end
  for _, id in ipairs(ids) do
    local lv = (#d > 0x08 + id) and u8(d, 0x08 + id) or nil
    local cost = (#d > 0x28 + 2 * id + 1) and u16(d, 0x28 + 2 * id) or nil
    out[#out + 1] = string.format('    %2d  %-16s %10s  %6s  %9s', id, AEP_NAMES[id] or ('(unused id ' .. id .. ')'),
      lv and tostring(lv) or '-', lv and tostring(lv + 1) or '-', cost and tostring(cost) or '-')
  end
  return table.concat(out, '\n')
end

-- itemName(itemId) -> name or nil (optional)
function M.preview_08f(d, itemName)
  local out = {}
  if #d < 4 + 32 then out[#out + 1] = '  (too short to preview)'; return table.concat(out, '\n') end
  local owned = {}
  for n = 0, 255 do
    local b = u8(d, 0x04 + floor(n / 8))
    if floor(b / 2 ^ (n % 8)) % 2 == 1 then
      local iid = 0x72F0 + n
      local nm = itemName and itemName(iid)
      owned[#owned + 1] = string.format('%d%s', iid, nm and (' ' .. nm) or '') .. string.format(' (bit %d)', n)
    end
  end
  out[#out + 1] = '  owned bitfield @0x04 (bit n = item 0x72F0+n): ' .. (#owned == 0 and 'none set' or table.concat(owned, ', '))
  local rec0 = {}
  for i = 0, 19 do rec0[#rec0 + 1] = string.format('%02X', u8(d, 0x24 + i)) end
  out[#out + 1] = '  record 0 @0x24 (client never reads it): ' .. table.concat(rec0, ' ')
  out[#out + 1] = '  sets @0x38 + 20*(k-1): 10 slot bytes, then 10 equipped indexes (item 0x72F0+index, 0 = empty)'
  for k = 1, 6 do
    local base = 0x38 + 20 * (k - 1)
    if #d <= base + 19 then out[#out + 1] = string.format('    set %d %s: (packet ends before this set)', k, SET_NAMES[k]); break end
    local lv, eq = {}, {}
    for s = 0, 9 do lv[#lv + 1] = tostring(u8(d, base + s)) end
    for s = 0, 9 do
      local idx = u8(d, base + 10 + s)
      if idx == 0 then eq[#eq + 1] = '-'
      else local nm = itemName and itemName(0x72F0 + idx); eq[#eq + 1] = tostring(idx) .. (nm and (' ' .. nm) or (' (item ' .. (0x72F0 + idx) .. ')')) end
    end
    out[#out + 1] = string.format('    set %d %-16s slot bytes: %s', k, SET_NAMES[k], table.concat(lv, ' '))
    out[#out + 1] = string.format('      %-22s equipped:   %s', '', table.concat(eq, ' | '))
  end
  if #d > M.P08F_SIZE then out[#out + 1] = string.format('  (%d bytes after offset 0x%X)', #d - M.P08F_SIZE, M.P08F_SIZE) end
  return table.concat(out, '\n')
end

local function where(e)
  local z = e.zone and tostring(e.zone) or '?'
  if e.zoneName then z = z .. ' ' .. e.zoneName end
  return z
end

-- Full text of aep_dump.txt. opts = {version, generatedIso, itemName, charName}
function M.render(state, opts)
  opts = opts or {}
  local L = {}
  local function add(s) L[#L + 1] = s end
  add('CharacterInfo //ci aepdump - temporary read-only capture of incoming 0x08E (Alter Ego Points) and 0x08F (Celestite State)')
  add('addon version: ' .. tostring(opts.version) .. ' (debug build on a working branch)')
  add('generated: ' .. tostring(opts.generatedIso))
  add('recording since addon load: ' .. tostring(state.loadedIso))
  if opts.charName then add('character: ' .. tostring(opts.charName)) end
  add('nothing was sent to the server for this capture; only incoming packets were recorded.')
  add('')
  for _, id in ipairs({0x08E, 0x08F}) do
    local name = M.IDS[id]
    local r = state.ring[id]
    local expect = id == 0x08E and M.P08E_SIZE or M.P08F_SIZE
    add(string.rep('=', 78))
    add(string.format('%s %s: seen %d time(s) since load; %d kept (last %d)', name,
      id == 0x08E and 'Alter Ego Points' or 'Celestite State', state.n[id], #r, M.RING))
    add(string.format('expected length incl. 4-byte header: %d (0x%X)', expect, expect))
    if #r == 0 then add('  none received since the addon was loaded.') end
    for _, e in ipairs(r) do
      add('')
      add(string.format('-- %s #%d  at %s  zone %s  length %d bytes%s%s', name, e.seq, tostring(e.iso), where(e), e.len,
        e.len ~= expect and '  (DIFFERS from expected)' or '', e.loggedIn == false and '  (not logged in)' or ''))
      add(M.hexdump(e.data))
      add('  raw hex: ' .. e.hex)
      add('  decoded preview (layout unconfirmed):')
      if id == 0x08E then add(M.preview_08e(e.data)) else add(M.preview_08f(e.data, opts.itemName)) end
    end
    add('')
  end
  add(string.rep('=', 78))
  add('Compare the latest previews with the in-game menus: Main Menu -> Profile -> Alter Ego Points, and')
  add('Main Menu -> Status -> Trust Ascension (each combat type).')
  return table.concat(L, '\n') .. '\n'
end

-- Short chat lines for //ci aepdump
function M.summary(state)
  local lines = {}
  for _, id in ipairs({0x08E, 0x08F}) do
    local r = state.ring[id]
    local last = r[#r]
    if last then
      lines[#lines + 1] = string.format('aepdump: %s seen %d time(s), last %d bytes at %s, zone %s', M.IDS[id], state.n[id], last.len, tostring(last.iso), where(last))
    else
      lines[#lines + 1] = string.format('aepdump: %s not seen since the addon was loaded', M.IDS[id])
    end
  end
  return lines
end

return M
