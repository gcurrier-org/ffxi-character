-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline checks for CharacterInfo 0.4.0: ci_jobhistory.lua (job_history.json entries, de-duplication, append-only file writes with the
-- atomic writer) and the hooks in characterinfo.lua. Plain Lua 5.1; no Windower needed.
-- Run from the repository root: lua tools/addon-tests/test_job_history.lua
local here = arg and arg[0] and arg[0]:match('^(.*)[/\\]') or '.'
local root = here .. '/../..'
package.path = root .. '/characterinfo/?.lua;' .. package.path
local JH = require('ci_jobhistory')
local J = require('ci_json')
local IO = require('ci_io')
local T = require('ci_time')

local fails, n = 0, 0
local function check(name, cond, detail)
  n = n + 1
  if cond then print('PASS ' .. name) else fails = fails + 1; print('FAIL ' .. name .. (detail and (' - ' .. tostring(detail)) or '')) end
end

local res = {jobs = {[3] = {ens = 'WHM', en = 'White Mage'}, [4] = {ens = 'BLM', en = 'Black Mage'}, [5] = {ens = 'RDM', en = 'Red Mage'}}}
local function player(m, ml, s, sl) return {main_job_id = m, main_job_level = ml, sub_job_id = s, sub_job_level = sl} end
local function entry(p, trig, iso) return JH.make_entry(J, res, iso or '2026-12-20T19:00:00+01:00', p, trig) end

-- entries -----------------------------------------------------------------------------------------------------
local e = entry(player(5, 99, 3, 49), 'login')
check('entry: timestamp, main {abbr,id,level}, sub {abbr,id,level}, trigger', e and e.timestamp == '2026-12-20T19:00:00+01:00' and e.trigger == 'login'
  and e.mainJob.abbr == 'RDM' and e.mainJob.id == 5 and e.mainJob.level == 99 and e.subJob.abbr == 'WHM' and e.subJob.id == 3 and e.subJob.level == 49)
local e2 = entry(player(4, 75, 0, 0), 'job_change')
check('entry: no sub job is JSON null, job_change trigger kept', e2 and e2.subJob == J.null and e2.trigger == 'job_change' and e2.mainJob.abbr == 'BLM')
check('entry: main job not known yet (id 0, nil, unknown id) gives nothing', entry(player(0, 0, 0, 0), 'login') == nil and entry(nil, 'login') == nil and entry({}, 'login') == nil and entry(player(99, 1, 0, 0), 'login') == nil)
check('entry: a sub job id the resources do not know is recorded as null, not guessed', entry(player(5, 99, 77, 10), 'login').subJob == J.null)
check('entry: timestamp is the caller\'s ISO string with a numeric offset (ci_time)', T.iso(1766253600):match('^%d%d%d%d%-%d%d%-%d%dT%d%d:%d%d:%d%d[+-]%d%d:%d%d$') ~= nil)

-- de-duplication ----------------------------------------------------------------------------------------------
local first = entry(player(5, 99, 3, 49), 'login')
check('should_record: first entry of a new or empty history is always kept (login)', JH.should_record(nil, first) and JH.should_record({}, first))
check('should_record: first entry is kept on job_change too', JH.should_record({}, entry(player(5, 99, 3, 49), 'job_change')))
local hist = {first}
check('should_record: login with the same main and sub adds nothing', not JH.should_record(hist, entry(player(5, 99, 3, 49), 'login')))
check('should_record: a level change alone adds nothing', not JH.should_record(hist, entry(player(5, 99, 3, 50), 'job_change')) and not JH.should_record(hist, entry(player(5, 98, 3, 49), 'login')))
check('should_record: main job changed is recorded (job_change)', JH.should_record(hist, entry(player(3, 99, 5, 49), 'job_change')))
check('should_record: sub job changed only is recorded', JH.should_record(hist, entry(player(5, 99, 4, 49), 'job_change')))
check('should_record: sub job removed is recorded', JH.should_record(hist, entry(player(5, 99, 0, 0), 'job_change')))
check('should_record: login after the jobs changed while the addon was off is recorded', JH.should_record(hist, entry(player(4, 99, 3, 49), 'login')))
check('should_record: no entry, no write', not JH.should_record(hist, nil))

