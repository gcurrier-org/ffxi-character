-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_io.lua  (CharacterInfo spec v0) safe file replace for Windower 4 / Windows.
-- Facts: C rename() on Windows FAILS when the target exists (MS CRT docs: "The new name must not be the name of an
-- existing file"); navrouter.lua:427-428 already uses os.remove + os.rename inside Windower, so both exist there.
-- Pattern:  write <file>.tmp (binary, LF) -> verify -> rename <file> to <file>.old -> rename .tmp to <file> -> remove .old
-- A crash can only leave: (a) <file> + stray .tmp  (b) <file>.old + <file>.tmp (no <file>) -> recover() fixes both on load.
local M = {}
local function exists(p) local f = io.open(p, 'rb'); if f then f:close(); return true end return false end
local function read_all(p) local f = io.open(p, 'rb'); if not f then return nil end local s = f:read('*a'); f:close(); return s end
local function looks_complete(s) return s ~= nil and #s > 1 and s:match('[%]}]%s*$') ~= nil end

function M.write_atomic(path, body)
  local tmp, old = path .. '.tmp', path .. '.old'
  local f, err = io.open(tmp, 'wb'); if not f then return false, 'open tmp: ' .. tostring(err) end
  local ok, werr = f:write(body); f:flush(); f:close()
  if not ok then os.remove(tmp); return false, 'write: ' .. tostring(werr) end
  if read_all(tmp) ~= body then os.remove(tmp); return false, 'verify failed' end
  os.remove(old)                                   -- ignore: usually absent
  if exists(path) then
    local r, e = os.rename(path, old); if not r then os.remove(tmp); return false, 'rename old: ' .. tostring(e) end
  end
  local r, e = os.rename(tmp, path)
  if not r then
    if exists(old) then os.rename(old, path) end   -- roll back
    os.remove(tmp); return false, 'rename new: ' .. tostring(e)
  end
  os.remove(old)
  return true
end

-- call for each known file path on addon load (and before the first write)
function M.recover(path)
  local tmp, old = path .. '.tmp', path .. '.old'
  if not exists(path) then
    if exists(tmp) and looks_complete(read_all(tmp)) then os.rename(tmp, path)
    elseif exists(old) then os.rename(old, path) end
  end
  os.remove(tmp); os.remove(old)                   -- only ever touches OUR sibling names
end
return M
