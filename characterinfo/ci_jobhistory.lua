-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_jobhistory.lua  (CharacterInfo 0.4.0) <Name>-data/job_history.json: an append-only list of the character's main/sub job
-- with the local time it was seen, so the site can tell which job a past fight was played on (Battle Stats).
-- Pure functions only (no Windower calls): characterinfo.lua reads the file, calls these, and writes the result with the atomic writer.
-- Entry: {timestamp = ISO 8601 with local offset, mainJob = {abbr, id, level}, subJob = {abbr, id, level} | null, trigger = 'login' | 'job_change'}
local M = {}
M.SECTION = 'job_history'

-- one entry from a Windower player table ({main_job_id, main_job_level, sub_job_id, sub_job_level}); nil when the main job is not known yet
function M.make_entry(J, res, iso, player, trigger)
  if type(player) ~= 'table' or type(res) ~= 'table' or type(res.jobs) ~= 'table' then return nil end
  local function job(id, level)
    if type(id) ~= 'number' or id <= 0 then return nil end
    local j = res.jobs[id]; if not j or type(j.ens) ~= 'string' then return nil end
    return {abbr = j.ens, id = id, level = tonumber(level) or 0}
  end
  local main = job(player.main_job_id, player.main_job_level)
  if not main then return nil end
  return {timestamp = iso, mainJob = main, subJob = job(player.sub_job_id, player.sub_job_level) or J.null, trigger = trigger}
end

-- the entries already on disk: accepts our document ({entries = [...]}) or a bare array; anything else is not a history we may overwrite
function M.entries_of(doc)
  if type(doc) ~= 'table' then return nil end
  local list = doc.entries
  if list == nil and doc.schemaVersion == nil and doc[1] ~= nil then list = doc end
  if type(list) ~= 'table' then return nil end
  return list
end

local function ids(e)
  if type(e) ~= 'table' or type(e.mainJob) ~= 'table' then return nil end
  local sub = type(e.subJob) == 'table' and e.subJob.id or 0
  return tostring(e.mainJob.id) .. '/' .. tostring(sub)
end

-- true when this entry should be appended: the first entry is always kept; later ones only when main or sub job differ from the last entry
-- (so a login with the same jobs, and a plain level change, add no noise). A job_change that changed the jobs is always kept.
function M.should_record(list, entry)
  if not entry then return false end
  local last = list and list[#list]
  if last == nil then return true end
  return ids(last) ~= ids(entry)
end

-- the new document: existing entries untouched, then the new one. 'header' is ci_build.header(ctx, 'job_history').
function M.append(J, header, list, entry)
  local out = J.array({})
  for i, e in ipairs(list or {}) do out[i] = e end
  out[#out + 1] = entry
  header.entries = out
  return header
end

-- read the file, decide, write. env = {J, path, read_file(path), write_atomic(path, body), encode(doc), header() -> section header table, entry}.
-- Returns 'written' | 'unchanged' | 'unreadable' (an existing file that is not a job history is left exactly as it is) | 'failed', err
function M.record(env)
  local raw = env.read_file(env.path)
  local list = {}
  if raw ~= nil and raw:match('%S') then
    list = M.entries_of(env.J.decode(raw))
    if not list then return 'unreadable' end
  end
  if not M.should_record(list, env.entry) then return 'unchanged' end
  local ok, err = env.write_atomic(env.path, env.encode(M.append(env.J, env.header(), list, env.entry)))
  if not ok then return 'failed', err end
  return 'written'
end
return M
