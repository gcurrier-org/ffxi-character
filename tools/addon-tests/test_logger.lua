-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for CharacterInfo 0.4.0 chat/battle logging (ci_logger.lua) and its hooks in characterinfo.lua.
-- Plain Lua 5.1; no Windower needed. Run from the repository root:
--   lua tools/addon-tests/test_logger.lua                          unit checks
--   lua tools/addon-tests/test_logger.lua --replay <in.log> <outdir> <Name> <YYYY-MM-DD> <HH:MM:SS>
--       feeds every non-empty line of <in.log> through the logger (clock +2 s per line) into <outdir>/<Name>-data/logs/, for the Python round-trip test
local here = arg and arg[0] and arg[0]:match('^(.*)[/\\]') or '.'
local root = here .. '/../..'
package.path = root .. '/characterinfo/?.lua;' .. package.path
local JL = require('ci_logger')

local function sh(cmd) return os.execute(cmd) end
local function read_file(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local function exists(p) local f = io.open(p, 'rb'); if f then f:close(); return true end return false end
local function mkdirs(p) sh('mkdir -p "' .. p .. '"'); return exists(p .. '/.') or sh('test -d "' .. p .. '"') == 0 end
local function append(path, data) local f, e = io.open(path, 'ab'); if not f then return false, e end f:write(data); f:close(); return true end
local function at(y, mo, d, h, mi, s) return os.time({year = y, month = mo, day = d, hour = h, min = mi, sec = s}) end

-- replay mode -----------------------------------------------------------------------------------------------------
if arg[1] == '--replay' then
  local infile, outdir, name, date, clock = arg[2], arg[3], arg[4], arg[5], arg[6]
  local y, mo, d = date:match('^(%d+)-(%d+)-(%d+)$'); local h, mi, s = clock:match('^(%d+):(%d+):(%d+)$')
  local t = at(tonumber(y), tonumber(mo), tonumber(d), tonumber(h), tonumber(mi), tonumber(s))
  local L = JL.new({enabled = function() return true end, character = function() return {name = name, dir = outdir .. '/' .. name .. '-data'} end,
    now = function() return t end, mkdirs = mkdirs, append = append})
  local f = assert(io.open(infile, 'rb'))
  for line in f:lines() do
    line = line:gsub('\r$', '')
    if line ~= '' then L.handle(line, line, 0, 0, false); t = t + 2 end
  end
  f:close()
  print('replayed ' .. L.written .. ' lines')
  os.exit(0)
end

local fails, n = 0, 0
local function check(name, cond, detail)
  n = n + 1
  if cond then print('PASS ' .. name) else fails = fails + 1; print('FAIL ' .. name .. (detail and (' - ' .. tostring(detail)) or '')) end
end

local tmp = os.tmpname(); os.remove(tmp); sh('mkdir -p "' .. tmp .. '"')
local clock = at(2026, 12, 20, 19, 0, 0)
local enabled, current, warns, mk = true, {name = 'Testchar', dir = tmp .. '/Testchar-data'}, {}, 0
local L = JL.new({
  enabled = function() return enabled end, character = function() return current end, now = function() return clock end,
  mkdirs = function(p) mk = mk + 1; return mkdirs(p) end, append = append, warn = function(m) warns[#warns + 1] = m end,
})
local function line_of(path) return read_file(path) end
local day1 = tmp .. '/Testchar-data/logs/Testchar_2026.12.20.log'

-- stripping (Windower's chat.lua: strip_colors removes 0x1E/0x1F/0x7F plus the next byte; strip_auto_translate removes EF 27 / EF 28) ----
check('strip_colors: colour bytes 1E, 1F, 7F take the following code byte with them', JL.strip_colors('\30\1Hello \31\15there\127\2!') == 'Hello there!')
check('strip_auto_translate: EF 27 and EF 28 removed, the words between stay', JL.strip_auto_translate('\239\39Fire\239\40 now') == 'Fire now')
check('strip_format: both, in the same order as Windower', JL.strip_format('\30\2A\239\39B\239\40\31\1C') == 'ABC')
check('strip_format: other control bytes (0x07 segment separator) are kept', JL.strip_format('a\7b') == 'a\7b')
check('strip_format: matches the Windower definition on a long mixed sample', (function()
  local s = 'x\30\1y\31\9z\127\3\239\39w\239\40v\239\41u'      -- EF 29 is not a tag Windower strips
  return JL.strip_format(s) == 'xyzw' .. 'v' .. '\239\41u' end)())
local ls = JL.lines('one\r\ntwo\rthree\nfour')
check('lines: CRLF, CR and LF inside one text become separate lines', #ls == 4 and ls[1] == 'one' and ls[2] == 'two' and ls[3] == 'three' and ls[4] == 'four')
check('lines: empty, whitespace-only and format-only text give nothing', #JL.lines('') == 0 and #JL.lines('   \t ') == 0 and #JL.lines('\r\n\r\n') == 0 and #JL.lines('\30\1') == 0 and #JL.lines(nil) == 0 and #JL.lines(5) == 0)
check('lines: a blank line between two lines is dropped, the lines are not trimmed', (function() local r = JL.lines('a \n\n b') return #r == 2 and r[1] == 'a ' and r[2] == ' b' end)())

-- formatting and paths --------------------------------------------------------------------------------------------
check('stamp: [HH:MM:SS] with one trailing space (the format the site parses)', JL.stamp(clock) == '[19:00:00] ')
check('file_name: <Name>_YYYY.MM.DD.log with dots', JL.file_name('Testchar', clock) == 'Testchar_2026.12.20.log')
L.handle('Testchar hits the Goblin for 100 points of damage.', 'Testchar hits the Goblin for 100 points of damage.', 0, 0, false)
check('first line creates <Name>-data/logs and the day file', exists(day1))
check('line format: [HH:MM:SS] text, LF ended, no BOM', line_of(day1) == '[19:00:00] Testchar hits the Goblin for 100 points of damage.\n')
clock = clock + 5
L.handle('orig', '\30\1Colour \239\39text\239\40\r\nsecond line', 0, 0, false)
check('modified text (2nd event argument) is used, format codes stripped, embedded newline splits into stamped lines', line_of(day1) ==
  '[19:00:00] Testchar hits the Goblin for 100 points of damage.\n[19:00:05] Colour text\n[19:00:05] second line\n')
L.handle('only original', nil, 0, 0, false)
check('without modified text the original is used', (line_of(day1) or ''):find('%[19:00:05%] only original\n$') ~= nil)
check('the logs folder is created once per folder, not per line', mk == 1, mk)
check('lines written counted', L.written == 4, L.written)

-- skipping --------------------------------------------------------------------------------------------------------
local before = line_of(day1)
L.handle('blocked line', 'blocked line', 0, 0, true)
L.handle('x', '', 0, 0, false); L.handle('x', '   ', 0, 0, false); L.handle('x', '\30\1\r\n', 0, 0, false); L.handle(nil, nil, 0, 0, false)
check('blocked, empty, whitespace-only and non-string text are skipped', line_of(day1) == before)
enabled = false
L.handle('disabled', 'disabled', 0, 0, false)
check('nothing is written while chat_log is off', line_of(day1) == before)
enabled = true
local saved = current; current = nil
L.handle('logged out', 'logged out', 0, 0, false)
check('nothing is written when no character is active (not logged in / login window)', line_of(day1) == before)
current = {name = '', dir = tmp}; L.handle('x', 'x', 0, 0, false); current = {name = 'A'}; L.handle('x', 'x', 0, 0, false)
check('an unusable character record is ignored', line_of(day1) == before and #warns == 0)
current = saved

-- midnight, character switch ---------------------------------------------------------------------------------------
clock = at(2026, 12, 20, 23, 59, 59)
L.handle('late', 'late', 0, 0, false)
clock = at(2026, 12, 21, 0, 0, 1)
L.handle('early', 'early', 0, 0, false)
local day2 = tmp .. '/Testchar-data/logs/Testchar_2026.12.21.log'
check('rolls over at midnight: the 21st gets its own file', line_of(day2) == '[00:00:01] early\n' and (line_of(day1) or ''):find('%[23:59:59%] late\n$') ~= nil)
current = {name = 'Altchar', dir = tmp .. '/Altchar-data'}
L.handle('alt line', 'alt line', 0, 0, false)
local alt = tmp .. '/Altchar-data/logs/Altchar_2026.12.21.log'
check('follows a character switch to that character\'s own data folder', line_of(alt) == '[00:00:01] alt line\n' and line_of(day2) == '[00:00:01] early\n')
current = {name = 'Testchar', dir = tmp .. '/Testchar-data'}
L.handle('back', 'back', 0, 0, false)
check('and back again, no folder re-creation', line_of(day2) == '[00:00:01] early\n[00:00:01] back\n' and mk == 2, mk)
check('only the two data folders got a logs folder; nothing is written outside <Name>-data/logs', exists(tmp .. '/Altchar-data/logs') and not exists(tmp .. '/logs'))

-- failures are reported once, never thrown ----------------------------------------------------------------------------
local W = {}
local L2 = JL.new({enabled = function() return true end, character = function() return {name = 'Nope', dir = tmp .. '/Nope-data'} end, now = function() return clock end,
  mkdirs = function() return false end, append = append, warn = function(m) W[#W + 1] = m end})
L2.handle('a', 'a', 0, 0, false); L2.handle('b', 'b', 0, 0, false)
check('a folder that cannot be created is reported once and nothing is written', #W == 1 and W[1]:find('cannot create', 1, true) and not exists(tmp .. '/Nope-data'))
local W3 = {}
local L3 = JL.new({enabled = function() return true end, character = function() return {name = 'X', dir = tmp} end, now = function() return clock end,
  mkdirs = function() return true end, append = function() return false, 'disk full' end, warn = function(m) W3[#W3 + 1] = m end})
L3.handle('a', 'a', 0, 0, false); L3.handle('b', 'b', 0, 0, false)
check('a failed write is reported once', #W3 == 1 and W3[1]:find('disk full', 1, true))
local L4 = JL.new({enabled = function() error('boom') end, character = function() return nil end, now = os.time, mkdirs = mkdirs, append = append, warn = function(m) W3[#W3 + 1] = m end})
check('an error inside the handler never escapes', pcall(L4.handle, 'a', 'a', 0, 0, false) == true)

-- //ci log on | off | status -----------------------------------------------------------------------------------------
check('default is off', JL.DEFAULT == false)
local settings, saves = {chat_log = JL.DEFAULT}, 0
local function save(s) saves = saves + 1; assert(s == settings) end
local st = JL.command(settings, 'status', save, {folder = 'F:\\x\\Testchar-data\\logs', file = 'Testchar_2026.12.20.log', written = 3})
check('status: off by default, says how to turn on, saves nothing', #st >= 1 and st[1]:find('is off', 1, true) and st[1]:find('//ci log on', 1, true) and saves == 0 and settings.chat_log == false)
local on = JL.command(settings, 'on', save, {folder = 'F:\\x\\Testchar-data\\logs'})
check('on: persists true (settings saved once) and names the folder', settings.chat_log == true and saves == 1 and on[1]:find('Testchar-data', 1, true) and on[1]:find('[HH:MM:SS]', 1, true))
st = JL.command(settings, 'status', save, {folder = 'F:\\x\\Testchar-data\\logs', file = 'Testchar_2026.12.20.log', written = 3})
check('status after on: on, folder, today\'s file, lines this session', st[1]:find('is on', 1, true) and st[2]:find('folder: F:', 1, true) and st[3]:find('Testchar_2026.12.20.log', 1, true) and st[3]:find('3', 1, true))
JL.command(settings, 'OFF', save, nil)
check('off (any case): persists false', settings.chat_log == false and saves == 2)
check('no argument shows the status, an unknown argument shows usage and changes nothing', JL.command(settings, nil, save, nil)[1]:find('is off', 1, true) and JL.command(settings, 'maybe', save, nil)[1]:find('usage:', 1, true) and saves == 2)

-- source checks: the hooks in characterinfo.lua, files are UTF-8 without BOM, read-only toward the game ----------------------
local src = read_file(root .. '/characterinfo/characterinfo.lua')
check('characterinfo.lua: loads ci_logger and the chat_log setting defaults to JL.DEFAULT (false)', src:find("require('ci_logger')", 1, true) and src:find('chat_log = JL.DEFAULT', 1, true))
check('characterinfo.lua: the incoming text event feeds the logger (all five arguments)', src:find("register_event('incoming text', function(original, modified, original_mode, modified_mode, blocked)", 1, true)
  and src:find('chat_logger.handle(original, modified, original_mode, modified_mode, blocked)', 1, true))
check('characterinfo.lua: the logger handler returns nothing (cannot block or change a line)', not src:find('return chat_logger.handle', 1, true))
check('characterinfo.lua: //ci log is a command and is in the help', src:find("cmd == 'log'", 1, true) and src:find('//ci log on|off|status', 1, true))
check('characterinfo.lua: the logger only runs once the login window is over, for the active character', src:find('if active and ch then return {name = ch.name, dir = ch.dir}', 1, true))
check('characterinfo.lua: chat logs are not a manifest section and not one of the files the addon rewrites', not src:match("SECTION_ORDER = {[^}]*log") and not src:match("local function all_known_rel%(%).-return l"):find('logs', 1, true))
local lsrc = read_file(root .. '/characterinfo/ci_logger.lua')
check('ci_logger.lua: no packets, no injection, no game commands', not lsrc:find('packets', 1, true) and not lsrc:find('inject', 1, true) and not lsrc:find('send_command', 1, true) and not lsrc:find('input', 1, true))
local bom = true
for _, f in ipairs({'characterinfo.lua', 'ci_logger.lua', 'ci_jobhistory.lua', 'ci_build.lua', 'ci_io.lua'}) do
  local s = read_file(root .. '/characterinfo/' .. f)
  if not s or s:sub(1, 3) == '\239\187\191' then bom = false end
end
for _, f in ipairs({'test_logger.lua', 'test_job_history.lua'}) do
  local s = read_file(here .. '/' .. f); if not s or s:sub(1, 3) == '\239\187\191' then bom = false end
end
check('Lua files are UTF-8 without a BOM', bom)
check('characterinfo.lua: version is still 0.4.0', src:find("_addon.version = '0.4.0'", 1, true) ~= nil)

sh('rm -rf "' .. tmp .. '"')
print(string.format('addon logger tests: %d/%d passed', n - fails, n))
os.exit(fails == 0 and 0 or 1)
