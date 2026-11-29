-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
-- ci_time.lua  ISO 8601 with numeric offset. Do NOT use os.date('%z'): on Windows (MSVC CRT) %z prints the zone NAME, not +0100.
local M = {}
function M.iso(t)
  t = t or os.time()
  local lt = os.date('*t', t)
  local ut = os.date('!*t', t); ut.isdst = lt.isdst            -- same DST flag, else the offset is off by 1h in summer
  local off = os.difftime(os.time(lt), os.time(ut))            -- seconds east of UTC
  local sign = off < 0 and '-' or '+'; off = math.abs(off)
  return os.date('%Y-%m-%dT%H:%M:%S', t) .. string.format('%s%02d:%02d', sign, math.floor(off / 3600), math.floor(off % 3600 / 60))
end
return M
