-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Site contributors
-- ci_json.lua  (CharacterInfo spec v0 reference encoder, Lua 5.1 compatible; decoder added for the addon build)
-- Why: Windower4/addons/libs/json.lua is a READER only (no encoder) and Lua cannot tell {} from [].
-- Rules: explicit json.array()/json.object() for anything that can be empty; keys sorted (stable output,
-- so "write only if changed" works); NaN/Inf/functions are errors; strings must be valid UTF-8 (else '?').
local M = {}
local ARRAY, OBJECT = {}, {}
local tags = setmetatable({}, {__mode = 'k'})
function M.array(t)  t = t or {}; tags[t] = ARRAY;  return t end
function M.object(t) t = t or {}; tags[t] = OBJECT; return t end
M.null = setmetatable({}, {__tostring = function() return 'null' end})

local esc = {['"'] = '\\"', ['\\'] = '\\\\', ['\b'] = '\\b', ['\f'] = '\\f', ['\n'] = '\\n', ['\r'] = '\\r', ['\t'] = '\\t'}
local function valid_utf8(s)  -- replaces invalid sequences by '?'
  local out, i, n = {}, 1, #s
  while i <= n do
    local c = s:byte(i)
    local len = (c < 0x80 and 1) or (c >= 0xC2 and c < 0xE0 and 2) or (c >= 0xE0 and c < 0xF0 and 3) or (c >= 0xF0 and c < 0xF5 and 4) or 0
    local ok = len > 0 and i + len - 1 <= n
    if ok then for j = 2, len do local b = s:byte(i + j - 1); if b < 0x80 or b > 0xBF then ok = false end end end
    if ok then out[#out + 1] = s:sub(i, i + len - 1); i = i + len else out[#out + 1] = '?'; i = i + 1 end
  end
  return table.concat(out)
end
local function enc_str(s)
  s = valid_utf8(s)
  return '"' .. s:gsub('[%c"\\]', function(c) return esc[c] or string.format('\\u%04x', c:byte()) end) .. '"'
end
local function enc_num(v)
  if v ~= v or v == math.huge or v == -math.huge then error('NaN/Inf is not valid JSON') end
  if v == math.floor(v) and math.abs(v) < 2^53 then return string.format('%d', v) end
  return string.format('%.14g', v)
end
local function is_array(t)
  local n, max = 0, 0
  for k in pairs(t) do
    if type(k) ~= 'number' or k < 1 or k ~= math.floor(k) then return false end
    n = n + 1; if k > max then max = k end
  end
  return n == max and n > 0
end
local function enc(v, indent, level, path)
  local tv = type(v)
  if v == nil or v == M.null then return 'null'
  elseif tv == 'boolean' then return tostring(v)
  elseif tv == 'number' then return enc_num(v)
  elseif tv == 'string' then return enc_str(v)
  elseif tv ~= 'table' then error('cannot encode ' .. tv .. ' at ' .. path) end
  local tag = tags[v]
  if tag == nil then
    if next(v) == nil then error('ambiguous empty table at ' .. path .. ' (wrap in json.array()/json.object())') end
    tag = is_array(v) and ARRAY or OBJECT
  end
  local nl, pad, pad2 = '', '', ''
  if indent then nl = '\n'; pad = string.rep(indent, level + 1); pad2 = string.rep(indent, level) end
  local parts = {}
  if tag == ARRAY then
    for i = 1, #v do parts[i] = pad .. enc(v[i], indent, level + 1, path .. '[' .. i .. ']') end
    if #parts == 0 then return '[]' end
    return '[' .. nl .. table.concat(parts, ',' .. nl) .. nl .. pad2 .. ']'
  end
  local keys = {}
  for k in pairs(v) do
    if type(k) ~= 'string' and type(k) ~= 'number' then error('bad key type at ' .. path) end
    keys[#keys + 1] = k
  end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  for i, k in ipairs(keys) do  -- numeric keys become strings: JSON keys are always strings
    parts[i] = pad .. enc_str(tostring(k)) .. ':' .. (indent and ' ' or '') .. enc(v[k], indent, level + 1, path .. '.' .. tostring(k))
  end
  if #parts == 0 then return '{}' end
  return '{' .. nl .. table.concat(parts, ',' .. nl) .. nl .. pad2 .. '}'
end
function M.encode(v, indent) return enc(v, indent, 0, '$') .. '\n' end  -- LF only, no BOM, trailing newline
-- Small strict decoder (addon extension, v0.2): reads back our own files (cache recovery, manifest, characters.json).
-- JSON null -> M.null, arrays/objects are tagged so a decode -> encode round trip is lossless.
local function dec_err(s, i, msg) error(string.format('json decode: %s at byte %d', msg, i), 0) end
local function skip(s, i) local _, e = s:find('^[ \n\r\t]*', i); return e + 1 end
local dec_val
local function dec_string(s, i)
  local out, j = {}, i + 1
  while true do
    local c = s:sub(j, j)
    if c == '' then dec_err(s, j, 'unterminated string') end
    if c == '"' then return table.concat(out), j + 1 end
    if c == '\\' then
      local e = s:sub(j + 1, j + 1)
      local map = {['"'] = '"', ['\\'] = '\\', ['/'] = '/', b = '\b', f = '\f', n = '\n', r = '\r', t = '\t'}
      if map[e] then out[#out + 1] = map[e]; j = j + 2
      elseif e == 'u' then
        local cp = tonumber(s:sub(j + 2, j + 5), 16) or dec_err(s, j, 'bad \\u escape'); j = j + 6
        if cp >= 0xD800 and cp <= 0xDBFF and s:sub(j, j + 1) == '\\u' then
          local lo = tonumber(s:sub(j + 2, j + 5), 16)
          if lo and lo >= 0xDC00 and lo <= 0xDFFF then cp = 0x10000 + (cp - 0xD800) * 0x400 + (lo - 0xDC00); j = j + 6 end
        end
        if cp < 0x80 then out[#out + 1] = string.char(cp)
        elseif cp < 0x800 then out[#out + 1] = string.char(0xC0 + math.floor(cp / 64), 0x80 + cp % 64)
        elseif cp < 0x10000 then out[#out + 1] = string.char(0xE0 + math.floor(cp / 4096), 0x80 + math.floor(cp / 64) % 64, 0x80 + cp % 64)
        else out[#out + 1] = string.char(0xF0 + math.floor(cp / 262144), 0x80 + math.floor(cp / 4096) % 64, 0x80 + math.floor(cp / 64) % 64, 0x80 + cp % 64) end
      else dec_err(s, j, 'bad escape') end
    else out[#out + 1] = c; j = j + 1 end
  end
end
dec_val = function(s, i)
  i = skip(s, i)
  local c = s:sub(i, i)
  if c == '{' then
    local t = M.object({}); i = skip(s, i + 1)
    if s:sub(i, i) == '}' then return t, i + 1 end
    while true do
      if s:sub(i, i) ~= '"' then dec_err(s, i, 'expected key') end
      local k; k, i = dec_string(s, i); i = skip(s, i)
      if s:sub(i, i) ~= ':' then dec_err(s, i, 'expected :') end
      t[k], i = dec_val(s, i + 1); i = skip(s, i)
      local d = s:sub(i, i); i = i + 1
      if d == '}' then return t, i elseif d ~= ',' then dec_err(s, i - 1, 'expected , or }') end
      i = skip(s, i)
    end
  elseif c == '[' then
    local t, n = M.array({}), 0; i = skip(s, i + 1)
    if s:sub(i, i) == ']' then return t, i + 1 end
    while true do
      n = n + 1; t[n], i = dec_val(s, i); i = skip(s, i)
      local d = s:sub(i, i); i = i + 1
      if d == ']' then return t, i elseif d ~= ',' then dec_err(s, i - 1, 'expected , or ]') end
    end
  elseif c == '"' then return dec_string(s, i)
  elseif s:sub(i, i + 3) == 'true' then return true, i + 4
  elseif s:sub(i, i + 4) == 'false' then return false, i + 5
  elseif s:sub(i, i + 3) == 'null' then return M.null, i + 4
  else
    local num = s:match('^-?%d+%.?%d*[eE]?[-+]?%d*', i)
    if not num or num == '' then dec_err(s, i, 'unexpected character') end
    return tonumber(num) or dec_err(s, i, 'bad number'), i + #num
  end
end
function M.decode(s)
  if type(s) ~= 'string' then return nil, 'not a string' end
  local ok, v, i = pcall(dec_val, s, 1)
  if not ok then return nil, v end
  if skip(s, i) <= #s then return nil, 'trailing data' end
  return v
end
return M