-- reading what is on disk ---------------------------------------------------------------------------------------
check('entries_of: our document', #JH.entries_of({schemaVersion = '0.2', entries = {first, e2}}) == 2)
check('entries_of: a bare array is accepted', #JH.entries_of({first}) == 1)
check('entries_of: junk is refused', JH.entries_of('x') == nil and JH.entries_of(nil) == nil and JH.entries_of({schemaVersion = '0.2', section = 'status'}) == nil and JH.entries_of({entries = 5}) == nil)

-- the file, with the real atomic writer ---------------------------------------------------------------------------
local tmpdir = os.tmpname(); os.remove(tmpdir); assert(os.execute('mkdir -p "' .. tmpdir .. '"') == 0 or true)
local path = tmpdir .. '/job_history.json'
local function read_file(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local function env(ent) return {J = J, path = path, read_file = read_file, write_atomic = IO.write_atomic, encode = function(doc) return J.encode(doc, '  ') end,
  header = function() return {schemaVersion = '0.2', section = JH.SECTION, updatedAt = ent.timestamp, character = {name = 'Testchar', key = 'testchar'},
    generator = {addon = 'CharacterInfo', version = '0.4.0'}, trigger = ent.trigger} end, entry = ent} end
local function history() local d = J.decode(read_file(path) or ''); return d and d.entries end

check('file: first login creates job_history.json with one entry', JH.record(env(entry(player(5, 99, 3, 49), 'login', '2026-12-20T19:00:00+01:00'))) == 'written' and #history() == 1)
local doc = J.decode(read_file(path))
check('file: header like the other files (schemaVersion, section, updatedAt, character, generator)', doc.schemaVersion == '0.2' and doc.section == 'job_history' and doc.character.key == 'testchar' and doc.generator.addon == 'CharacterInfo')
check('file: the entry on disk has exactly timestamp, mainJob, subJob, trigger', history()[1].timestamp == '2026-12-20T19:00:00+01:00' and history()[1].trigger == 'login'
  and history()[1].mainJob.abbr == 'RDM' and history()[1].mainJob.level == 99 and history()[1].subJob.abbr == 'WHM')
check('file: a login with unchanged jobs writes nothing', JH.record(env(entry(player(5, 99, 3, 49), 'login', '2026-12-20T20:00:00+01:00'))) == 'unchanged' and #history() == 1)
check('file: a job change appends and keeps the earlier entry', JH.record(env(entry(player(3, 99, 5, 49), 'job_change', '2026-12-20T21:30:00+01:00'))) == 'written'
  and #history() == 2 and history()[1].mainJob.abbr == 'RDM' and history()[2].mainJob.abbr == 'WHM' and history()[2].trigger == 'job_change' and history()[2].timestamp == '2026-12-20T21:30:00+01:00')
check('file: a later login with the same jobs adds nothing, a swap back is recorded', JH.record(env(entry(player(3, 99, 5, 49), 'login', '2026-12-21T08:00:00+01:00'))) == 'unchanged'
  and JH.record(env(entry(player(5, 99, 3, 49), 'job_change', '2026-12-21T09:00:00+01:00'))) == 'written' and #history() == 3)
check('file: no .tmp or .old left behind', read_file(path .. '.tmp') == nil and read_file(path .. '.old') == nil)

local f = io.open(path, 'wb'); f:write(''); f:close()
check('file: an empty file counts as new and gets its first entry', JH.record(env(entry(player(5, 99, 3, 49), 'login'))) == 'written' and #history() == 1)
f = io.open(path, 'wb'); f:write('{"entries": [ nonsense'); f:close()
check('file: a file that cannot be read is left exactly as it is', JH.record(env(entry(player(5, 99, 3, 49), 'login'))) == 'unreadable' and read_file(path) == '{"entries": [ nonsense')
f = io.open(path, 'wb'); f:write(J.encode({entries = J.array({first})})); f:close()
check('file: an older document without a header keeps its entries when appended to', JH.record(env(entry(player(4, 75, 0, 0), 'job_change'))) == 'written' and #history() == 2 and history()[1].mainJob.abbr == 'RDM')
check('file: write failure is reported, not thrown', select(1, JH.record({J = J, path = path, read_file = read_file, write_atomic = function() return false, 'disk' end, encode = tostring,
  header = function() return {} end, entry = entry(player(3, 99, 5, 49), 'job_change')})) == 'failed')
os.execute('rm -rf "' .. tmpdir .. '"')

-- characterinfo.lua hooks -------------------------------------------------------------------------------------
local src = assert(io.open(root .. '/characterinfo/characterinfo.lua')):read('*a')
check('characterinfo.lua: version 0.4.0+', src:find("_addon.version = '0%.[4-9]%.%d+'") ~= nil)
check('characterinfo.lua: loads ci_jobhistory', src:find("require%('ci_jobhistory'%)") ~= nil)
check('characterinfo.lua: records a login entry when the login window ends', src:find("ensure_dirs%(%)%s*\n%s*record_jobs%('login'%)") ~= nil)
check('characterinfo.lua: records a job_change entry in the job change handler', src:match("register_event%('job change'.-record_jobs%('job_change'") ~= nil)
check('characterinfo.lua: job_history.json is a file the addon owns (recovered on load) but not a manifest section', src:find("'manifest.json', 'job_history.json'", 1, true) ~= nil
  and not src:match("SECTION_ORDER = {[^}]*job_history"))

print(string.format('addon job history tests: %d/%d passed', n - fails, n))
os.exit(fails == 0 and 0 or 1)
