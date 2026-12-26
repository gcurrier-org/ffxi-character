-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
--[[
CharacterInfo (Windower 4 addon) - exports one character's data as JSON files for the FFXI Character Info site.
Spec: CharacterInfo data spec v0.2 (schemaVersion "0.2"). Commands: //ci (long form //characterinfo).
Writes ONLY: <output_root>/characters.json and <output_root>/<Name>-data/{known section files, bags/<bag>.json}
plus its own settings/caches under this addon's data/ folder (and data/trace.log while debug = true). It creates an
empty <Name>-data/notes/ for the site but never writes in it; never touches site/, never deletes data files.
Missing folders are made with one Windows mkdir via os.execute (windower.create_dir hangs the client for these paths).
No automation: the only packets it ever sends are the client's own menu-style info requests (0x061 char stats,
0x10F/0x115 currency lists) and only while allow_packet_requests = true. With auto_checkparam (or //ci checkparam) it
types the game's own "/checkparam <me>" command once after the login delay and after a job change; its result lines are
read from incoming 0x029 and hidden from the chat log. Craft ranks (0.2.4, 0x062), Alter Ego Points (0.3.0, 0x08E) and Celestite (0.3.0, 0x08F)
are only read from incoming packets; nothing is sent for them. Since 0.4.0 it also appends the main/sub job to <Name>-data/job_history.json
on login and on a job change (read from Windower's own player data; nothing is sent), so the site can tell which job a past fight was played on, and,
only after //ci log on, saves every chat/battle line (from the incoming text event, nothing is blocked or sent) to <Name>-data/logs/<Name>_YYYY.MM.DD.log. It never reads or logs credentials,
and it never exports the server id, account data or the character's entity id.
]]
_addon.name = 'CharacterInfo'
_addon.author = 'FFXI Character Info contributors'
_addon.version = '0.6.0'
_addon.commands = {'ci', 'characterinfo'}

---------------------------------------------------------------- debug trace (data/trace.log, only with debug = true)
-- Lines logged before the settings are loaded are buffered; trace_start() then writes them (debug on) or drops them.
-- trace.log is truncated on every load and capped at TRACE_MAX_LINES. With debug off nothing is wrapped or written.
-- A debug change takes effect on the next load (//lua r characterinfo).
local TRACE_MAX_LINES = 5000
local trace_on, trace_buf, trace_lines = nil, {}, 0
local trace_path = windower.addon_path .. 'data/trace.log'
local function crumb(s)
  if trace_on == false then return end
  local line = os.date('%H:%M:%S ') .. string.format('%.3f ', os.clock()) .. tostring(s) .. '\n'
  if trace_on == nil then trace_buf[#trace_buf + 1] = line; return end
  trace_lines = trace_lines + 1
  if trace_lines > TRACE_MAX_LINES then
    if trace_lines == TRACE_MAX_LINES + 1 then line = '... trace capped at ' .. TRACE_MAX_LINES .. ' lines\n' else return end
  end
  local f = io.open(trace_path, 'a')
  if f then f:write(line); f:close() end
end
-- debug only: log registrations and the first calls of events, scheduled jobs and a few Windower functions
local function install_trace_wrappers(pk)
  local function pack(...) return {n = select('#', ...), ...} end
  local function wrap(tbl, key, label, lim, fmt)
    if type(tbl) ~= 'table' or type(tbl[key]) ~= 'function' then return end
    local orig, c = tbl[key], 0
    pcall(function()
      tbl[key] = function(...)
        c = c + 1
        local show = c <= lim
        if show then crumb(label .. ' #' .. c .. ' call' .. (fmt and fmt(...) or '')) end
        local r = pack(orig(...))
        if show then crumb(label .. ' #' .. c .. ' ret') end
        return unpack(r, 1, r.n)
      end
    end)
  end
  local LIMIT = {['incoming chunk'] = 20, ['outgoing chunk'] = 5, ['prerender'] = 3, ['postrender'] = 3}
  local counts, reg = {}, windower.register_event
  windower.register_event = function(...)
    local a = pack(...)
    local fn, names = a[a.n], {}
    for i = 1, a.n - 1 do names[#names + 1] = tostring(a[i]) end
    local label = table.concat(names, ',')
    local lim = LIMIT[label] or 5
    crumb('register_event ' .. label)
    if type(fn) == 'function' then
      a[a.n] = function(...)
        counts[label] = (counts[label] or 0) + 1
        local c = counts[label]
        if c <= lim then
          local extra = ''
          if label == 'incoming chunk' or label == 'outgoing chunk' then
            local id, data = ...
            extra = string.format(' id=0x%03X len=%d', tonumber(id) or -1, type(data) == 'string' and #data or -1)
          end
          crumb('event ' .. label .. ' #' .. c .. ' begin' .. extra)
        end
        local r = pack(fn(...))
        if c <= lim then crumb('event ' .. label .. ' #' .. c .. ' end') end
        return unpack(r, 1, r.n)
      end
    end
    return reg(unpack(a, 1, a.n))
  end
  wrap(windower, 'add_to_chat', 'add_to_chat', 30, function(_, m) return ' ' .. tostring(m):sub(1, 100) end)
  wrap(windower, 'dir_exists', 'dir_exists', 40, function(p) return ' ' .. tostring(p) end)
  wrap(windower.ffxi, 'get_info', 'ffxi.get_info', 10)
  wrap(windower.ffxi, 'get_player', 'ffxi.get_player', 10)
  wrap(windower.ffxi, 'get_items', 'ffxi.get_items', 10, function(a, b) return ' ' .. tostring(a) .. ' ' .. tostring(b) end)
  wrap(windower.packets, 'last_incoming', 'packets.last_incoming', 10, function(id) return ' ' .. tostring(id) end)
  wrap(pk, 'inject', 'packets.inject', 10)
  if type(coroutine.schedule) == 'function' then
    local sched, sc = coroutine.schedule, 0
    coroutine.schedule = function(fn, secs)
      sc = sc + 1
      local id = sc
      if id <= 30 then crumb('schedule #' .. id .. ' in ' .. tostring(secs) .. 's') end
      return sched(function(...)
        if id <= 30 then crumb('scheduled #' .. id .. ' run') end
        local r = pack(fn(...))
        if id <= 30 then crumb('scheduled #' .. id .. ' done') end
        return unpack(r, 1, r.n)
      end, secs)
    end
  end
end
local function trace_start(on, pk)   -- once, right after the settings are loaded
  trace_on = on == true
  if trace_on then
    local f = io.open(trace_path, 'w')   -- truncate: one load per file
    if f then f:write(table.concat(trace_buf)); f:close() end
    trace_lines = #trace_buf
    install_trace_wrappers(pk)
    crumb('trace on')
  end
  trace_buf = nil
end
crumb('---- characterinfo.lua top')

crumb('require config')
local config = require('config')
crumb('require config done')
crumb('require resources')
local res = require('resources')
crumb('require resources done')
crumb('require packets')
local has_packets, packets = pcall(require, 'packets')
crumb('require packets done')
crumb('require extdata')
local has_extdata, extdata = pcall(require, 'extdata')
crumb('require extdata done')
crumb('require slips')
local has_slips, slips = pcall(require, 'slips')
crumb('require slips done')
crumb('require ci_json')
local J = require('ci_json')
crumb('require ci_json done')
crumb('require ci_io')
local IO = require('ci_io')
crumb('require ci_io done')
crumb('require ci_time')
local T = require('ci_time')
crumb('require ci_time done')
crumb('require ci_decode')
local D = require('ci_decode')
crumb('require ci_decode done')
crumb('require ci_build')
local B = require('ci_build')
crumb('require ci_build done')
crumb('require ci_store')
local S = require('ci_store')
crumb('require ci_store done')
local JH = require('ci_jobhistory')
local JL = require('ci_logger')
local ING = require('ci_ingest')

---------------------------------------------------------------- settings
local SECTION_ORDER = {'status', 'profile_stats', 'skills', 'equipment', 'merits', 'job_points', 'currencies',
  'weaponskills', 'abilities', 'key_items', 'spells', 'trusts', 'alter_ego_points', 'celestite', 'storage_slips', 'missions', 'quests', 'travel'}
local defaults = {
  output_root = '../FFXI-Character',      -- relative to windower_path (=> sibling of Windower4) or absolute
  auto_update_zone = true, auto_update_login = true, auto_update_job_change = true,
  zone_debounce_seconds = 3, zone_fallback_seconds = 12, job_change_delay_seconds = 4, packet_debounce_seconds = 4,
  bag_retry_count = 3, bag_retry_delay_seconds = 3,
  pretty_print = true,
  allow_packet_requests = true,           -- 2026-11-28: menu-style requests allowed, default ON (spec draft said false)
  currency_request_minutes = 30,          -- zone-change currency request throttle (0 = never on zone change)
  request_wait_seconds = 2,               -- automatic updates: wait for the requested packets before writing
  request_timeout_seconds = 6,            -- //ci update: longest wait for the game's answer to the stats/currency request (writes sooner once both arrive)
  capture_minutes = 30,                   -- //ci capture on: auto-off after this many minutes
  waypoint_menu_ids = '',                 -- OPTIONAL extra Waypoint menu ids (comma list). Empty = built-in defaults only (5000-5008, 10121); never needed
  visited_zones_verified = false,         -- ignored since 0.2.2: bit n = zone id n is cited from XiPackets 0x0008 / LandSandBoat, zone ids are always written
  maw_inference = true,
  import_fullstatdump_cache = true,       -- fill missing 0x056 mission/quest parts from FullStatDump's own cache file (read-only, never overrides live data)
  announce_auto_updates = false,          -- true: one summary line after automatic updates too
  auto_checkparam = true,                 -- send /checkparam <me> once after the login delay and after a job change (debounced); result lines hidden from chat
  login_delay = 15,                       -- seconds after login / load while logged in before ANY active work (dirs, writes, flushes, requests); packets are buffered meanwhile
  chat_log = JL.DEFAULT,
  ingest_enabled = ING.DEFAULT_ENABLED,
  ingest_url = ING.DEFAULT_URL,
  ingest_timeout = ING.DEFAULT_TIMEOUT,                  -- 0.4.0: //ci log on|off. Saves every chat/battle line to <Name>-data/logs/<Name>_YYYY.MM.DD.log (Battle Stats reads it). Off until enabled.
  debug = false,
  sections = {bags = true},
}
for _, k in ipairs(SECTION_ORDER) do defaults.sections[k] = true end
local settings = config.load(defaults)
trace_start(settings.debug, has_packets and packets or nil)
crumb('settings loaded debug=' .. tostring(settings.debug) .. ' requests=' .. tostring(settings.allow_packet_requests) .. ' login=' .. tostring(settings.auto_update_login) .. ' zone=' .. tostring(settings.auto_update_zone))

local function chat(msg, color) windower.add_to_chat(color or 207, '[CharacterInfo] ' .. msg) end
local function dbg(msg) if settings.debug then chat(msg, 160) end end
local function later(secs, fn) coroutine.schedule(fn, secs) end
local active = false      -- false during the login_delay window (and before login): no dirs, writes, flushes or requests

---------------------------------------------------------------- paths (forward slashes; Windows accepts them)
local function normalize(p)
  p = p:gsub('\\', '/')
  local drive, rest = p:match('^(%a:)(.*)$')
  local lead = drive or ''
  if not drive then rest = p end
  local abs = rest:sub(1, 1) == '/'
  local parts = {}
  for seg in rest:gmatch('[^/]+') do
    if seg == '..' then if #parts > 0 and parts[#parts] ~= '..' then parts[#parts] = nil else parts[#parts + 1] = seg end
    elseif seg ~= '.' then parts[#parts + 1] = seg end
  end
  return lead .. (abs and '/' or '') .. table.concat(parts, '/')
end
local function output_root()
  local r = tostring(settings.output_root or defaults.output_root):gsub('\\', '/')
  if not (r:match('^%a:/') or r:match('^/')) then r = windower.windower_path:gsub('\\', '/') .. '/' .. r end
  return normalize(r)
end
-- Folder creation: windower.create_dir never returns for folders under output_root (seen 2026-11-29, both with and
-- without a trailing slash), so it is NOT used. Missing folders are made by one Windows "mkdir" (creates parents) per
-- batch, run through os.execute (cmd /c). That blocks the game thread until cmd exits and shows a console window
-- briefly; it only runs when a folder is actually missing. Each folder is tried at most once per session; a failure
-- is reported once in chat and every write that needs that folder is skipped.
local dir_tried, dir_failed = {}, {}
local function make_dirs(list)             -- list of absolute forward-slash paths; true when all exist afterwards
  local todo, parts = {}, {}
  for _, p in ipairs(list) do
    if not dir_tried[p] and not windower.dir_exists(p) then
      dir_tried[p] = true
      todo[#todo + 1] = p
      parts[#parts + 1] = 'mkdir "' .. p:gsub('/', '\\') .. '" 2>nul'
    end
  end
  if #todo > 0 then
    local cmd = table.concat(parts, ' & ')
    crumb('os.execute try: ' .. cmd)
    local ok, rc = false, 'os.execute not available'
    if type(os) == 'table' and type(os.execute) == 'function' then ok, rc = pcall(os.execute, cmd) end
    crumb('os.execute back ok=' .. tostring(ok) .. ' rc=' .. tostring(rc))
    local failed = {}
    for _, p in ipairs(todo) do
      local made = windower.dir_exists(p)
      crumb('dir check ' .. p .. ' exists=' .. tostring(made))
      if not made then dir_failed[p] = true; failed[#failed + 1] = (p:gsub('/', '\\')) end
    end
    if #failed > 0 then
      chat('cannot create folder' .. (#failed > 1 and 's ' or ' ') .. table.concat(failed, ', ') .. ' - please create ' .. (#failed > 1 and 'them' or 'it') .. ' by hand, then //lua r characterinfo', 123)
    end
  end
  for _, p in ipairs(list) do if not windower.dir_exists(p) then return false end end
  return true
end
local function mkdirs(path)
  crumb('mkdirs ' .. tostring(path))
  return make_dirs({path})
end
local function file_exists(p) local f = io.open(p, 'rb'); if f then f:close(); return true end return false end
local function read_file(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local addon_data = (windower.addon_path:gsub('\\', '/')) .. 'data/'

---------------------------------------------------------------- per-character state
local ch = nil            -- {name, key, dir, state, s056, manifest = {key -> rec}}
local pending = {}        -- packets seen before the character is known: id/type -> {hex, t}
local function cache_paths(key) return addon_data .. '_cache/' .. key .. '_056.lua', addon_data .. '_cache/' .. key .. '_state.lua' end
local function section_path(sec) return sec .. '.json' end
local function bag_path(api) return 'bags/' .. api .. '.json' end
local function all_known_rel()
  local l = {'manifest.json', 'job_history.json'}
  for _, s in ipairs(SECTION_ORDER) do l[#l + 1] = section_path(s) end
  for id = 0, 17 do if res.bags[id] then l[#l + 1] = bag_path(res.bags[id].api) end end
  return l
end

local function save_cache()
  if not ch then return end
  local p056, pst = cache_paths(ch.key)
  if not mkdirs(addon_data .. '_cache') then return end
  local st = {}
  for k, v in pairs(ch.state) do if k ~= 'p056' then st[k] = v end end
  IO.write_atomic(p056, S.serialize({types = ch.state.p056 or {}}, 'CharacterInfo 0x056 cache (hex of the 32 data bytes per type)'))
  IO.write_atomic(pst, S.serialize(st, 'CharacterInfo state cache (raw packet hex, travel blocks, WS samples)'))
end

local function iso_to_time(s)   -- '2026-11-28T01:20:03+01:00' -> epoch (pure arithmetic, no local-zone guessing)
  if type(s) ~= 'string' then return nil end
  local Y, Mo, Dd, h, mi, se, rest = s:match('^(%d%d%d%d)-(%d%d)-(%d%d)T(%d%d):(%d%d):(%d%d)%.?%d*(.*)$')
  if not Y then return nil end
  local off = 0
  if rest ~= 'Z' then
    local sg, oh, om = rest:match('^([%+%-])(%d%d):(%d%d)$')
    if not sg then return nil end
    off = (tonumber(oh) * 3600 + tonumber(om) * 60) * (sg == '-' and -1 or 1)
  end
  local y, m, d = tonumber(Y), tonumber(Mo), tonumber(Dd)
  if m <= 2 then y = y - 1 end                       -- days from civil (H. Hinnant)
  local era = math.floor(y / 400)
  local yoe = y - era * 400
  local mp = (m + 9) % 12
  local doy = math.floor((153 * mp + 2) / 5) + d - 1
  local doe = yoe * 365 + math.floor(yoe / 4) - math.floor(yoe / 100) + doy
  local days = era * 146097 + doe - 719468
  return days * 86400 + tonumber(h) * 3600 + tonumber(mi) * 60 + tonumber(se) - off
end

local function recover_from_json(dir, state)   -- cache missing: rebuild travel blocks + WS samples from our own files
  local tr = J.decode(read_file(dir .. '/travel.json') or '')
  if type(tr) == 'table' then
    state.travel = state.travel or {}
    local function arr(a) local t = {}; if type(a) == 'table' and a ~= J.null then for i, v in ipairs(a) do t[i] = v end end return t end
    local function words(raw) if type(raw) ~= 'table' or raw == J.null or #raw ~= 8 then return nil end local w = {}; for i, h in ipairs(raw) do w[i] = tonumber(h:sub(3), 16) end return w end
    local hp, sg, wp, mw, vz = tr.homePoints, tr.survivalGuides, tr.waypoints, tr.maws, tr.visitedZones
    if type(hp) == 'table' and hp.status == 'ok' then state.travel.hp = {idx = arr(hp.registeredIndexes), words = words(hp.raw), t = iso_to_time(hp.capturedAt)} end
    if type(sg) == 'table' and sg.status == 'ok' then
      state.travel.sg = {off = arr(sg.registeredOffsets), words = words(sg.raw), t = iso_to_time(sg.capturedAt)}
      if sg.rhapsodyInWhite ~= J.null then state.travel.sg.riw = sg.rhapsodyInWhite end
    end
    if type(wp) == 'table' and wp.status == 'ok' and wp.raw ~= J.null then state.travel.wp = {menu = wp.menuId, words = words(wp.raw), off = (type(wp.registeredOffsets) == 'table' and wp.registeredOffsets ~= J.null) and arr(wp.registeredOffsets) or nil, t = iso_to_time(wp.capturedAt)} end
    if type(mw) == 'table' and mw.status == 'ok' then
      local m = {opened = {}, add = {}, remove = {}, abysseaAdd = {}, abysseaRemove = {}, source = mw.source, t = iso_to_time(mw.capturedAt)}
      for _, z in ipairs(arr(mw.openedZoneIds)) do m.opened[z] = true end
      if type(mw.abysseaOpenedIds) == 'table' and mw.abysseaOpenedIds ~= J.null then
        m.abyssea = {}; for _, z in ipairs(arr(mw.abysseaOpenedIds)) do m.abyssea[z] = true end
      end
      if type(mw.manual) == 'table' then
        for _, z in ipairs(arr(mw.manual.add)) do m.add[z] = true end
        for _, z in ipairs(arr(mw.manual.remove)) do m.remove[z] = true end
        for _, z in ipairs(arr(mw.manual.abysseaAdd)) do m.abysseaAdd[z] = true end
        for _, z in ipairs(arr(mw.manual.abysseaRemove)) do m.abysseaRemove[z] = true end
      end
      state.travel.maws = m
    end
    if type(vz) == 'table' and vz.status == 'ok' and type(vz.raw) == 'string' then state.travel.visited = {hex = vz.raw, t = iso_to_time(vz.capturedAt)} end
  end
  local ws = J.decode(read_file(dir .. '/weaponskills.json') or '')
  if type(ws) == 'table' and type(ws.weaponTypes) == 'table' then
    state.ws = {}
    for _, w in ipairs(ws.weaponTypes) do
      local ids = {}; for i, v in ipairs(w.weaponSkillIds or {}) do ids[i] = v end
      state.ws[w.skillId] = {ids = ids, t = iso_to_time(w.sampledAt)}
    end
  end
end

-- Mission/quest parts only arrive in a burst when you zone in. If the addon is loaded after that, FullStatDump's cache file
-- (addons/fullstatdump/data/<Name>_056_cache.lua, full 40-byte packets per part type) is read once (read-only) to fill the parts we
-- do not have yet. Parts received live always win; seeded parts keep FullStatDump's own capture time.
local function seed_p056_from_fullstatdump(c)
  if settings.import_fullstatdump_cache == false then return 0 end
  local v = S.load_sandboxed((windower.windower_path:gsub('\\', '/')) .. 'addons/fullstatdump/data/' .. c.name .. '_056_cache.lua')
  if type(v) ~= 'table' or type(v.types) ~= 'table' then return 0 end
  if v.char ~= nil and tostring(v.char):lower() ~= c.key then return 0 end
  local n = 0
  for ty, e in pairs(v.types) do
    if type(ty) == 'number' and type(e) == 'table' and type(e.hex) == 'string' and #e.hex == 80 and e.hex:match('^%x+$')
       and e.hex:sub(1, 2):lower() == '56' and tonumber(e.hex:sub(73, 74), 16) + 256 * tonumber(e.hex:sub(75, 76), 16) == ty
       and c.state.p056[ty] == nil then
      c.state.p056[ty] = {hex = e.hex:sub(9, 72):lower(), t = (type(e.ts) == 'number' and e.ts) or (type(v.saved) == 'number' and v.saved) or os.time(), seeded = true}
      n = n + 1
    end
  end
  return n
end

local function init_char(name)
  crumb('init_char start ' .. tostring(name))
  if type(name) ~= 'string' or not name:match('^%a+$') then return nil end   -- FFXI names are letters only: no path tricks
  if ch and ch.name == name then return ch end
  if ch then save_cache() end
  local key = name:lower()
  local root = output_root()
  local c = {name = name, key = key, root = root, dir = root .. '/' .. name .. '-data', manifest = {}, state = {}}
  -- recover interrupted writes for every file we own
  crumb('init_char recover characters.json root=' .. tostring(root))
  IO.recover(root .. '/characters.json')
  crumb('init_char recover data files')
  for _, rel in ipairs(all_known_rel()) do IO.recover(c.dir .. '/' .. rel) end
  local p056, pst = cache_paths(key)
  crumb('init_char recover caches')
  IO.recover(p056); IO.recover(pst)
  crumb('init_char read state cache')
  local st = S.load_sandboxed(pst)
  if type(st) == 'table' then c.state = st end
  crumb('init_char read 056 cache (state ok=' .. tostring(type(st) == 'table') .. ')')
  local t056 = S.load_sandboxed(p056)
  c.state.p056 = (type(t056) == 'table' and type(t056.types) == 'table') and t056.types or {}
  crumb('init_char 056 cache read done')
  if type(st) ~= 'table' then recover_from_json(c.dir, c.state) end
  crumb('init_char fullstatdump probe')
  c.seeded056 = seed_p056_from_fullstatdump(c)
  crumb('init_char read manifest (seeded=' .. tostring(c.seeded056) .. ')')
  local man = J.decode(read_file(c.dir .. '/manifest.json') or '')
  if type(man) == 'table' and type(man.files) == 'table' then
    for _, f in ipairs(man.files) do if type(f) == 'table' and type(f.key) == 'string' then c.manifest[f.key] = {path = f.path, updatedAt = f.updatedAt, status = f.status} end end
  end
  for k, v in pairs(pending) do
    if k == 'p056' then for ty, e in pairs(v) do c.state.p056[ty] = e end else c.state[k] = v end
  end
  pending = {}
  ch = c
  dbg('character ' .. name .. ' -> ' .. c.dir)
  crumb('init_char end')
  return c
end
local function ensure_char()
  local info = windower.ffxi.get_info()
  if not info or not info.logged_in then return nil end
  local p = windower.ffxi.get_player()
  return p and init_char(p.name)
end

---------------------------------------------------------------- dirty sections + one-shot flush timer
local dirty, dirty_bags = {}, {}       -- dirty_bags[id] = true, or dirty_bags.all = true
local flush_token, flush_trigger = 0, nil
local zone_wait = nil                   -- {seq, got056}
local zone_seq = 0
local TRIGGER_RANK = {packet = 1, job_change = 2, zone = 3, load = 4, login = 4, manual = 5}
local function mark(list, bags)
  for _, s in ipairs(list) do dirty[s] = true end
  if bags == true then dirty_bags.all = true elseif type(bags) == 'number' then dirty_bags[bags] = true end
end
local function mark_all() mark(SECTION_ORDER, true) end
local write_dirty
local function schedule_flush(delay, trigger)
  if not flush_trigger or TRIGGER_RANK[trigger] > TRIGGER_RANK[flush_trigger] then flush_trigger = trigger end
  if not active then return end               -- login window: sections stay marked dirty, flushed when the window ends
  flush_token = flush_token + 1
  local tok = flush_token
  if delay <= 0 then write_dirty() else later(delay, function() if tok == flush_token then write_dirty() end end) end
end

local function load_user_names()   -- optional hand corrections, sandboxed Lua data file; wins over the bundled tables
  local v = S.load_sandboxed(addon_data .. 'name_overrides.lua')
  if type(v) == 'table' then return v end
  return nil
end
local function build_ctx(trigger)
  local function items(a, b)
    if a == nil then return windower.ffxi.get_items() elseif b == nil then return windower.ffxi.get_items(a) end
    return windower.ffxi.get_items(a, b)
  end
  return {res = res, J = J, iso = T.iso, version = _addon.version, trigger = trigger, now = os.time(),
    char = {name = ch.name, key = ch.key}, player = windower.ffxi.get_player(), info = windower.ffxi.get_info(),
    items = items, spells = windower.ffxi.get_spells(), key_items = windower.ffxi.get_key_items(),
    abilities = windower.ffxi.get_abilities(), extdata = has_extdata and extdata or nil, slips = has_slips and slips or nil, state = ch.state, live_seen = live_seen, settings = settings,
    user_names = load_user_names(),
    prev_ids = function(sec, key)   -- ids already on disk, so a partial get_spells() never replaces a fuller list
      local old = J.decode(read_file(ch.dir .. '/' .. section_path(sec)) or '')
      return type(old) == 'table' and old[key] or nil
    end}
end
local function encode(doc) return J.encode(doc, settings.pretty_print and '  ' or nil) end
local ingest = ING.new({
  enabled = function() return settings.ingest_enabled ~= false end,
  url = function() return settings.ingest_url or ING.DEFAULT_URL end,
  timeout = function() return tonumber(settings.ingest_timeout) or ING.DEFAULT_TIMEOUT end,
  now = os.clock,
  encode_json = function(doc) return J.encode(doc) end,
})
local function write_doc(rel, key, doc, status)
  local body = encode(doc)
  local path = ch.dir .. '/' .. rel
  local ok, err = IO.write_atomic(path, body)
  if not ok then chat('write failed: ' .. rel .. ' (' .. tostring(err) .. ')', 123); return false end
  ch.manifest[key] = {path = rel, updatedAt = doc.updatedAt, status = status or 'ok'}
  if ch and ch.key then ingest.push_snapshot(ch.key, ch.name, key, doc, doc.updatedAt) end
  return true
end

-- job_history.json (0.4.0): append-only; own file, not a manifest section. Returns true when an entry was written.
-- 'login' (login window over, also after //lua reload) and 'job_change'. The first entry is always kept; later ones only when the main
-- or sub job differs from the last entry, so a login with unchanged jobs adds nothing. An unreadable existing file is never overwritten.
local jobhist_warned = false
local function record_jobs(trigger, p)
  if not ch then return false end
  p = p or windower.ffxi.get_player()
  local entry = JH.make_entry(J, res, T.iso(os.time()), p, trigger)
  if not entry then crumb('job_history: main job not known yet (' .. trigger .. ')'); return false end
  if not mkdirs(ch.dir) then return false end
  local status, err = JH.record({J = J, path = ch.dir .. '/job_history.json', read_file = read_file, write_atomic = IO.write_atomic, encode = encode,
    header = function() return B.header(build_ctx(trigger), JH.SECTION) end, entry = entry})
  if status == 'unreadable' then
    if not jobhist_warned then jobhist_warned = true; chat('job_history.json is not readable; left as it is', 123) end
    return false
  elseif status == 'failed' then chat('write failed: job_history.json (' .. tostring(err) .. ')', 123); return false
  elseif status == 'unchanged' then crumb('job_history: no change (' .. trigger .. ')'); return false end
  dbg('job_history: ' .. entry.mainJob.abbr .. entry.mainJob.level .. '/' .. (type(entry.subJob) == 'table' and (entry.subJob.abbr .. entry.subJob.level) or '-') .. ' (' .. trigger .. ')')
  return true
end

local function write_index(trigger)
  local files = J.array({})
  local order = {}
  for _, s in ipairs(SECTION_ORDER) do order[#order + 1] = {s, section_path(s)} end
  for id = 0, 17 do if res.bags[id] then order[#order + 1] = {'bag.' .. res.bags[id].api, bag_path(res.bags[id].api)} end end
  for _, o in ipairs(order) do
    local r = ch.manifest[o[1]]
    if r and file_exists(ch.dir .. '/' .. o[2]) and type(r.updatedAt) == 'string' then
      files[#files + 1] = {key = o[1], path = o[2], schemaVersion = B.VERSION_SCHEMA, updatedAt = r.updatedAt, status = r.status or 'ok'}
    end
  end
  local ctx = build_ctx(trigger)
  local man = B.header(ctx, 'manifest'); man.files = files
  local ok = IO.write_atomic(ch.dir .. '/manifest.json', encode(man))
  if not ok then chat('write failed: manifest.json', 123); return end
  -- characters.json: merge our entry into the existing index (other characters are kept as they are)
  local st = B.status(ctx)
  local idx_path = ch.root .. '/characters.json'
  local old = J.decode(read_file(idx_path) or '')
  local list = {}
  if type(old) == 'table' and type(old.characters) == 'table' then
    for _, e in ipairs(old.characters) do if type(e) == 'table' and e.key ~= ch.key then list[#list + 1] = e end end
  end
  local mine
  if st then
    mine = {key = ch.key, name = ch.name, dataDir = ch.name .. '-data', manifest = ch.name .. '-data/manifest.json',
      mainJob = st.mainJob, subJob = st.subJob, itemLevel = st.itemLevel, updatedAt = man.updatedAt}
  elseif type(old) == 'table' and type(old.characters) == 'table' then
    for _, e in ipairs(old.characters) do if type(e) == 'table' and e.key == ch.key then mine = e end end
  end
  if mine then list[#list + 1] = mine end
  table.sort(list, function(a, b) return tostring(a.key) < tostring(b.key) end)
  local doc = {schemaVersion = B.VERSION_SCHEMA, section = 'characters', updatedAt = man.updatedAt,
    generator = {addon = 'CharacterInfo', version = _addon.version}, characters = J.array(list)}
  if not IO.write_atomic(idx_path, encode(doc)) then chat('write failed: characters.json', 123) end
end

local bag_attempt = 0
-- One summary line per update (manual updates always, automatic ones only with announce_auto_updates). No "waiting" notices.
local report = nil          -- {wrote = {sections}, bags = n, issues = {}, req = {stats = t, currencies = t}}
local live_seen = {p08e = false, p08f = false}
-- bags the game finished sending since login (incoming 0x01D); bag_loaded.all after Flag 1 (all bags finished)
local bag_loaded = {}
local function note_01d(d)
  local p = D.p01d(d); if not p then return nil end
  if p.all then bag_loaded.all = true end
  for i in pairs(p.done) do bag_loaded[i] = true end
  return p
end
local reply_n = {stats = 0, p113 = 0, p118 = 0}   -- live packets seen from the server: stats (0x061), currencies (0x113, 0x118)
-- awaiting[what] is set when the addon injects the client's own request and cleared when the game's answer has arrived
-- (stats: one 0x061; currencies: one 0x113 AND one 0x118). While set, the stored values are the last known ones, not fresh.
local awaiting = {}
local function note_reply()
  for what, a in pairs(awaiting) do
    if what == 'stats' then if reply_n.stats > a.stats then awaiting[what] = nil end
    elseif reply_n.p113 > a.p113 and reply_n.p118 > a.p118 then awaiting[what] = nil end
  end
end
local MONTHS = {'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'}
local function kept_stamp(what)   -- "4 Dec 23:39": capture time of the oldest stored packet behind this request; nil when nothing is stored
  if not ch then return nil end
  local oldest
  for _, k in ipairs(what == 'stats' and {'p061'} or {'p113', 'p118'}) do
    local e = ch.state[k]
    if not (type(e) == 'table' and tonumber(e.t)) then return nil end
    if not oldest or e.t < oldest then oldest = e.t end
  end
  local d = os.date('*t', oldest)
  return string.format('%d %s %02d:%02d', d.day, MONTHS[d.month], d.hour, d.min)
end
-- Travel section status is capture-health only. A short learned list (e.g. 106 Home Points)
-- is normal progress, not a problem.
local WAYPOINT_MENUS = {}   -- filled by parse_menu_list(): built-in defaults + optional settings.waypoint_menu_ids
local TRAVEL_CAPTURE = {
  {key = 'homePointSet',   name = 'home point set',        hint = 'zone once or //ci update'},
  {key = 'homePoints',     name = 'Home Point list',       hint = 'open any Home Point teleport list once'},
  {key = 'survivalGuides', name = 'Survival Guide list',   hint = 'open any Survival Guide once'},
  {key = 'waypoints',      name = 'waypoints',             hint = function() return 'open a Waypoint teleport list once' end},
  {key = 'maws',           name = 'maws',                  hint = '//ci import navrouter, or zone through a maw'},
  {key = 'unity',          name = 'unity',                 hint = 'zone once or //ci update'},
  {key = 'visitedZones',   name = 'visited zones',         hint = 'zone once'},
}
local function travel_uncaptured(doc)
  local miss = {}
  if type(doc) ~= 'table' then return miss end
  for _, e in ipairs(TRAVEL_CAPTURE) do
    local b = doc[e.key]
    if not (type(b) == 'table' and b.status == 'ok') then miss[#miss + 1] = e end
  end
  return miss
end
local function travel_issue_text(doc)
  local miss = travel_uncaptured(doc)
  if #miss == 0 then return nil end
  local function hint(e) return type(e.hint) == 'function' and e.hint() or e.hint end
  if #miss == 1 then
    if miss[1].key == 'waypoints' and next(WAYPOINT_MENUS) == nil then
      return 'travel: waypoints not supported yet (Waypoint menu id still being identified)'
    end
    return 'travel: ' .. miss[1].name .. ' not captured yet (' .. hint(miss[1]) .. ')'
  end
  local names = {}
  for i, e in ipairs(miss) do names[i] = e.name end
  return 'travel: ' .. table.concat(names, ', ') .. ' not captured yet'
end
local function clock_hm(iso_or_t)
  if type(iso_or_t) == 'number' then return os.date('%H:%M', iso_or_t) end
  local h, m = tostring(iso_or_t or ''):match('T(%d%d):(%d%d)')
  return h and (h .. ':' .. m) or nil
end
local function section_issue(sec, doc, status)
  if doc == nil then
    if sec == 'currencies' then return 'currencies: no reply from server (old file kept)' end
    if sec == 'missions' or sec == 'quests' then return sec .. ': no mission/quest data yet - zone once, then //ci update' end
    return sec .. ': not available right now (old file kept)'
  end
  if status == nil or status == 'ok' then return nil end
  if sec == 'missions' or sec == 'quests' then return sec .. ': only some log parts received - zone once, then //ci update' end
  if sec == 'currencies' then return 'currencies: partial reply from server' end
  if sec == 'merits' then return 'merits: unspent/max not captured yet (0x063 merit list not received)' end
  if sec == 'job_points' then return 'job_points: category ranks not received yet for some jobs (they arrive later by themselves; zone, then //ci update)' end
  if sec == 'alter_ego_points' then return status == 'stale' and 'alter_ego_points: kept last captured values (zone once to refresh)' or 'alter_ego_points: not captured yet - zone once to capture' end
  if sec == 'celestite' then return status == 'stale' and 'celestite: kept last captured values (zone once to refresh)' or 'celestite: not captured yet - zone once to capture' end
  if sec == 'travel' then return travel_issue_text(doc) end
  return sec .. ': ' .. tostring(status)
end
local function finish_report(rep)
  local issues, notes = rep.issues, {}
  for _, what in ipairs({'currencies', 'stats'}) do
    if rep.asked and rep.asked[what] and awaiting[what] then      -- asked, and still no answer: say what was kept, calmly
      local ts = kept_stamp(what)
      notes[#notes + 1] = what .. ': ' .. (ts and ('kept values from ' .. ts) or 'no earlier values') .. ' (no reply this time)'
    end
  end
  local seen, uniq = {}, {}                      -- an early flush from another trigger may have listed a section or issue twice
  for _, n in ipairs(rep.wrote) do if not seen[n] then seen[n] = true; uniq[#uniq + 1] = n end end
  rep.wrote = uniq
  seen, uniq = {}, {}
  for _, m in ipairs(issues) do if not seen[m] then seen[m] = true; uniq[#uniq + 1] = m end end
  issues = uniq
  local nsec, parts = #rep.wrote, {}
  if nsec > 0 then parts[#parts + 1] = nsec .. ' section' .. (nsec == 1 and '' or 's') end
  if (rep.bags or 0) > 0 then parts[#parts + 1] = rep.bags .. ' bag' .. (rep.bags == 1 and '' or 's') end
  if #parts == 0 then chat('nothing to update.', 160)
  else
    local names = (nsec > 0 and nsec <= 6) and (' (' .. table.concat(rep.wrote, ', ') .. ')') or ''
    chat('updated ' .. table.concat(parts, ' + ') .. names .. ' - site shows it on next page load.')
  end
  if #notes > 0 then chat(table.concat(notes, '; '), 160) end
  if #issues > 0 then chat('not fully updated - ' .. table.concat(issues, '; '), 123) end
end
local function inventory_ready()
  local inv = windower.ffxi.get_items(0)
  return type(inv) == 'table' and (tonumber(inv.max) or 0) > 0
end
write_dirty = function()
  crumb('write_dirty start trigger=' .. tostring(flush_trigger))
  if not active then return end               -- login window: keep dirty marks, write later
  local trigger = flush_trigger or 'packet'
  flush_trigger = nil
  if not ensure_char() then dirty, dirty_bags = {}, {}; report = nil; return end
  if not mkdirs(ch.dir) then dbg('skipped write: no folder ' .. ch.dir); dirty, dirty_bags = {}, {}; report = nil; return end   -- reported once by make_dirs
  local ctx = build_ctx(trigger)
  local wrote = {}
  report = report or (settings.announce_auto_updates and {req = {}} or nil)
  if report then report.wrote = report.wrote or {}; report.issues = report.issues or {}; report.bags = report.bags or 0 end
  local rep = report
  if dirty.weaponskills or dirty.abilities then B.sample_weaponskills(ctx) end
  for _, sec in ipairs(SECTION_ORDER) do
    if dirty[sec] and settings.sections[sec] ~= false then
      local ok, doc, status = pcall(B[sec], ctx)
      if not ok then chat('build error in ' .. sec .. ': ' .. tostring(doc), 123)
      else
        local issue = section_issue(sec, doc or nil, status)
        if rep and issue then rep.issues[#rep.issues + 1] = issue end
        -- asked the game for fresh values and no answer yet: the file holds the last known ones, say so in the manifest
        local aw = (sec == 'currencies' and 'currencies') or (sec == 'profile_stats' and 'stats') or nil
        if doc and aw and awaiting[aw] and (status == nil or status == 'ok') then
          status = 'stale'
          if sec == 'currencies' then
            local t0
            for _, k in ipairs({'p113', 'p118'}) do local e = ctx.state[k]; if e and e.t and (not t0 or e.t < t0) then t0 = e.t end end
            if t0 then doc.updatedAt = ctx.iso(t0) end       -- "last received", not the time of this write
          end
        end
        if doc and write_doc(section_path(sec), sec, doc, status) then
          wrote[#wrote + 1] = sec
          if rep then rep.wrote[#rep.wrote + 1] = (sec == 'profile_stats') and 'stats' or sec end
        end
      end
    end
  end
  dirty = {}
  local want_bags = next(dirty_bags) ~= nil and settings.sections.bags ~= false
  if want_bags then
    if not inventory_ready() and bag_attempt < (settings.bag_retry_count or 3) then
      bag_attempt = bag_attempt + 1
      dbg('inventory not ready, retry ' .. bag_attempt)
      later(settings.bag_retry_delay_seconds or 3, function() flush_trigger = flush_trigger or trigger; write_dirty() end)
      if #wrote > 0 then write_index(trigger); save_cache() end
      return
    elseif inventory_ready() then
      bag_attempt = 0
      local in_mh = ctx.info and ctx.info.mog_house
      local bags_ok = mkdirs(ch.dir .. '/bags')
      local n = 0
      local waiting_bags = {}
      for id = bags_ok and 0 or 18, 17 do                -- bags folder missing: skip all bag writes this time
        local rb = res.bags[id]
        if rb and (dirty_bags.all or dirty_bags[id]) then
          local b = ctx.items(id)
          local empty = type(b) ~= 'table' or (tonumber(b.max) or 0) == 0 or (tonumber(b.count) or 1) == 0
          local act = B.bag_decision({access = rb.access, in_mh = in_mh, empty = empty, manual = (trigger == 'manual'),
            loaded = (bag_loaded.all or bag_loaded[id]) and true or false, file_exists = file_exists(ch.dir .. '/' .. bag_path(rb.api))})
          if act == 'write' then
            local ok, doc, status = pcall(B.bag, ctx, id)
            if ok and doc and write_doc(bag_path(rb.api), 'bag.' .. rb.api, doc, status) then n = n + 1 end
          elseif act == 'wait' then
            waiting_bags[id] = true
            dbg('bag ' .. rb.api .. ' not loaded by the game yet (no 0x01D): kept as is, written when it finishes')
          end
        end
      end
      wrote[#wrote + 1] = n .. ' bags'
      if rep then rep.bags = rep.bags + n end
      dirty_bags = waiting_bags                       -- not-yet-loaded bags stay dirty; 0x01D flushes them
    else
      bag_attempt = 0; dirty_bags = {}
      if rep then rep.issues[#rep.issues + 1] = 'bags: inventory not ready - skipped this time' else chat('inventory not ready - bags skipped this time', 123) end
    end
  end
  if #wrote > 0 then
    write_index(trigger)
    save_cache()
    dbg('wrote (' .. trigger .. '): ' .. table.concat(wrote, ', '))
  end
  if rep and rep.due == false then report = rep      -- flushed early by another trigger: the reply wait still owns this report
  else
    report = nil
    if rep then finish_report(rep) end
  end
end

---------------------------------------------------------------- packet requests (client menu requests only)
local last_currency_request = 0
local function request(what)
  if not settings.allow_packet_requests then return false end
  if not active then dbg('request ' .. tostring(what) .. ' skipped: login window'); return false end
  if not has_packets then chat('packets lib not available', 123); return false end
  if what == 'stats' then packets.inject(packets.new('outgoing', 0x061))
  elseif what == 'currencies' then
    packets.inject(packets.new('outgoing', 0x10F)); packets.inject(packets.new('outgoing', 0x115))
    last_currency_request = os.time()
  else return false end
  awaiting[what] = {stats = reply_n.stats, p113 = reply_n.p113, p118 = reply_n.p118, at = os.time()}
  dbg('requested ' .. what)
  return true
end

---------------------------------------------------------------- /checkparam snapshot (normal client command, no packet injection)
-- Sends the game's own "/checkparam <me>" text command and reads the result lines from incoming 0x029 (Action Message):
-- 733 "<name>:", 731 item level, 712 main acc/att, 713 sub acc/att, 714 ranged acc/att, 715 evasion/defense
-- (message ids from Windower resources action_messages; numbers in Param 1 / Param 2). Language independent.
-- The result lines are blocked from the chat log only inside our own capture window. Missing lines stay null.
-- No reply at all inside the window = the only failure (profile_stats.combatCheck = no_reply).
local CP_MSG = {[733] = true, [731] = true, [712] = true, [713] = true, [714] = true, [715] = true}
-- Automatic sends: an empty result (e.g. the game answers "You must close the currently open window to use that
-- command." while the job-change menu is still open) or a blocked moment is retried quietly every CP_RETRY_GAP seconds
-- until CP_AUTO_SPAN seconds after the trigger; a new trigger restarts that wait. no_reply is flagged only when the span
-- ends after at least one send and no result line ever arrived. No Windower menu-open check is used (none documented).
local CP_WAIT, CP_GRACE, CP_RETRY_GAP, CP_AUTO_SPAN = 6, 1, 5, 60
local cp = {open = false, token = 0, got = nil, trigger = nil, on_empty = nil, auto_token = 0}
local zoning = false                       -- set on zone-out (0x00B), cleared on the zone change event
local function cp_blocked_reason()
  if not active then return 'login delay not over' end
  if zoning or zone_wait then return 'zoning' end
  local p = windower.ffxi.get_player()
  if not p then return 'not logged in' end
  local st = tonumber(p.status) or 0
  if st == 4 then return 'in a cutscene or event' end      -- res.statuses 4 = Event
  if st == 2 or st == 3 then return 'KO' end
  return nil
end
local function cp_finish(tok)
  if not cp.open or tok ~= cp.token then return end
  cp.open = false
  local got = cp.got or {}
  crumb('checkparam window closed lines=' .. tostring(got.n or 0))
  if not ch then return end
  if (got.n or 0) == 0 and cp.on_empty then       -- automatic send: not a failure yet, the auto loop retries
    local f = cp.on_empty; cp.on_empty = nil
    f(); return
  end
  cp.on_empty = nil
  if (got.n or 0) == 0 and got.refused then       -- manual send refused by the game (open menu): not a capture failure
    chat('checkparam not taken: a game menu is open - close it, then //ci cp again', 160); return
  end
  if (got.n or 0) == 0 then
    ch.state.checkparam_fail = {t = os.time(), trigger = cp.trigger}
    if cp.trigger == 'manual' then chat('checkparam: no reply from the game (nothing saved)', 123) end
  else
    local p = windower.ffxi.get_player() or {}
    local rec = {t = os.time(), trigger = cp.trigger, itemLevel = got.itemLevel, accuracy = got.accuracy, attack = got.attack,
      accuracySecondary = got.accuracySecondary, attackSecondary = got.attackSecondary, rangedAccuracy = got.rangedAccuracy,
      rangedAttack = got.rangedAttack, evasion = got.evasion, defense = got.defense,
      main = p.main_job, mainLv = p.main_job_level, sub = p.sub_job, subLv = p.sub_job_level}
    local okg, gear = pcall(B.gear_ids, {items = function(a, b) if b == nil then return windower.ffxi.get_items(a) end return windower.ffxi.get_items(a, b) end})
    if okg and type(gear) == 'table' then rec.gear = gear end
    ch.state.checkparam = rec; ch.state.checkparam_fail = nil
    cp.auto_token = cp.auto_token + 1          -- a good snapshot ends any pending automatic retries
    if cp.trigger == 'manual' then
      local function v(x) return x == nil and '-' or tostring(x) end
      chat(string.format('checkparam saved: IL %s  Acc %s / Att %s  Sub %s / %s  Ranged %s / %s  Eva %s / Def %s', v(rec.itemLevel),
        v(rec.accuracy), v(rec.attack), v(rec.accuracySecondary), v(rec.attackSecondary), v(rec.rangedAccuracy), v(rec.rangedAttack), v(rec.evasion), v(rec.defense)))
    end
  end
  mark({'profile_stats'})
  schedule_flush(0, cp.trigger == 'manual' and 'manual' or 'packet')
end
local function checkparam_send(trigger, on_empty)
  local why = cp_blocked_reason()
  if why then crumb('checkparam ' .. trigger .. ' skipped: ' .. why); return false, why end
  if cp.open then return false, 'already waiting for a result' end
  cp.token = cp.token + 1
  local tok = cp.token
  cp.open, cp.got, cp.trigger, cp.on_empty = true, {n = 0}, trigger, on_empty
  crumb('checkparam send (' .. trigger .. ')')
  windower.send_command('input /checkparam <me>')
  later(CP_WAIT, function() cp_finish(tok) end)
  return true
end
-- automatic snapshot (after the login delay, after a job change): debounced; retried quietly (see CP_RETRY_GAP)
local function checkparam_auto(trigger, delay)
  if not settings.auto_checkparam then return end
  cp.auto_token = cp.auto_token + 1
  local tok = cp.auto_token
  local deadline = os.time() + (delay or 0) + CP_AUTO_SPAN
  local sent = false
  local function give_up()
    crumb('checkparam ' .. trigger .. ' retries used up (sent=' .. tostring(sent) .. ')')
    if sent and ch then
      ch.state.checkparam_fail = {t = os.time(), trigger = trigger}
      mark({'profile_stats'}); schedule_flush(0, 'packet')
    end
  end
  local attempt
  local function again()
    if tok ~= cp.auto_token then return end
    if os.time() + CP_RETRY_GAP > deadline then give_up() else later(CP_RETRY_GAP, attempt) end
  end
  attempt = function()
    if tok ~= cp.auto_token then return end
    if cp.open then again(); return end
    local ok, why = checkparam_send(trigger, function() sent = true; crumb('checkparam ' .. trigger .. ' empty result, retry'); again() end)
    if not ok then
      if why == 'not logged in' then return end
      again()
    end
  end
  later(delay or 0, attempt)
end
-- returns true to block the packet (our own result lines, inside our window only)
local function cp_on_029(d)
  if not D.size_ok(d, 0x1C) then return false end
  local actor, target, p1, p2, msg = D.u32(d, 0x04), D.u32(d, 0x08), D.u32(d, 0x0C), D.u32(d, 0x10), D.u16(d, 0x18)
  if not CP_MSG[msg] and not cp.open then return false end
  crumb(string.format('0x029 raw msg=%d actor=%d target=%d p1=%d p2=%d window=%s', msg, actor, target, p1, p2, tostring(cp.open)))
  if not cp.open or not CP_MSG[msg] then return false end
  local me = windower.ffxi.get_player()
  local id = me and me.id
  if id and actor ~= id and target ~= id then return false end
  local g = cp.got
  g.n = g.n + 1
  if msg == 731 then g.itemLevel = p1
  elseif msg == 712 then g.accuracy, g.attack = p1, p2
  elseif msg == 713 then g.accuracySecondary, g.attackSecondary = p1, p2
  elseif msg == 714 then g.rangedAccuracy, g.rangedAttack = p1, p2
  elseif msg == 715 then g.evasion, g.defense = p1, p2 end
  local tok = cp.token
  later(CP_GRACE, function() if cp.open and tok == cp.token and cp.got == g and g.last == g.n then cp_finish(tok) end end)
  g.last = g.n
  return true
end

---------------------------------------------------------------- capture logger (one-time menu captures, JSON Lines)
local capture = {on = false, token = 0, file = nil}
local function capture_write(rec)
  if not mkdirs(addon_data .. '_capture') then return end
  local path = addon_data .. '_capture/menus-' .. os.date('%Y%m%d') .. '.jsonl'
  local f = io.open(path, 'ab'); if not f then return end
  f:write(J.encode(rec)); f:close()
  capture.file = path
end
local function capture_set(on)
  capture.on = on; capture.token = capture.token + 1
  if on then
    local tok = capture.token
    later((settings.capture_minutes or 30) * 60, function() if capture.on and capture.token == tok then capture.on = false; chat('capture off (time limit)') end end)
  end
  chat('menu capture ' .. (on and ('ON for ' .. (settings.capture_minutes or 30) .. ' min: logs incoming 0x032/0x033/0x034/0x05C menu ids + parameters only') or 'OFF'))
end
local function capture_packet(id, d)
  local info = windower.ffxi.get_info() or {}
  local rec = {t = T.iso(), packet = string.format('0x%03x', id), zone = info.zone or J.null}
  if id == 0x034 then local m = D.p034(d); if not m then return end rec.menuId = m.menuId; rec.params = D.hex(d, 0x08, 32)
  elseif id == 0x032 then rec.menuId = D.u16(d, 0x0C)
  elseif id == 0x033 then rec.menuId = D.u16(d, 0x0C); rec.params = D.hex(d, 0x50, 32)   -- fields.lua 0x033: params at 0x50
  elseif id == 0x05C then rec.params = D.hex(d, 0x04, 32) end
  capture_write(rec)
end

---------------------------------------------------------------- maws (zone-change inference + manual)
local MAW_PAIRS = {[84] = 105, [91] = 110, [98] = 120, [82] = 104, [90] = 109, [97] = 119, [81] = 101, [88] = 106, [95] = 115}
local MAW_PRESENT = {}
for past, present in pairs(MAW_PAIRS) do MAW_PRESENT[present] = past end
-- Abyssea destination zone id -> present-day zone the maw sits in (catalog id maw:abyssea:<dest>)
local ABYSSEA_FROM_PRESENT = {[102] = 132, [108] = 15, [117] = 45, [118] = 215, [103] = 216, [104] = 217, [107] = 218, [112] = 253, [106] = 254, [126] = 255}
local ABYSSEA_DEST = {}
for present, dest in pairs(ABYSSEA_FROM_PRESENT) do ABYSSEA_DEST[dest] = present end
local function maw_state()
  ch.state.travel = ch.state.travel or {}
  local m = ch.state.travel.maws or {opened = {}, add = {}, remove = {}}
  m.opened, m.add, m.remove = m.opened or {}, m.add or {}, m.remove or {}
  m.abysseaAdd, m.abysseaRemove = m.abysseaAdd or {}, m.abysseaRemove or {}
  -- m.abyssea stays nil until a capture/inference first sets it (abysseaOpenedIds is then a list, else null)
  ch.state.travel.maws = m
  return m
end
local function maw_source(m, new)
  if not m.source or m.source == new then return new end
  return 'mixed'
end
local function infer_maw(new_zone, old_zone)
  if not settings.maw_inference or not ch then return end
  local present = (MAW_PAIRS[old_zone] == new_zone and new_zone) or (MAW_PAIRS[new_zone] == old_zone and old_zone) or nil
  if present then
    local m = maw_state()
    if not m.opened[present] then
      m.opened[present] = true; m.t = os.time(); m.source = maw_source(m, 'zone_change_inference')
      chat('maw inferred: ' .. res.zones[present].en)
    end
  end
  local dest = (ABYSSEA_FROM_PRESENT[old_zone] == new_zone and new_zone) or (ABYSSEA_FROM_PRESENT[new_zone] == old_zone and old_zone) or nil
  if dest then
    local m = maw_state()
    if type(m.abyssea) ~= 'table' then m.abyssea = {} end
    if not m.abyssea[dest] then
      m.abyssea[dest] = true; m.t = os.time(); m.source = maw_source(m, 'zone_change_inference')
      chat('abyssea maw inferred: ' .. ((res.zones[dest] and res.zones[dest].en) or tostring(dest)))
    end
  end
end
local function zone_id_of(arg, want)
  local n = tonumber(arg)
  if n and res.zones[n] then return n end
  arg = (arg or ''):lower()
  local function ok(id)
    if want == 'abyssea' then return ABYSSEA_DEST[id] or ABYSSEA_FROM_PRESENT[id]
    elseif want == 'present' then return MAW_PRESENT[id] or MAW_PAIRS[id]
    else return true end
  end
  for id, z in pairs(res.zones) do if z.en:lower() == arg and ok(id) then return id end end
  for id, z in pairs(res.zones) do if ok(id) and z.en:lower():find(arg, 1, true) then return id end end
  return nil
end

---------------------------------------------------------------- navrouter import (read-only, explicit command only)
local function import_navrouter()
  if not ch then chat('not logged in', 123); return end
  local base = (windower.windower_path:gsub('\\', '/')) .. 'addons/navrouter/'   -- hp_index.lua / sg_index.lua live here, Nav-Points.lua in data/
  local function walk(v, fn, seen)
    seen = seen or {}
    if type(v) ~= 'table' or seen[v] then return end
    seen[v] = true; fn(v)
    for _, x in pairs(v) do walk(x, fn, seen) end
  end
  local function load(name)
    local v, env = S.load_sandboxed(base .. name)
    if v == nil then v, env = S.load_sandboxed(base .. 'data/' .. name) end
    return v, env
  end
  local hp, hp_env = load('hp_index.lua')
  local sg, sg_env = load('sg_index.lua')
  local np, np_env = load('Nav-Points.lua')
  local who
  walk({np, np_env}, function(t) if type(t.character) == 'string' then who = t.character elseif type(t.name) == 'string' and t.gil then who = t.name end end)
  if who and who:lower() ~= ch.key then chat('navrouter data belongs to ' .. who .. ', not imported', 123); return end
  local now = os.time()
  ch.state.travel = ch.state.travel or {}
  local nhp, nsg, nmaw = 0, 0, 0
  local hp_t, sg_t
  walk({np, np_env}, function(t)
    if type(t.hp_synced_t) == 'number' then hp_t = t.hp_synced_t end
    if type(t.sg_synced_t) == 'number' then sg_t = t.sg_synced_t end
  end)
  local idx = {}
  walk({hp, hp_env}, function(t) if type(t.index) == 'number' and t.learned == true and t.index >= 0 and t.index <= 127 then idx[t.index] = true end end)
  local l = {}; for i in pairs(idx) do l[#l + 1] = i end table.sort(l)
  local live_hp = ch.state.travel.hp and ch.state.travel.hp.words    -- a live menu capture always wins over an import
  if #l > 0 and not live_hp then ch.state.travel.hp = {idx = l, t = hp_t or now, imported = true}; nhp = #l end
  local off = {}
  walk({sg, sg_env}, function(t) if type(t.offset) == 'number' and t.learned == true and t.offset >= 0 and t.offset <= 127 then off[t.offset] = true end end)
  l = {}; for i in pairs(off) do l[#l + 1] = i end table.sort(l)
  local live_sg = ch.state.travel.sg and ch.state.travel.sg.words
  local riw_nav
  walk({np, np_env}, function(t) if type(t.rhapsody_white) == 'boolean' then riw_nav = t.rhapsody_white end end)   -- Nav-Points.lua last_sg_menu
  if #l > 0 and not live_sg then
    local prev = ch.state.travel.sg
    local riw = riw_nav; if riw == nil and prev then riw = prev.riw end    -- never lose a Rhapsody in White flag we already had
    ch.state.travel.sg = {off = l, t = sg_t or now, imported = true, riw = riw}; nsg = #l
  end
  walk({np, np_env}, function(t)
    if type(t.maws_opened) == 'table' then
      local m = maw_state()
      for k, v in pairs(t.maws_opened) do
        local z = (type(v) == 'number' and v) or (type(k) == 'number' and v == true and k) or (type(v) == 'string' and zone_id_of(v)) or (type(k) == 'string' and v and zone_id_of(k))
        if z and MAW_PAIRS[z] then z = MAW_PAIRS[z] end
        if z and MAW_PRESENT[z] then m.opened[z] = true; nmaw = nmaw + 1 end        -- counts every maw read from the file, new or already known
      end
      if nmaw > 0 then m.t = m.t or now; m.source = maw_source(m, 'navrouter_import') end
    end
  end)
  chat(string.format('navrouter import: %d home points, %d survival guides, %d maws%s (read-only, files unchanged)', nhp, nsg, nmaw,
    (live_hp or live_sg) and '; live menu captures kept' or ''))
  mark({'travel'}); schedule_flush(0, 'manual')
end

---------------------------------------------------------------- incoming packets (passive)
local function parse_menu_list()
  WAYPOINT_MENUS = {}
  for _, n in ipairs(D.WAYPOINT_MENU_IDS) do WAYPOINT_MENUS[n] = true end   -- defaults always on; an empty setting changes nothing
  for n in tostring(settings.waypoint_menu_ids or ''):gmatch('%d+') do WAYPOINT_MENUS[tonumber(n)] = true end
end
parse_menu_list()
crumb('parse_menu_list done')
local function store(key, d, n, keep_t)   -- store raw hex of the first n bytes (header included) with capture time
  local hex = D.hex(d, 0, math.min(n, #d))
  local old = ch and ch.state[key] or pending[key]
  -- keep_t (seeding from the client's last packet): the same bytes as already stored keep their real capture time
  local e = {hex = hex, t = (keep_t and type(old) == 'table' and old.hex == hex and tonumber(old.t)) or os.time()}
  if ch then ch.state[key] = e else pending[key] = e end
end
local function packet_dirty(list, bags)
  mark(list, bags)
  if zone_wait then return end                -- the zone flush will write them
  if report and report.waiting then return end   -- //ci update is waiting for the game's answer: it flushes when the wait ends
  schedule_flush(settings.packet_debounce_seconds or 4, 'packet')
end
local function on_056(d)
  local p = D.p056(d); if not p then return end
  local e = {hex = D.hex(p.data, 0, 32), t = os.time()}
  if ch then ch.state.p056[p.type] = e else pending.p056 = pending.p056 or {}; pending.p056[p.type] = e end
  if zone_wait and not zone_wait.got056 then
    zone_wait.got056 = true
    local seq = zone_wait.seq
    later(settings.zone_debounce_seconds or 3, function() if zone_wait and zone_wait.seq == seq then zone_wait = nil; schedule_flush(0, 'zone') end end)
  elseif not zone_wait then packet_dirty({'missions', 'quests', 'travel'}) end
end
windower.register_event('incoming chunk', function(id, original)
  if capture.on and (id == 0x032 or id == 0x033 or id == 0x034 or id == 0x05C) then pcall(capture_packet, id, original) end
  if id == 0x061 then
    if D.p061(original) then reply_n.stats = reply_n.stats + 1; note_reply(); store('p061', original, 0x70); packet_dirty({'profile_stats', 'status', 'travel', 'missions'}) end
  elseif id == 0x113 then reply_n.p113 = reply_n.p113 + 1; note_reply(); store('p113', original, 0x100); packet_dirty({'currencies'})
  elseif id == 0x118 then reply_n.p118 = reply_n.p118 + 1; note_reply(); store('p118', original, #original); packet_dirty({'currencies'})
  elseif id == 0x063 then
    local order = D.u16(original, 0x04)
    if order == 2 then store('p063_2', original, 0x10); packet_dirty({'merits'})
    elseif order == 5 then store('p063_5', original, 0x0C + 6 * 24); packet_dirty({'job_points'}) end
  elseif id == 0x056 then on_056(original)
  elseif id == 0x062 then if D.p062(original) then store('p062', original, D.P062_SIZE); packet_dirty({'skills'}) end   -- craft ranks (incoming only)
  elseif id == 0x01D then   -- Inventory Finish (read only): a bag, or all bags, finished loading
    local p = note_01d(original)
    if p then packet_dirty({}, p.all and true or (p.bag <= 17 and p.bag or true)) end
  elseif id == 0x08D then packet_dirty({'job_points'})   -- job point ranks arrived (fields.lua 0x08D); get_player().job_points has them now
  elseif id == 0x08E then if D.p08e(original) then live_seen.p08e = true; store('p08e', original, D.P08E_SIZE); packet_dirty({'alter_ego_points'}) end
  elseif id == 0x08F then if D.p08f(original) then live_seen.p08f = true; store('p08f', original, D.P08F_SIZE); packet_dirty({'celestite'}) end
  elseif id == 0x008 then
    local v = D.p008(original)
    if v and ch then ch.state.travel = ch.state.travel or {}; ch.state.travel.visited = {hex = D.hex(v.data, 0, 48), t = os.time()}; packet_dirty({'travel'}) end
  elseif id == 0x055 then packet_dirty({'key_items', 'alter_ego_points', 'celestite'})
  elseif id == 0x034 then
    local m = D.p034(original)
    if not m or not ch then return end
    ch.state.travel = ch.state.travel or {}
    if m.menuId >= 8700 and m.menuId <= 8704 then
      ch.state.travel.hp = {idx = D.home_points(m.params), words = m.words, t = os.time(), menu = m.menuId}
      chat('Home Point list captured (' .. #ch.state.travel.hp.idx .. ' registered)'); packet_dirty({'travel'})
    elseif m.menuId == 8500 or m.menuId == 8501 then
      ch.state.travel.sg = {off = D.survival_guides(m.params), words = m.words, riw = D.sg_riw(m.words), t = os.time(), menu = m.menuId}
      chat('Survival Guide list captured (' .. #ch.state.travel.sg.off .. ' registered)'); packet_dirty({'travel'})
    elseif WAYPOINT_MENUS[m.menuId] then
      local wp = D.waypoint_menu(m)   -- nil unless zone, index, rune word and every set bit match the verified layout
      if wp then
        ch.state.travel.wp = {menu = m.menuId, words = m.words, off = wp.offsets, t = os.time()}
        chat('Waypoint list captured (' .. #wp.offsets .. ' learned)'); packet_dirty({'travel'})
      else dbg('menu ' .. m.menuId .. ' in zone ' .. tostring(m.zone) .. ' ignored: not a Waypoint list') end
    end
  end
end)

windower.register_event('incoming chunk', function(id, original)
  if id == 0x029 then
    local ok, block = pcall(cp_on_029, original)
    if ok and block then return true end
  elseif id == 0x00B then zoning = true end
end)
windower.register_event('incoming text', function(original)
  if not cp.open then return end
  if settings.debug then crumb('text in checkparam window: ' .. tostring(original):sub(1, 120)) end
  -- refused because a menu is open (English client text). Automatic send: hide the line, the auto loop retries quietly.
  -- Manual send: the line stays visible and the result says so. Other languages fall back to the empty-result path.
  if tostring(original):find('close the currently open window', 1, true) then
    if cp.got then cp.got.refused = true end
    if cp.on_empty then return true end
  end
end)

---------------------------------------------------------------- lifecycle events
local function seed_last_packets()   -- packets the client already received before the addon was loaded
  if not (windower.packets and windower.packets.last_incoming) then return end
  for _, id in ipairs({0x061, 0x113, 0x118, 0x063, 0x056, 0x008, 0x062, 0x08E, 0x08F}) do
    local ok, d = pcall(windower.packets.last_incoming, id)
    if ok and type(d) == 'string' then
      if id == 0x061 and D.p061(d) then store('p061', d, 0x70, true)
      elseif id == 0x113 then store('p113', d, 0x100, true)
      elseif id == 0x118 then store('p118', d, #d, true)
      elseif id == 0x063 and D.u16(d, 0x04) == 2 then store('p063_2', d, 0x10, true)
      elseif id == 0x063 and D.u16(d, 0x04) == 5 then store('p063_5', d, 0x0C + 6 * 24, true)
      elseif id == 0x062 and D.p062(d) then store('p062', d, D.P062_SIZE, true)
      elseif id == 0x08E and D.p08e(d) then live_seen.p08e = true; store('p08e', d, D.P08E_SIZE, true)
      elseif id == 0x08F and D.p08f(d) then live_seen.p08f = true; store('p08f', d, D.P08F_SIZE, true)
      elseif id == 0x056 then local p = D.p056(d); if p and ch then ch.state.p056[p.type] = {hex = D.hex(p.data, 0, 32), t = os.time()} end
      elseif id == 0x008 and ch then local v = D.p008(d); if v then ch.state.travel = ch.state.travel or {}; ch.state.travel.visited = {hex = D.hex(v.data, 0, 48), t = os.time()} end end
    end
  end
end
local function start_capture_all(trigger)
  if not ensure_char() then return end
  seed_last_packets()
  request('stats'); request('currencies')
  mark_all()
  schedule_flush(settings.request_wait_seconds or 2, trigger)
end
-- all folders the data set needs, created once, up front, when the login window ends
local function ensure_dirs()
  if not ch then return false end
  -- one mkdir batch (one console flash) for everything missing; notes/ is created empty for the site, never written
  make_dirs({ch.dir, ch.dir .. '/bags', ch.dir .. '/notes', addon_data .. '_cache'})
  return windower.dir_exists(ch.dir)
end
local window_token = 0
local function begin_window(trigger)
  active = false
  window_token = window_token + 1
  local tok = window_token
  local delay = tonumber(settings.login_delay) or 15
  if delay < 0 then delay = 0 end
  crumb('login window start ' .. delay .. 's (' .. trigger .. ')')
  later(delay, function()
    if tok ~= window_token or not ensure_char() then return end
    active = true
    crumb('login window over (' .. trigger .. ')')
    ensure_dirs()
    record_jobs('login')
    if settings.auto_update_login then start_capture_all(trigger)
    elseif next(dirty) ~= nil or next(dirty_bags) ~= nil then schedule_flush(0, 'packet') end
    checkparam_auto('login', 3)
  end)
end
-- built-in chat/battle log (0.4.0, //ci log on): listens to 'incoming text' only; never blocks, edits or sends anything
local chat_logger = JL.new({
  enabled = function() return settings.chat_log == true end,
  character = function() if active and ch then return {name = ch.name, dir = ch.dir} end return nil end,   -- follows the logged-in character; idle during the login window
  on_lines = function(c, fname, date_iso, stamped) ingest.queue_log_lines((ch and ch.key) or c.name:lower(), c.name, fname, date_iso, stamped) end,
  now = os.time,
  mkdirs = function(p) return mkdirs(p) end,
  append = function(path, data)
    local f, err = io.open(path, 'ab'); if not f then return false, err end
    local ok, werr = f:write(data); f:close()
    return ok and true or false, werr
  end,
  warn = function(msg) chat(msg, 123) end,
})
windower.register_event('incoming text', function(original, modified, original_mode, modified_mode, blocked)
  chat_logger.handle(original, modified, original_mode, modified_mode, blocked)
end)

windower.register_event('load', function()
  crumb('load handler body')
  -- loaded mid-session: the client already holds the last Inventory Finish (0x01D) it received
  if windower.packets and windower.packets.last_incoming then
    local ok, d = pcall(windower.packets.last_incoming, 0x01D)
    if ok and type(d) == 'string' then note_01d(d) end
  end
  chat('v' .. _addon.version .. ' loaded. //ci help for commands.')
  if ensure_char() then begin_window('load') end
end)
windower.register_event('login', function(name)
  crumb('login handler body ' .. tostring(name))
  init_char(name)
  begin_window('login')
end)
windower.register_event('logout', function() bag_loaded = {}; ingest.flush_logs(true); active = false; live_seen = {p08e = false, p08f = false}; zoning = false; cp.open = false; cp.auto_token = cp.auto_token + 1; window_token = window_token + 1; save_cache(); ch = nil; zone_wait = nil end)
windower.register_event('unload', function() ingest.flush_logs(true); save_cache() end)
windower.register_event('zone change', function(new_id, old_id)
  crumb('zone change handler body ' .. tostring(old_id) .. '->' .. tostring(new_id))
  zoning = false
  if not ensure_char() then return end
  infer_maw(new_id, old_id)
  if settings.chat_log == true then
    local z = res.zones[new_id]
    chat_logger.emit_zone(z and z.en or ('Zone ' .. tostring(new_id)), new_id)
    ingest.flush_logs(true)
  end
  if not settings.auto_update_zone then if ch.state.travel and ch.state.travel.maws then mark({'travel'}); schedule_flush(2, 'zone') end return end
  zone_seq = zone_seq + 1
  zone_wait = {seq = zone_seq, got056 = false}
  mark_all()
  local mins = tonumber(settings.currency_request_minutes) or 30
  if mins > 0 and os.time() - last_currency_request >= mins * 60 then later(5, function() request('currencies') end) end
  local seq = zone_seq
  later(settings.zone_fallback_seconds or 12, function() if zone_wait and zone_wait.seq == seq then zone_wait = nil; schedule_flush(0, 'zone') end end)
end)
windower.register_event('job change', function(main_id, main_lv, sub_id, sub_lv)
  crumb('job change handler body')
  if ensure_char() and active then   -- inside the login window the 'login' entry written at its end covers it
    local p = windower.ffxi.get_player()
    if type(main_id) == 'number' and main_id > 0 then   -- the event's own arguments (Windower docs, unconfirmed in game); else the player table
      p = {main_job_id = main_id, main_job_level = main_lv, sub_job_id = sub_id, sub_job_level = sub_lv}
    end
    record_jobs('job_change', p)
  end
  if ensure_char() then checkparam_auto('job_change', (settings.job_change_delay_seconds or 4) + 2) end
  if not settings.auto_update_job_change or not ensure_char() then return end
  request('stats')
  mark({'status', 'profile_stats', 'abilities', 'skills', 'job_points', 'weaponskills', 'equipment'})
  schedule_flush(settings.job_change_delay_seconds or 4, 'job_change')
end)

---------------------------------------------------------------- commands
local HELP = {
  '//ci update [all | <section> ... | bags [bagKey]]  - write now (trigger manual)',
  '//ci status  - settings in effect, last update per file, packets never received',
  '//ci auto [zone|login|jobchange] [on|off]  - show/toggle auto updates',
  '//ci set <setting> <value> | //ci set sections.<name> on|off | //ci settings  - change/list settings',
  '//ci log on|off|status  - save every chat and battle line to <Name>-data\\logs\\<Name>_YYYY.MM.DD.log for the Battle Stats page (off by default)',
  '//ci path  - output folder and data folder',
  '//ci reindex  - rebuild manifest.json + characters.json from files on disk',
  '//ci checkparam (cp)  - snapshot accuracy/attack/evasion/defense via /checkparam <me> now (result lines hidden from chat)',
  '//ci request <stats|currencies>  - send the client\'s own info request once (needs allow_packet_requests)',
  '//ci capture <on|off|note text>  - log menu packets (0x032/0x033/0x034/0x05C) to data/_capture for layout checks',
  '//ci maw <add|remove|list> [zone]  - manual Cavernous Maw overrides (present-day / [S])',
  '//ci maw abyssea <add|remove|list> [zone]  - manual Abyssea Cavernous Maw overrides (destination zone id, catalog maw:abyssea:<zone>)',
  '//ci import navrouter  - one-time read-only import of NavRouter HP/SG/maw state for this character',
}
local function section_key(s)
  s = s:lower()
  for _, k in ipairs(SECTION_ORDER) do if k == s or k:sub(1, #s) == s then return k end end
  if s == 'bags' then return 'bags' end
  local alias = {stats = 'profile_stats', jp = 'job_points', ki = 'key_items', ws = 'weaponskills', currency = 'currencies', mission = 'missions', quest = 'quests', bag = 'bags', aep = 'alter_ego_points', alter_ego = 'alter_ego_points', ascension = 'celestite', slips = 'storage_slips', slip = 'storage_slips', porter = 'storage_slips'}
  return alias[s]
end
local function cmd_update(args)
  if not ensure_char() then chat('not logged in', 123); return end
  if not active then chat('just logged in - updates start ' .. (tonumber(settings.login_delay) or 15) .. 's after login, try again in a moment', 160); return end
  local all = #args == 0 or args[1] == 'all'
  local list, bags = {}, nil
  if all then list = SECTION_ORDER; bags = true
  else
    local i = 1
    while i <= #args do
      local a = args[i]:lower()
      if a == 'bags' or a == 'bag' then
        local nxt = args[i + 1] and args[i + 1]:lower()
        local bid
        if nxt then for id = 0, 17 do if res.bags[id] and res.bags[id].api == nxt then bid = id end end end
        if bid then bags = bid; i = i + 1 else bags = true end
      else
        local k = section_key(a)
        if k and k ~= 'bags' then list[#list + 1] = k elseif k == 'bags' then bags = true else chat('unknown section: ' .. a, 123) end
      end
      i = i + 1
    end
  end
  local waited = false
  local want = {}; for _, k in ipairs(list) do want[k] = true end
  report = {wrote = {}, issues = {}, bags = 0, asked = {}}
  if all or want.profile_stats or want.status or want.travel then if request('stats') then waited = true; report.asked.stats = true end end
  if all or want.currencies then if request('currencies') then waited = true; report.asked.currencies = true end end
  if all then seed_last_packets() end
  mark(list, bags)
  if not waited then schedule_flush(0, 'manual'); return end
  -- Silent wait: poll every 0.5 s until the game has answered every request we sent, at most request_timeout_seconds.
  -- Then flush (0.5 s grace for the rest of the answer burst). One summary line is printed when the files are written.
  local rep, polls = report, 0
  local max_polls = math.max(1, math.floor((tonumber(settings.request_timeout_seconds) or 6) / 0.5))
  rep.waiting, rep.due = true, false
  local function step()
    if report ~= rep then return end                -- already written and reported
    polls = polls + 1
    local pending = false
    for what in pairs(rep.asked) do if awaiting[what] then pending = true end end
    if pending and polls < max_polls then later(0.5, step); return end
    rep.due = true
    schedule_flush(pending and 0 or 0.5, 'manual')
  end
  later(0.5, step)
end
local function cmd_status()
  chat('output: ' .. output_root() .. (ch and ('  data: ' .. ch.name .. '-data') or '  (no character)') .. '  chat log=' .. (settings.chat_log and 'on' or 'off'))
  chat(string.format('auto zone=%s login=%s jobchange=%s checkparam=%s  packet requests=%s  capture=%s',
    tostring(settings.auto_update_zone), tostring(settings.auto_update_login), tostring(settings.auto_update_job_change),
    tostring(settings.auto_checkparam), tostring(settings.allow_packet_requests), capture.on and 'on' or 'off'))
  if not ch then return end
  local tdoc = J.decode(read_file(ch.dir .. '/travel.json') or '')
  for _, k in ipairs(SECTION_ORDER) do
    if k == 'travel' then
      local issue = travel_issue_text(tdoc)
      if issue then chat('  ' .. issue, 123)
      elseif type(tdoc) == 'table' then chat('  travel: ok')
      else chat('  travel          never written', 160) end
    else
      local r = ch.manifest[k]
      local st = r and r.status
      if st and st ~= 'ok' then
        local msg = section_issue(k, nil, st)
        -- section_issue(nil doc) is the "no file" wording; for a written partial/not_received use the status form
        if st == 'partial' or st == 'not_received' or st == 'stale' then
          if st == 'stale' then local ts = kept_stamp(k == 'profile_stats' and 'stats' or k); msg = k .. ': ' .. (ts and ('kept values from ' .. ts) or 'values kept') .. ' (no reply to the last request)'
          elseif k == 'currencies' then msg = (st == 'not_received') and 'currencies: not captured yet (//ci update or zone)' or 'currencies: partial reply from server'
          elseif k == 'merits' then msg = 'merits: unspent/max not captured yet (0x063 merit list not received)'
          elseif k == 'job_points' then msg = section_issue(k, {}, st)
          elseif k == 'missions' or k == 'quests' then
            msg = (st == 'not_received') and (k .. ': not captured yet - zone once, then //ci update')
              or (k .. ': only some log parts received - zone once, then //ci update')
          else msg = k .. ': ' .. st end
        end
        chat('  ' .. msg, 123)
      else
        chat(string.format('  %-14s %s %s', k, r and r.updatedAt or 'never written', st or ''), r and 207 or 160)
      end
    end
  end
  if type(tdoc) == 'table' then
    local hp, sg, mw = tdoc.homePoints, tdoc.survivalGuides, tdoc.maws
    if type(hp) == 'table' and hp.status == 'ok' and type(hp.registeredIndexes) == 'table' then
      local src = (type(hp.raw) == 'table' and hp.raw[1]) and 'live' or 'imported'
      local t = clock_hm(hp.capturedAt)
      chat(string.format('  Home Points %d learned (%s%s)', #hp.registeredIndexes, src, t and (', ' .. t) or ''))
    end
    if type(sg) == 'table' and sg.status == 'ok' and type(sg.registeredOffsets) == 'table' then
      local src = (type(sg.raw) == 'table' and sg.raw[1]) and 'live' or 'imported'
      local t = clock_hm(sg.capturedAt)
      chat(string.format('  Survival Guides %d learned (%s%s)', #sg.registeredOffsets, src, t and (', ' .. t) or ''))
    end
    local wpb = tdoc.waypoints
    if type(wpb) == 'table' and wpb.status == 'ok' and type(wpb.registeredOffsets) == 'table' then
      local t = clock_hm(wpb.capturedAt)
      chat(string.format('  Waypoints %d learned (live%s)', #wpb.registeredOffsets, t and (', ' .. t) or ''))
    end
    if type(mw) == 'table' and mw.status == 'ok' and type(mw.openedZoneIds) == 'table' then
      chat(string.format('  Maws %d opened', #mw.openedZoneIds))
    end
  end
  local missing = {}
  for _, p in ipairs({{'p061', '0x061'}, {'p113', '0x113'}, {'p118', '0x118'}, {'p063_2', '0x063 merits'}}) do if not ch.state[p[1]] then missing[#missing + 1] = p[2] end end
  if next(ch.state.p056 or {}) == nil then missing[#missing + 1] = '0x056' end
  if #missing > 0 then chat('never received: ' .. table.concat(missing, ', '), 160) end
  local nseed = 0; for _, e in pairs(ch.state.p056 or {}) do if e.seeded then nseed = nseed + 1 end end
  if nseed > 0 then chat(nseed .. ' mission/quest parts come from FullStatDump\'s cache (older than a live capture; zone once to refresh)', 160) end
end
local SETTING_TYPES = {}
for k, v in pairs(defaults) do if type(v) ~= 'table' then SETTING_TYPES[k] = type(v) end end
local function cmd_set(k, v)
  if not k then chat('usage: //ci set <setting> <value>', 123); return end
  k = k:lower()
  if k:match('^sections%.') then
    local s = section_key((k:gsub('^sections%.', '')))
    if not s then chat('unknown section', 123); return end
    settings.sections[s] = (v == 'on' or v == 'true' or v == '1')
    config.save(settings); chat('sections.' .. s .. ' = ' .. tostring(settings.sections[s])); return
  elseif SETTING_TYPES[k] == 'boolean' then settings[k] = (v == 'on' or v == 'true' or v == '1')
  elseif SETTING_TYPES[k] == 'number' then local n = tonumber(v); if not n then chat('number expected', 123); return end settings[k] = n
  elseif SETTING_TYPES[k] == 'string' then settings[k] = v or ''
  else chat('unknown setting: ' .. k, 123); return end
  config.save(settings)
  if k == 'output_root' and ch then local name = ch.name; ch = nil; init_char(name) end
  parse_menu_list()
  chat(k .. ' = ' .. tostring(settings[k]))
end
local function cmd_settings()
  local keys = {}; for k in pairs(SETTING_TYPES) do keys[#keys + 1] = k end table.sort(keys)
  for _, k in ipairs(keys) do chat(string.format('  %s = %s', k, tostring(settings[k]))) end
  local off = {}; for _, s in ipairs(SECTION_ORDER) do if settings.sections[s] == false then off[#off + 1] = s end end
  if settings.sections.bags == false then off[#off + 1] = 'bags' end
  chat('  sections off: ' .. (#off > 0 and table.concat(off, ', ') or 'none'))
end
local function cmd_reindex()
  if not ensure_char() then chat('not logged in', 123); return end
  if not active then chat('just logged in - try again in a moment', 160); return end
  if not mkdirs(ch.dir) then return end
  local rels = {}
  for _, s in ipairs(SECTION_ORDER) do rels[#rels + 1] = {s, section_path(s)} end
  for id = 0, 17 do if res.bags[id] then rels[#rels + 1] = {'bag.' .. res.bags[id].api, bag_path(res.bags[id].api)} end end
  local n = 0
  for _, r in ipairs(rels) do
    local doc = J.decode(read_file(ch.dir .. '/' .. r[2]) or '')
    if type(doc) == 'table' and type(doc.updatedAt) == 'string' then
      local old = ch.manifest[r[1]]
      ch.manifest[r[1]] = {path = r[2], updatedAt = doc.updatedAt, status = old and old.status or 'ok'}; n = n + 1
    else ch.manifest[r[1]] = nil end
  end
  write_index('manual')
  chat('reindexed ' .. n .. ' files')
end
local function cmd_maw(sub, ...)
  if not ensure_char() then chat('not logged in', 123); return end
  local m = maw_state()
  local args = {...}
  sub = (sub or 'list'):lower()
  local function names(s)
    local l = {}
    for z in pairs(s or {}) do l[#l + 1] = res.zones[z] and res.zones[z].en or tostring(z) end
    table.sort(l)
    return #l > 0 and table.concat(l, ', ') or '-'
  end
  if sub == 'abyssea' then
    local act = (args[1] or 'list'):lower()
    if act == 'list' then
      chat('abyssea maws opened: ' .. names(m.abyssea) .. ' | manual add: ' .. names(m.abysseaAdd) .. ' | manual remove: ' .. names(m.abysseaRemove)
        .. (type(m.abyssea) ~= 'table' and ' (opened list never set)' or ''))
      return
    end
    local z = zone_id_of(table.concat(args, ' ', 2), 'abyssea')
    if z and ABYSSEA_FROM_PRESENT[z] then z = ABYSSEA_FROM_PRESENT[z] end   -- present-day zone -> destination
    if not z or not ABYSSEA_DEST[z] then chat('unknown Abyssea maw zone (use the Abyssea destination name or id, or the present-day zone the maw sits in)', 123); return end
    if act == 'add' then m.abysseaAdd[z] = true; m.abysseaRemove[z] = nil
    elseif act == 'remove' then m.abysseaRemove[z] = true; m.abysseaAdd[z] = nil
    else chat('usage: //ci maw abyssea <add|remove|list> [zone]', 123); return end
    m.t = os.time(); m.source = maw_source(m, 'manual')
    mark({'travel'}); schedule_flush(0, 'manual')
    chat('abyssea maw ' .. act .. ': ' .. ((res.zones[z] and res.zones[z].en) or tostring(z)))
    return
  end
  if sub == 'list' then
    chat('maws opened: ' .. names(m.opened) .. ' | manual add: ' .. names(m.add) .. ' | manual remove: ' .. names(m.remove))
    return
  end
  local z = zone_id_of(table.concat(args, ' '), 'present')
  if z and MAW_PAIRS[z] then z = MAW_PAIRS[z] end
  if not z or not MAW_PRESENT[z] then chat('unknown maw zone (use the present-day zone name or id)', 123); return end
  if sub == 'add' then m.add[z] = true; m.remove[z] = nil
  elseif sub == 'remove' then m.remove[z] = true; m.add[z] = nil
  else chat('usage: //ci maw <add|remove|list> [zone]  or  //ci maw abyssea <add|remove|list> [zone]', 123); return end
  m.t = os.time(); m.source = maw_source(m, 'manual')
  mark({'travel'}); schedule_flush(0, 'manual')
  chat('maw ' .. sub .. ': ' .. res.zones[z].en)
end
windower.register_event('addon command', function(cmd, ...)
  local args = {...}
  cmd = (cmd or 'help'):lower()
  local ok, err = pcall(function()
    if cmd == 'help' or cmd == 'h' then for _, l in ipairs(HELP) do chat(l) end
    elseif cmd == 'update' or cmd == 'u' then cmd_update(args)
    elseif cmd == 'status' or cmd == 's' then cmd_status()
    elseif cmd == 'auto' then
      local map = {zone = 'auto_update_zone', login = 'auto_update_login', jobchange = 'auto_update_job_change', job = 'auto_update_job_change'}
      local k = args[1] and map[args[1]:lower()]
      if k and args[2] then settings[k] = (args[2]:lower() == 'on'); config.save(settings) end
      chat(string.format('auto zone=%s login=%s jobchange=%s', tostring(settings.auto_update_zone), tostring(settings.auto_update_login), tostring(settings.auto_update_job_change)))
    elseif cmd == 'log' then
      local info = {written = chat_logger.written}
      if ch then info.folder = (ch.dir .. '/logs'):gsub('/', '\\'); info.file = JL.file_name(ch.name, os.time()) end
      for _, line in ipairs(JL.command(settings, args[1], config.save, info)) do chat(line) end
      if args[1] and args[1]:lower() == 'on' and active and ch then
        local wi = windower.ffxi.get_info()
        local zid = wi and wi.zone
        local z = zid and res.zones[zid]
        if z and z.en then chat_logger.emit_zone(z.en, zid); ingest.flush_logs(true) end
      end
    elseif cmd == 'set' then cmd_set(args[1], table.concat(args, ' ', 2))
    elseif cmd == 'settings' then cmd_settings()
    elseif cmd == 'path' then chat('output root: ' .. output_root()); if ensure_char() then chat('data folder: ' .. ch.dir) end
    elseif cmd == 'reindex' then cmd_reindex()
    elseif cmd == 'checkparam' or cmd == 'cp' then
      if not ensure_char() then chat('not logged in', 123)
      else local ok, why = checkparam_send('manual'); if not ok then chat('checkparam not sent: ' .. tostring(why), 160) end end
    elseif cmd == 'request' then
      local w = args[1] and args[1]:lower()
      if not settings.allow_packet_requests then chat('allow_packet_requests is off', 123)
      elseif w == 'stats' or w == 'currencies' then request(w); chat('requested ' .. w)
      else chat('usage: //ci request <stats|currencies>', 123) end
    elseif cmd == 'capture' then
      local a = args[1] and args[1]:lower()
      if a == 'on' then capture_set(true) elseif a == 'off' then capture_set(false)
      elseif a == 'note' then capture_write({t = T.iso(), note = table.concat(args, ' ', 2)}); chat('note logged')
      else chat('usage: //ci capture <on|off|note text>', 123) end
    elseif cmd == 'maw' then cmd_maw(unpack(args))
    elseif cmd == 'import' and args[1] and args[1]:lower() == 'navrouter' then import_navrouter()
    else chat('unknown command; //ci help', 123) end
  end)
  if not ok then chat('error: ' .. tostring(err), 123) end
end)
crumb('characterinfo.lua top-level done')
