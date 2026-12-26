-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- Offline Lua 5.1 tests for CharacterInfo 0.6.0 Porter Moogle Storage Slip decoding (ci_build.storage_slips).
package.path = 'characterinfo/?.lua;' .. package.path
local J = require('ci_json')
local B = require('ci_build')

local pass, fail = 0, 0
local function check(name, cond, detail)
  if cond then pass = pass + 1
  else fail = fail + 1; print('FAIL: ' .. name .. (detail and (' (' .. tostring(detail) .. ')') or '')) end
end

local res = {
  bags = {
    [0] = {id = 0, api = 'inventory', en = 'Inventory'},
    [1] = {id = 1, api = 'safe', en = 'Mog Safe'},
    [5] = {id = 5, api = 'satchel', en = 'Mog Satchel'},
  },
  items = {
    [29315] = {id = 29315, en = 'Storage Slip 04'},
    [29322] = {id = 29322, en = 'Storage Slip 11'},
    [29330] = {id = 29330, en = 'Storage Slip 19'},
    [27667] = {id = 27667, en = 'Atrophy Chapeau +1'},
    [27811] = {id = 27811, en = 'Atrophy Tabard +1'},
    [10412] = {id = 10412, en = 'Malignance Pole'},
  },
}

local function base_ctx(slips_lib, bags_tbl)
  return {
    res = res, J = J, iso = function() return '2026-12-26T14:00:00+01:00' end,
    version = '0.6.0', trigger = 'manual', now = 1798290000,
    char = {name = 'Scratcht', key = 'scratcht'},
    items = function() return bags_tbl end,
    slips = slips_lib,
    state = {}, live_seen = {}, settings = {},
  }
end

-- 1. Missing slips lib returns nil safely
local d_nil = B.storage_slips(base_ctx(nil, {}))
check('missing slips lib returns nil', d_nil == nil)

-- 2. Populated + owned-empty slips sorted by slip_number, items sorted alphabetically
local mock_slips = {
  default_storages = {'inventory', 'safe', 'satchel'},
  get_slip_number_by_id = function(id)
    local m = {[29315] = 4, [29322] = 11, [29330] = 19}
    return m[id]
  end,
  get_player_items = function()
    return {
      [29315] = {},
      [29322] = {27811, 27667},
      [29330] = {10412},
    }
  end,
}
local mock_bags = {
  inventory = {max = 80, [40] = {id = 29315, count = 1}},
  safe = {max = 80, [5] = {id = 29322, count = 1}},
  satchel = {max = 80, [12] = {id = 29330, count = 1}},
}
local doc, st = B.storage_slips(base_ctx(mock_slips, mock_bags))
check('returns ok status', st == 'ok', st)
check('source is windower-slips', doc and doc.source == 'windower-slips')
check('total_slips == 3', doc and doc.total_slips == 3, doc and doc.total_slips)
check('total_items == 3', doc and doc.total_items == 3, doc and doc.total_items)
check('slips sorted by slip_number (4, 11, 19)',
  doc and #doc.slips == 3 and doc.slips[1].slip_number == 4 and doc.slips[2].slip_number == 11 and doc.slips[3].slip_number == 19)
check('owned empty slip 04 has count 0 and bag inventory slot 40',
  doc.slips[1].count == 0 and #doc.slips[1].items == 0 and doc.slips[1].bag == 'inventory' and doc.slips[1].slot == 40)
check('slip 11 items sorted alphabetically (Chapeau before Tabard)',
  doc.slips[2].count == 2 and doc.slips[2].items[1].name == 'Atrophy Chapeau +1' and doc.slips[2].items[2].name == 'Atrophy Tabard +1')
check('slip 19 bag_name is Mog Satchel', doc.slips[3].bag_name == 'Mog Satchel' and doc.slips[3].items[1].name == 'Malignance Pole')

-- 3. JSON roundtrip clean
local enc = J.encode(doc)
check('encodes to JSON containing Storage Slip 04 and Atrophy Chapeau +1',
  enc:find('Storage Slip 04', 1, true) ~= nil and enc:find('Atrophy Chapeau +1', 1, true) ~= nil)

-- 4. characterinfo.lua version & SECTION_ORDER check
local f = assert(io.open('characterinfo/characterinfo.lua', 'rb'))
local src = f:read('*a'); f:close()
check('characterinfo.lua version is 0.6.0', src:find("_addon.version = '0.6.0'", 1, true) ~= nil)
check('characterinfo.lua includes storage_slips in SECTION_ORDER', src:find("'storage_slips'", 1, true) ~= nil)

print(string.format('%d passed, %d failed', pass, fail))
if fail > 0 then os.exit(1) end
