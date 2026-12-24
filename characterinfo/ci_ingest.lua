-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_ingest.lua (CharacterInfo 0.5.0): pushes section snapshots and batched chat/battle log lines
-- over localhost HTTP to the FFXI Character Info server (http://127.0.0.1:8765/api/ingest/...).
-- Uses Windower 4's bundled LuaSocket (socket.http + ltn12) with a short socket timeout, log batching,
-- and a circuit-breaker backoff when the server is unreachable so the game thread never stalls.
-- Disk files (atomic JSON + logs/*.log) remain the durable spool/fallback.
-- Pure Lua with injected env so it can be unit-tested offline under lua5.1.
local M = {}

M.DEFAULT_ENABLED = true
M.DEFAULT_URL = 'http://127.0.0.1:8765'
M.DEFAULT_TIMEOUT = 0.2          -- seconds: short synchronous LuaSocket timeout
M.BATCH_MAX_LINES = 50           -- flush log batch at this many lines
M.BATCH_FLUSH_SECONDS = 5        -- or after this many seconds
M.BACKOFF_SECONDS = 30           -- skip HTTP pushes for 30s after a failure

local B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'

function M.base64(data)
  if type(data) ~= 'string' or #data == 0 then return '' end
  local out = {}
  local len = #data
  local i = 1
  while i <= len do
    local b1 = data:byte(i) or 0
    local b2 = data:byte(i + 1)
    local b3 = data:byte(i + 2)
    local n = b1 * 65536 + (b2 or 0) * 256 + (b3 or 0)
    local c1 = math.floor(n / 262144) % 64 + 1
    local c2 = math.floor(n / 4096) % 64 + 1
    local c3 = math.floor(n / 64) % 64 + 1
    local c4 = n % 64 + 1
    out[#out + 1] = B64:sub(c1, c1) .. B64:sub(c2, c2) .. (b2 and B64:sub(c3, c3) or '=') .. (b3 and B64:sub(c4, c4) or '=')
    i = i + 3
  end
  return table.concat(out)
end

-- Normalize section key from write_doc (e.g. 'bags/inventory' -> 'bag:inventory')
function M.normalize_section(key)
  if type(key) ~= 'string' then return nil end
  local bag = key:match('^bags/([a-zA-Z0-9_]+)$')
  if bag then return 'bag:' .. bag:lower() end
  return key
end

-- Default Windower LuaSocket HTTP POST helper (lazy-loads socket.http + ltn12)
function M.default_post(url, body, timeout)
  local ok_h, http = pcall(require, 'socket.http')
  local ok_l, ltn12 = pcall(require, 'ltn12')
  if not ok_h or not ok_l then return false, 0, 'luasocket unavailable' end
  local prev = http.TIMEOUT
  http.TIMEOUT = timeout or M.DEFAULT_TIMEOUT
  local resp = {}
  local ok_r, res, code = pcall(http.request, {
    url = url,
    method = 'POST',
    headers = {
      ['Content-Type'] = 'application/json',
      ['Content-Length'] = tostring(#body),
    },
    source = ltn12.source.string(body),
    sink = ltn12.sink.table(resp),
  })
  http.TIMEOUT = prev
  if not ok_r then return false, 0, tostring(res) end
  local status = tonumber(code) or 0
  if not res or status < 200 or status >= 300 then
    return false, status, tostring(code)
  end
  return true, status, nil
end

-- env: enabled() -> bool | url() -> string | timeout() -> number | now() -> number
--      encode_json(tbl) -> string | post(url, body, timeout) -> ok, status, err | warn(msg)
--      batch_max_lines, batch_flush_seconds, backoff_seconds (optional overrides)
function M.new(env)
  local I = {
    sent_snapshots = 0,
    sent_batches = 0,
    sent_lines = 0,
    failures = 0,
    backoff_until = 0,
    queue = nil,
    last_flush = 0,
  }
  local max_lines = env.batch_max_lines or M.BATCH_MAX_LINES
  local flush_secs = env.batch_flush_seconds or M.BATCH_FLUSH_SECONDS
  local backoff_secs = env.backoff_seconds or M.BACKOFF_SECONDS
  local post_fn = env.post or M.default_post

  local function base_url()
    local u = env.url and env.url() or M.DEFAULT_URL
    if type(u) ~= 'string' or u == '' then u = M.DEFAULT_URL end
    return (u:gsub('/+$', ''))
  end

  local function can_send(t)
    if not (env.enabled and env.enabled()) then return false, 'disabled' end
    if t < I.backoff_until then return false, 'backoff' end
    return true, nil
  end

  local function record_result(ok, t)
    if ok then
      I.backoff_until = 0
      return true
    else
      I.failures = I.failures + 1
      I.backoff_until = t + backoff_secs
      return false
    end
  end

  function I.push_snapshot(char_key, char_name, section, payload, captured_at)
    local t = env.now()
    local ok_s, reason = can_send(t)
    if not ok_s then return false, reason end
    local sec = M.normalize_section(section)
    if not sec then return false, 'bad section' end
    local doc = {
      character = tostring(char_key):lower(),
      name = char_name,
      section = sec,
      payload = payload,
      capturedAt = captured_at,
      source = 'addon-http',
    }
    local ok_e, body = pcall(env.encode_json, doc)
    if not ok_e or type(body) ~= 'string' then return false, 'encode error' end
    local ok_p, status, err = post_fn(base_url() .. '/api/ingest/snapshot', body, env.timeout and env.timeout() or M.DEFAULT_TIMEOUT)
    if record_result(ok_p, t) then
      I.sent_snapshots = I.sent_snapshots + 1
      return true, status
    end
    return false, err or status
  end

  function I.flush_logs(force)
    local q = I.queue
    if not q or #q.lines == 0 then return true, 'empty' end
    local t = env.now()
    if not force and #q.lines < max_lines and (t - I.last_flush) < flush_secs then
      return true, 'buffered'
    end
    local ok_s, reason = can_send(t)
    if not ok_s then
      -- Disk log file already holds every line; drop queued HTTP copy when backed off or disabled so memory stays bounded
      if #q.lines > max_lines * 4 or reason == 'disabled' then I.queue = nil end
      return false, reason
    end
    local doc = {
      character = q.character,
      name = q.name,
      file = q.file,
      date = q.date,
      lines = q.lines,
    }
    local ok_e, body = pcall(env.encode_json, doc)
    if not ok_e or type(body) ~= 'string' then I.queue = nil; return false, 'encode error' end
    local count = #q.lines
    local ok_p, status, err = post_fn(base_url() .. '/api/ingest/log-batch', body, env.timeout and env.timeout() or M.DEFAULT_TIMEOUT)
    I.last_flush = t
    if record_result(ok_p, t) then
      I.sent_batches = I.sent_batches + 1
      I.sent_lines = I.sent_lines + count
      I.queue = nil
      return true, status
    end
    -- Failed HTTP push: disk file has the lines, clear queue so next retry starts fresh after backoff
    I.queue = nil
    return false, err or status
  end

  function I.queue_log_lines(char_key, char_name, file_name, date_str, stamped_lines)
    if type(stamped_lines) ~= 'table' or #stamped_lines == 0 then return true, 'empty' end
    local ckey = tostring(char_key):lower()
    if I.queue and (I.queue.character ~= ckey or I.queue.file ~= file_name) then
      I.flush_logs(true)
    end
    if not I.queue then
      I.queue = {character = ckey, name = char_name, file = file_name, date = date_str, lines = {}}
      I.last_flush = env.now()
    end
    for _, line in ipairs(stamped_lines) do
      if type(line) == 'string' and #line > 0 then
        I.queue.lines[#I.queue.lines + 1] = {text_b64 = M.base64(line)}
      end
    end
    return I.flush_logs(false)
  end

  return I
end

return M
