-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for CharacterInfo 0.5.0: ci_ingest.lua (base64, snapshot push, log batching,
-- circuit-breaker backoff, disk fallback) and zone markers in ci_logger.lua + characterinfo.lua.
package.path = 'characterinfo/?.lua;' .. package.path
local ING = require('ci_ingest')
local JL = require('ci_logger')
local J = require('ci_json')

local pass, fail = 0, 0
local function check(name, cond)
  if cond then pass = pass + 1 else fail = fail + 1; io.stderr:write('FAIL: ' .. name .. '\n') end
end

-- 1. Pure-Lua base64 (including raw Shift-JIS / non-UTF8 bytes)
check('base64 empty', ING.base64('') == '')
check('base64 ascii', ING.base64('hello') == 'aGVsbG8=')
check('base64 padding 1', ING.base64('hi') == 'aGk=')
check('base64 padding 2', ING.base64('a') == 'YQ==')
local sjis = string.char(0x81, 0x9A, 0x20, 0x41) -- Shift-JIS star + ' A'
check('base64 raw bytes safe', ING.base64(sjis) == 'gZogQQ==')

-- 2. Section normalization
check('normalize status', ING.normalize_section('status') == 'status')
check('normalize bag', ING.normalize_section('bags/inventory') == 'bag:inventory')
check('normalize bag upper', ING.normalize_section('bags/Wardrobe2') == 'bag:wardrobe2')

-- 3. Snapshot push + circuit-breaker backoff + recovery
local t = 100
local calls = {}
local next_ok = true
local ing = ING.new({
  enabled = function() return true end,
  url = function() return 'http://127.0.0.1:8765/' end,
  timeout = function() return 0.2 end,
  now = function() return t end,
  encode_json = function(d) return J.encode(d) end,
  post = function(url, body, to)
    calls[#calls + 1] = {url = url, body = body, timeout = to}
    if next_ok then return true, 200, nil end
    return false, 0, 'connection refused'
  end,
  batch_max_lines = 3,
  batch_flush_seconds = 5,
  backoff_seconds = 30,
})

local ok1, st1 = ing.push_snapshot('scratcht', 'Scratcht', 'status', {mainJob = {abbr = 'RDM'}}, '2026-12-24T12:00:00+01:00')
check('snapshot push succeeds', ok1 == true and st1 == 200)
check('snapshot URL trimmed', calls[1].url == 'http://127.0.0.1:8765/api/ingest/snapshot')
check('snapshot short timeout', calls[1].timeout == 0.2)
check('snapshot counter', ing.sent_snapshots == 1)

-- Failure triggers 30s backoff
next_ok = false
local ok2 = ing.push_snapshot('scratcht', 'Scratcht', 'skills', {updatedAt = '2026-12-24T12:00:00+01:00'})
check('snapshot failure returns false', ok2 == false and ing.failures == 1)
t = 110
local ok3, r3 = ing.push_snapshot('scratcht', 'Scratcht', 'skills', {updatedAt = '2026-12-24T12:00:00+01:00'})
check('skipped during backoff (no HTTP call)', ok3 == false and r3 == 'backoff' and #calls == 2)

-- After 30s backoff expires, retries and recovers
t = 131
next_ok = true
local ok4 = ing.push_snapshot('scratcht', 'Scratcht', 'skills', {updatedAt = '2026-12-24T12:00:00+01:00'})
check('recovers after backoff', ok4 == true and #calls == 3 and ing.backoff_until == 0)

-- 4. Log batching (line count threshold and time threshold)
local before_calls = #calls
ing.queue_log_lines('scratcht', 'Scratcht', 'Scratcht_2026.12.24.log', '2026-12-24', {'[12:00:01] line 1'})
check('1 line stays buffered', #calls == before_calls)
ing.queue_log_lines('scratcht', 'Scratcht', 'Scratcht_2026.12.24.log', '2026-12-24', {'[12:00:02] line 2', '[12:00:03] line 3'})
check('3 lines trigger batch flush', #calls == before_calls + 1 and ing.sent_batches == 1 and ing.sent_lines == 3)
check('log-batch URL', calls[#calls].url == 'http://127.0.0.1:8765/api/ingest/log-batch')
check('log-batch uses text_b64', calls[#calls].body:find('text_b64', 1, true) ~= nil)

-- Time threshold flush
ing.queue_log_lines('scratcht', 'Scratcht', 'Scratcht_2026.12.24.log', '2026-12-24', {'[12:00:04] line 4'})
t = t + 6
ing.flush_logs(false)
check('time threshold flushes', ing.sent_batches == 2 and ing.sent_lines == 4)

-- 5. Zone marker in ci_logger.lua
local appended = {}
local hook_lines = {}
local logger = JL.new({
  enabled = function() return true end,
  character = function() return {name = 'Scratcht', dir = '/tmp/s', key = 'scratcht'} end,
  now = function() return 1766577600 end,
  mkdirs = function() return true end,
  append = function(p, d) appended[#appended + 1] = d; return true end,
  on_lines = function(c, fn, dt, lines) for _, l in ipairs(lines) do hook_lines[#hook_lines + 1] = l end end,
})
logger.emit_zone('Escha - Ru\'Aun', 289)
check('zone marker written to disk', #appended == 1 and appended[1]:find("%[CharacterInfo%] zone: Escha %- Ru'Aun %(289%)") ~= nil)
check('zone marker forwarded to on_lines', #hook_lines == 1 and hook_lines[1]:find('[CharacterInfo] zone: Escha - Ru\'Aun (289)', 1, true) ~= nil)

-- 6. Source checks on characterinfo.lua and UTF-8 without BOM
local f = assert(io.open('characterinfo/characterinfo.lua', 'rb'))
local src = f:read('*a'); f:close()
check('characterinfo.lua version 0.5.0', src:find("_addon.version = '0.5.0'", 1, true) ~= nil)
check('characterinfo.lua requires ci_ingest', src:find("require('ci_ingest')", 1, true) ~= nil)
check('characterinfo.lua no UTF-8 BOM', src:sub(1, 3) ~= string.char(0xEF, 0xBB, 0xBF))

local fi = assert(io.open('characterinfo/ci_ingest.lua', 'rb'))
local isrc = fi:read('*a'); fi:close()
check('ci_ingest.lua no UTF-8 BOM', isrc:sub(1, 3) ~= string.char(0xEF, 0xBB, 0xBF))

print(string.format('test_ingest.lua: %d passed, %d failed', pass, fail))
if fail > 0 then os.exit(1) end
