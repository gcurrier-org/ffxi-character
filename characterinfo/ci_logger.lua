-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_logger.lua  (CharacterInfo 0.4.0) built-in chat/battle log: every line the game prints is appended, with a [HH:MM:SS] stamp, to
-- <Name>-data/logs/<Name>_YYYY.MM.DD.log, the same file layout and line format the site's Battle Stats page reads, so no extra Windower
-- addon is needed. Off by default (//ci log on). Read-only toward the game: it only listens to 'incoming text' and never blocks, changes
-- or sends anything. Not a manifest section. The module has no Windower calls; characterinfo.lua passes the environment in.
--
-- Text handling mirrors Windower's own Logger addon (verified on PC1, 2026-12-21, Windower4/addons/Logger/Logger.lua and libs/chat.lua):
--   * Logger listens to 'incoming text' as (_, text, _, _, blocked): it uses the SECOND argument (the text after other addons changed it)
--     and skips blocked or empty text;
--   * text:strip_format() = strip_colors() then strip_auto_translate(), where
--       strip_colors()          removes each of the bytes 0x1E 0x1F 0x7F together with the ONE byte after it (the colour code);
--       strip_auto_translate()  removes the two-byte tags 0xEF 0x27 and 0xEF 0x28 (auto-translate open / close).
-- Bytes are written as received (the client's Shift-JIS), so the site decodes them like a Logger file. 0x07 (segment separator) is kept.
local M = {}
M.DEFAULT = false          -- the chat_log setting: nothing is written until //ci log on

function M.strip_colors(s) return (s:gsub('[' .. string.char(0x1E, 0x1F, 0x7F) .. '].', '')) end
function M.strip_auto_translate(s) return (s:gsub(string.char(0xEF) .. '[' .. string.char(0x27, 0x28) .. ']', '')) end
function M.strip_format(s) return M.strip_auto_translate(M.strip_colors(s)) end

-- text from the game -> list of lines to write: format codes stripped, CR / LF / CRLF inside the text split into separate lines,
-- lines that are empty or only whitespace dropped
function M.lines(text)
  if type(text) ~= 'string' then return {} end
  local s = M.strip_format(text):gsub('\r\n', '\n'):gsub('\r', '\n')
  local out = {}
  for line in (s .. '\n'):gmatch('([^\n]*)\n') do
    if line:find('%S') then out[#out + 1] = line end
  end
  return out
end

function M.file_name(name, t) return name .. '_' .. os.date('%Y.%m.%d', t) .. '.log' end
function M.stamp(t) return os.date('[%H:%M:%S] ', t) end
function M.date_iso(t) return os.date('%Y-%m-%d', t) end
function M.zone_marker(name, id) return '[CharacterInfo] zone: ' .. tostring(name) .. (id and (' (' .. tostring(id) .. ')') or '') end

-- env: enabled() -> bool | character() -> {name, dir} or nil (not logged in, or the login window is still open) | now() -> seconds
--      mkdirs(path) -> bool | append(path, data) -> ok, err | warn(msg)
function M.new(env)
  local L = {written = 0, files = {}}
  local made, warned = {}, {}
  local function warn_once(key, msg) if not warned[key] then warned[key] = true; if env.warn then env.warn(msg) end end end
  -- the Windower event arguments: (original, modified, original_mode, modified_mode, blocked)
  function L.handle(original, modified, _, _, blocked)
    local ok, err = pcall(function()
      if not env.enabled() or blocked then return end
      local ch = env.character()
      if not ch or type(ch.name) ~= 'string' or ch.name == '' or type(ch.dir) ~= 'string' then return end
      local text = modified
      if type(text) ~= 'string' then text = original end
      local lines = M.lines(text)
      if #lines == 0 then return end
      local t = env.now()
      local dir = ch.dir .. '/logs'
      if not made[dir] then
        if not env.mkdirs(dir) then warn_once('mkdir ' .. dir, 'chat log: cannot create ' .. dir:gsub('/', '\\') .. ' (logging skipped)'); return end
        made[dir] = true
      end
      local stamp, buf, stamped = M.stamp(t), {}, {}
      for i, line in ipairs(lines) do
        local sline = stamp .. line
        stamped[i] = sline
        buf[i] = sline .. '\n'
      end
      local fname = M.file_name(ch.name, t)
      local path = dir .. '/' .. fname
      local w, werr = env.append(path, table.concat(buf))
      if not w then warn_once('append ' .. path, 'chat log: cannot write ' .. path:gsub('/', '\\') .. ' (' .. tostring(werr) .. ')'); return end
      L.written = L.written + #lines
      L.last = path
      if env.on_lines then env.on_lines(ch, fname, M.date_iso(t), stamped) end
    end)
    if not ok then warn_once('error', 'chat log error: ' .. tostring(err)) end
  end
  function L.emit_zone(zone_name, zone_id)
    if not zone_name or zone_name == '' then return end
    L.handle(M.zone_marker(zone_name, zone_id), nil, 0, 0, false)
  end
  return L
end

-- //ci log on | off | status  -> list of chat lines. settings.chat_log is the persisted flag; save(settings) persists it.
function M.command(settings, arg, save, info)
  local a = arg and tostring(arg):lower() or 'status'
  if a == 'on' or a == 'off' then
    settings.chat_log = (a == 'on')
    save(settings)
    local msg = 'chat log ' .. a
    if a == 'on' then
      msg = msg .. ': every chat and battle line is now saved to ' .. ((info and info.folder) or '<Name>-data\\logs') .. ' (one file per day, with [HH:MM:SS] stamps). //ci log off stops it.'
    end
    return {msg}
  elseif a == 'status' or a == 's' then
    local out = {'chat log is ' .. (settings.chat_log and 'on' or 'off') .. (settings.chat_log and '' or ' (turn on with //ci log on)')}
    if info and info.folder then out[#out + 1] = 'folder: ' .. info.folder end
    if info and info.file and settings.chat_log then out[#out + 1] = 'today: ' .. info.file .. '  lines written this session: ' .. tostring(info.written or 0) end
    return out
  end
  return {'usage: //ci log on | off | status'}
end
return M
