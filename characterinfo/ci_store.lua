-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
-- ci_store.lua  Lua-literal serializer for the addon's private caches (data/_cache/*.lua) + sandboxed loader.
-- Only numbers, strings, booleans and nested tables are stored. Loading runs the file with an EMPTY environment.
local M = {}
local function ser(v, ind, out)
  local tv = type(v)
  if tv == 'number' then out[#out + 1] = (v == math.floor(v) and math.abs(v) < 2^53) and string.format('%d', v) or string.format('%.17g', v)
  elseif tv == 'string' then out[#out + 1] = string.format('%q', v)
  elseif tv == 'boolean' then out[#out + 1] = tostring(v)
  elseif tv == 'table' then
    local keys = {}
    for k, x in pairs(v) do
      local tk, tx = type(k), type(x)
      if (tk == 'string' or tk == 'number') and (tx == 'table' or tx == 'string' or tx == 'number' or tx == 'boolean') then keys[#keys + 1] = k end
    end
    table.sort(keys, function(a, b) if type(a) == type(b) then return a < b end return type(a) == 'number' end)
    out[#out + 1] = '{\n'
    for _, k in ipairs(keys) do
      out[#out + 1] = ind .. '  ' .. (type(k) == 'number' and string.format('[%d]', k) or string.format('[%q]', k)) .. ' = '
      ser(v[k], ind .. '  ', out); out[#out + 1] = ',\n'
    end
    out[#out + 1] = ind .. '}'
  else out[#out + 1] = 'nil' end
end
function M.serialize(v, comment)
  local out = {'-- ', comment or 'CharacterInfo cache (internal; never read by the site)', '\nreturn '}
  ser(v, '', out); out[#out + 1] = '\n'
  return table.concat(out)
end
-- run a Lua data file with no access to globals (os/io/windower are not reachable from it)
function M.load_sandboxed(path, env)
  local f = io.open(path, 'rb'); if not f then return nil, 'missing' end
  local src = f:read('*a'); f:close()
  if src:byte(1) == 27 then return nil, 'binary chunk refused' end
  local chunk, err = loadstring(src, '=' .. path)
  if not chunk then return nil, err end
  env = env or {}
  setfenv(chunk, env)
  local ok, v = pcall(chunk)
  if not ok then return nil, v end
  return v, env
end
return M
