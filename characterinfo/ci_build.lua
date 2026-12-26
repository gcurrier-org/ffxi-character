-- SPDX-License-Identifier: GPL-3.0-only
-- SPDX-FileCopyrightText: 2026 FFXI Character Info contributors
-- ci_build.lua  Section document builders (spec v0.2). Pure functions of a context table:
--   ctx = {res, J, iso, version, trigger, now, char = {name, key}, player, info, items = function(bag[,slot]),
--          spells, key_items, abilities, extdata, state, settings}
-- Nothing here calls windower.* directly, so the offline harness can feed recorded/synthetic data.
local D = require('ci_decode')
local CF = require('ci_currency_fields')
local M = {}
local floor = math.floor
M.VERSION_SCHEMA = '0.2'

local function slug(s) return (s:lower():gsub('[^a-z0-9]+', '_'):gsub('^_+', ''):gsub('_+$', '')) end
M.slug = slug
local function norm_skill(s) return (s:lower():gsub('[^a-z]+', '_'):gsub('^_+', ''):gsub('_+$', '')) end

local function header(ctx, section, updated)
  return {schemaVersion = M.VERSION_SCHEMA, section = section, updatedAt = updated or ctx.iso(ctx.now),
    character = {name = ctx.char.name, key = ctx.char.key}, generator = {addon = 'CharacterInfo', version = ctx.version},
    trigger = ctx.trigger}
end
M.header = header

-- accepts an array of ids ({12, 40}) or a set / get_spells()-style map ({[12] = true, [13] = false}).
-- The shape is decided from ALL entries: any boolean value => set (a false entry is simply "not learned").
-- (It used to look at the first pairs() entry only, which read a map as an array - and came out empty - whenever
-- that entry was false, e.g. a character who does not know spell id 1.)
local function idlist(J, src, filter)
  local seen, out = {}, J.array({})
  if type(src) == 'table' then
    local is_set = false
    for _, v in pairs(src) do if type(v) == 'boolean' then is_set = true; break end end
    for k, v in pairs(src) do
      local id
      if is_set then if v == true then id = k end else id = v end
      if type(id) == 'number' and id >= 0 and not seen[id] and (not filter or filter(id)) then seen[id] = true; out[#out + 1] = id end
    end
  end
  table.sort(out)
  return out
end
M.idlist = idlist
local function nul(J, v) if v == nil then return J.null end return v end

local function jobref(ctx, id, level)
  if type(id) ~= 'number' or id <= 0 then return nil end
  local j = ctx.res.jobs[id]; if not j then return nil end
  return {id = id, abbr = j.ens, name = j.en, level = level or 0}
end
M.jobref = jobref
local NATIONS = {[0] = "San d'Oria", [1] = 'Bastok', [2] = 'Windurst'}

local SLOT_KEYS = {[0] = 'main', 'sub', 'range', 'ammo', 'head', 'body', 'hands', 'legs', 'feet', 'neck', 'waist',
  'left_ear', 'right_ear', 'left_ring', 'right_ring', 'back'}
M.SLOT_KEYS = SLOT_KEYS

local function p061(ctx) local c = ctx.state.p061; if c then return D.p061(D.unhex(c.hex)), c.t end end

---------------------------------------------------------------- status
function M.status(ctx)
  local J, p = ctx.J, ctx.player
  local main = p and jobref(ctx, p.main_job_id, p.main_job_level)
  if not main then return nil end
  local sub = jobref(ctx, p.sub_job_id, p.sub_job_level)
  local s061 = p061(ctx)
  local levels = J.null
  if type(p.jobs) == 'table' then
    levels = J.array({})
    for id = 1, 22 do
      local j = ctx.res.jobs[id]
      if j then levels[#levels + 1] = {id = id, abbr = j.ens, level = tonumber(p.jobs[j.ens]) or 0} end
    end
  end
  local v = p.vitals or {}
  local zone = J.null
  local zid = ctx.info and ctx.info.zone
  if type(zid) == 'number' and ctx.res.zones[zid] then zone = {id = zid, name = ctx.res.zones[zid].en} end
  local nation = J.null
  if type(p.nation) == 'number' and NATIONS[p.nation] then nation = {id = p.nation, name = NATIONS[p.nation]} end
  local d = header(ctx, 'status')
  d.mainJob, d.subJob = main, sub or J.null
  d.itemLevel, d.superiorLevel = nul(J, p.item_level), nul(J, p.superior_level)
  d.masterLevel = s061 and s061.masterLevel or J.null
  d.jobLevels = levels
  d.vitals = {hp = v.hp or 0, maxHp = v.max_hp or 0, mp = v.mp or 0, maxMp = v.max_mp or 0, tp = v.tp or 0,
    source = 'windower-api', capturedAt = ctx.iso(ctx.now)}
  d.nation = nation
  d.nationRank = s061 and s061.nationRank or J.null
  d.zone = zone
  return d, 'ok'
end

---------------------------------------------------------------- profile_stats (0x061 + /checkparam snapshot)
-- Never sent by the game (no packet, no /checkparam line), so never written as values and never estimated.
local NOT_PROVIDED = {'magicAccuracy', 'magicEvasion', 'magicDefenseBonus', 'haste', 'storeTp'}
local CP_FIELDS = {'itemLevel', 'accuracy', 'attack', 'accuracySecondary', 'attackSecondary', 'rangedAccuracy', 'rangedAttack', 'evasion', 'defense'}
M.CP_FIELDS = CP_FIELDS
-- equipped item id per slotId 0..15 (0 = empty); stored with each /checkparam snapshot so the site can tell gear changes
function M.gear_ids(ctx)
  local eq = ctx.items('equipment')
  if type(eq) ~= 'table' then return nil end
  local ids = {}
  for sid = 0, 15 do
    local k = SLOT_KEYS[sid]
    local slot, bag, id = eq[k], eq[k .. '_bag'], 0
    if type(slot) == 'number' and slot > 0 and type(bag) == 'number' then
      local it = ctx.items(bag, slot)
      if type(it) == 'table' and type(it.id) == 'number' and it.id > 0 then id = it.id end
    end
    ids[sid + 1] = id
  end
  return ids
end
local function combat_block(ctx, cp)
  local J = ctx.J
  local c = {source = 'checkparam', packet = '0x029', capturedAt = ctx.iso(cp.t), trigger = cp.trigger or J.null}
  for _, k in ipairs(CP_FIELDS) do c[k] = nul(J, cp[k]) end
  c.mainJob = cp.main and {abbr = cp.main, level = cp.mainLv or J.null} or J.null
  c.subJob = cp.sub and {abbr = cp.sub, level = cp.subLv or J.null} or J.null
  if type(cp.gear) == 'table' and #cp.gear == 16 then c.gearItemIds = J.array({unpack(cp.gear)}) else c.gearItemIds = J.null end
  return c
end
function M.profile_stats(ctx)
  local J = ctx.J
  local s, t = p061(ctx)
  if not s then return nil end
  local cp, fail = ctx.state.checkparam, ctx.state.checkparam_fail
  local newest = t
  if type(cp) == 'table' and type(cp.t) == 'number' and cp.t > newest then newest = cp.t end
  local d = header(ctx, 'profile_stats', ctx.iso(newest))
  d.source, d.packet, d.capturedAt = 'profile-packet', '0x061', ctx.iso(t)
  d.attributes = {}
  for k, b in pairs(s.base) do d.attributes[k] = {base = b, added = s.added[k]} end
  d.attack, d.defense = s.attack, s.defense
  d.resistances = {}
  for k, r in pairs(s.resist) do d.resistances[k] = r end
  d.combat = (type(cp) == 'table' and type(cp.t) == 'number') and combat_block(ctx, cp) or J.null
  -- only a real failure: /checkparam was sent and no result line came back (newer than the last good snapshot)
  if type(fail) == 'table' and type(fail.t) == 'number' and (type(cp) ~= 'table' or (cp.t or 0) < fail.t) then
    d.combatCheck = {status = 'no_reply', at = ctx.iso(fail.t)}
  else d.combatCheck = J.null end
  d.notProvided = J.array({unpack(NOT_PROVIDED)})
  return d, 'ok'
end

---------------------------------------------------------------- skills
function M.skills(ctx)
  local J, p = ctx.J, ctx.player
  if not p or type(p.skills) ~= 'table' then return nil end
  local out, ids = J.array({}), {}
  for id in pairs(ctx.res.skills) do ids[#ids + 1] = id end
  table.sort(ids)
  for _, id in ipairs(ids) do
    local s = ctx.res.skills[id]
    local lv = p.skills[norm_skill(s.en)]
    if type(lv) == 'table' then lv = lv.level end           -- crafting entries may be tables on some builds
    if type(lv) == 'number' and id > 0 then out[#out + 1] = {id = id, name = s.en, level = lv} end
  end
  local d = header(ctx, 'skills'); d.source = 'windower-api'; d.skills = out
  -- since 0.2.4: craft rank and capped flag from the last good incoming 0x062 (kept in the state cache, so a load
  -- before the packet arrives keeps the previous values; with no 0x062 ever seen the fields are simply absent)
  local e = ctx.state and ctx.state.p062
  local p = (type(e) == 'table' and type(e.hex) == 'string') and D.p062(D.unhex(e.hex)) or nil
  if p then
    local by = {}
    for _, c in ipairs(p.crafts) do by[c.id] = c end
    for _, sk in ipairs(out) do
      local c = by[sk.id]
      if c then
        local r = ctx.res.synth_ranks and ctx.res.synth_ranks[c.rank]
        sk.rank = c.rank; sk.rankName = r and r.en or J.null; sk.capped = c.capped
      end
    end
    d.craftRanks = {source = 'packet 0x062', at = ctx.iso(tonumber(e.t) or ctx.now)}
  end
  return d, 'ok'
end

---------------------------------------------------------------- enchantment (extdata, Enchanted Equipment only)
local function enchantment(ctx, it)
  if not ctx.extdata or type(it.extdata) ~= 'string' then return nil end
  local ri = ctx.res.items[it.id]
  if not ri or (ri.category ~= 'Armor' and ri.category ~= 'Weapon') then return nil end
  local ok, e = pcall(ctx.extdata.decode, it)
  if not ok or type(e) ~= 'table' or e.type ~= 'Enchanted Equipment' or type(e.charges_remaining) ~= 'number' then return nil end
  local function ts(v) if type(v) == 'number' and v > 0 then return ctx.iso(v) end return ctx.J.null end
  return {chargesRemaining = e.charges_remaining, usable = e.usable and true or false,
    nextUseAt = ts(e.next_use_time), activationAt = ts(e.activation_time)}
end
M.enchantment = enchantment

---------------------------------------------------------------- equipment
function M.equipment(ctx)
  local J = ctx.J
  local eq = ctx.items('equipment')
  if type(eq) ~= 'table' then return nil end
  local slots = J.array({})
  for sid = 0, 15 do
    local k = SLOT_KEYS[sid]
    local slot, bag = eq[k], eq[k .. '_bag']
    local item = J.null
    if type(slot) == 'number' and slot > 0 and type(bag) == 'number' then
      local it = ctx.items(bag, slot)
      if type(it) == 'table' and type(it.id) == 'number' and it.id > 0 and ctx.res.items[it.id] then
        item = {id = it.id, name = ctx.res.items[it.id].en, bag = {id = bag, name = ctx.res.bags[bag] and ctx.res.bags[bag].en or tostring(bag)}, bagSlot = slot}
        item.enchantment = enchantment(ctx, it)
      end
    end
    slots[#slots + 1] = {slotId = sid, slot = k, item = item}
  end
  local d = header(ctx, 'equipment'); d.source = 'windower-api'; d.slots = slots
  return d, 'ok'
end

---------------------------------------------------------------- merits
function M.merits(ctx)
  local J, p = ctx.J, ctx.player
  if not p or type(p.merits) ~= 'table' then return nil end
  local inv = J.object({})
  for k, v in pairs(p.merits) do if type(k) == 'string' and type(v) == 'number' and v >= 1 then inv[k] = v end end
  local m
  if ctx.state.p063_2 then m = D.p063(D.unhex(ctx.state.p063_2.hex)) end
  local d = header(ctx, 'merits'); d.source = 'windower-api'
  d.unspent = m and m.meritPoints or J.null
  d.max = m and m.maxMerits or J.null
  d.limitPoints = m and m.limitPoints or J.null
  d.invested = inv
  return d, (m and 'ok' or 'partial')
end

---------------------------------------------------------------- job_points (API; 0x063 order 5 overrides jp/cp like fullstatdump)
-- Category ranks come from get_player().job_points, which only has them once the 0x08D Job Points packets have
-- arrived (fields.lua 0x08D: sent in reply to the client's first 0x0C0 since zoning; XiPackets world/server/0x008D).
-- Spent / unspent / CP come from 0x063 order 5, which arrives on its own. So a write can see spent > 0 while every
-- rank still reads 0 (seen 2026-12-05: a //ci update wrote RDM spent 27 with all ranks 0; the next write had them).
-- Guard: all-zero ranks for a job with spent > 0 never replace the ranks already on disk for that job
-- (categoriesStatus 'kept_previous'); with nothing on disk they are flagged 'not_received'. Spent/unspent/CP still update.
local JP_SKIP = {jp = true, cp = true, jp_spent = true, job_points = true, capacity_points = true}
local function all_zero(cats) for _, v in pairs(cats) do if type(v) == 'number' and v > 0 then return false end end return true end
function M.job_points(ctx)
  local J, p = ctx.J, ctx.player
  if not p or type(p.job_points) ~= 'table' then return nil end
  local pk5 = ctx.state.p063_5 and D.unhex(ctx.state.p063_5.hex)
  local prev = {}
  local old = ctx.prev_ids and ctx.prev_ids('job_points', 'jobs')
  if type(old) == 'table' then
    for _, o in ipairs(old) do
      if type(o) == 'table' and type(o.id) == 'number' and type(o.categories) == 'table' and not all_zero(o.categories) then prev[o.id] = o end
    end
  end
  local jobs, missing = J.array({}), 0
  for id = 1, 22 do
    local j = ctx.res.jobs[id]
    local a = p.job_points[j.ens:lower()]
    if type(a) == 'table' then
      local cats = J.object({})
      for k, v in pairs(a) do if not JP_SKIP[k] and type(v) == 'number' then cats[k] = v end end
      local spent, jp, cp = a.jp_spent or 0, a.jp or a.job_points or 0, a.cp or a.capacity_points or 0
      if pk5 and #pk5 >= 0x0C + 6 * id + 6 then
        cp, jp, spent = D.u16(pk5, 0x0C + 6 * id), D.u16(pk5, 0x0C + 6 * id + 2), D.u16(pk5, 0x0C + 6 * id + 4)
      end
      local cstat = 'ok'
      if spent > 0 and all_zero(cats) then
        local o = prev[id]
        if o then
          cats = J.object({})
          for k, v in pairs(o.categories) do if type(k) == 'string' and type(v) == 'number' then cats[k] = v end end
          cstat = 'kept_previous'
        else cstat = 'not_received'; missing = missing + 1 end
      end
      jobs[#jobs + 1] = {id = id, abbr = j.ens, spent = spent, unspent = jp, capacityPoints = cp, categories = cats, categoriesStatus = cstat}
    end
  end
  local d = header(ctx, 'job_points'); d.source = 'windower-api'; d.jobs = jobs
  return d, (missing == 0) and 'ok' or 'partial'
end

---------------------------------------------------------------- currencies
function M.currencies(ctx)
  local J = ctx.J
  local got, vals = {}, {}
  for _, id in ipairs({0x113, 0x118}) do
    local c = ctx.state[string.format('p%03x', id)]
    if c then got[id] = c.t; vals[id] = D.currencies(id, D.unhex(c.hex), CF) end
  end
  local list = J.array({})
  for _, f in ipairs(CF) do
    local v = vals[f[1]] and vals[f[1]][f[2]]
    local e = {key = slug(f[2]), label = f[2], packet = string.format('0x%03x', f[1])}
    if v ~= nil then e.value, e.status = v, 'ok' else e.value, e.status = J.null, 'not_received' end
    if e.key == 'valor_points' then e.aliases = J.array({'tabs'}) end
    list[#list + 1] = e
  end
  local inv = ctx.items()
  local gil = type(inv) == 'table' and inv.gil
  list[#list + 1] = {key = 'gil', label = 'Gil', value = type(gil) == 'number' and gil or J.null,
    status = type(gil) == 'number' and 'ok' or 'not_received', packet = J.null}
  local d = header(ctx, 'currencies')
  d.packets = {['0x113'] = got[0x113] and ctx.iso(got[0x113]) or J.null, ['0x118'] = got[0x118] and ctx.iso(got[0x118]) or J.null}
  d.currencies = list
  local st = (got[0x113] and got[0x118]) and 'ok' or ((got[0x113] or got[0x118]) and 'partial' or 'not_received')
  return d, st
end

---------------------------------------------------------------- abilities / weapon skills
local function main_weapon_skill(ctx)   -- skill id of the main-hand weapon; 1 = Hand-to-Hand when empty
  local eq = ctx.items('equipment')
  if type(eq) ~= 'table' then return nil end
  if type(eq.main) == 'number' and eq.main > 0 then
    local it = ctx.items(eq.main_bag, eq.main)
    local ri = it and ctx.res.items[it.id]
    if ri and type(ri.skill) == 'number' and ri.skill > 0 then return ri.skill end
    return nil
  end
  return 1
end
M.main_weapon_skill = main_weapon_skill
function M.sample_weaponskills(ctx)  -- updates ctx.state.ws from the current weapon (call before building)
  local a = ctx.abilities
  local sk = main_weapon_skill(ctx)
  if not sk or type(a) ~= 'table' or type(a.weapon_skills) ~= 'table' then return false end
  ctx.state.ws = ctx.state.ws or {}
  ctx.state.ws[sk] = {ids = idlist(ctx.J, a.weapon_skills), t = ctx.now}
  return true
end
function M.weaponskills(ctx)
  local J = ctx.J
  local ws = ctx.state.ws
  if type(ws) ~= 'table' or next(ws) == nil then return nil end
  local ids = {}
  for k in pairs(ws) do ids[#ids + 1] = k end
  table.sort(ids)
  local out = J.array({})
  for _, sk in ipairs(ids) do
    local e = ws[sk]
    local wl = J.array({}); for i, v in ipairs(e.ids or {}) do wl[i] = v end
    out[#out + 1] = {skillId = sk, skill = ctx.res.skills[sk] and ctx.res.skills[sk].en or tostring(sk),
      sampledAt = e.t and ctx.iso(e.t) or J.null, weaponSkillIds = wl}
  end
  local d = header(ctx, 'weaponskills'); d.source = 'windower-api'; d.weaponTypes = out
  return d, 'ok'
end
function M.abilities(ctx)
  local J, p, a = ctx.J, ctx.player, ctx.abilities
  local main = p and jobref(ctx, p.main_job_id, p.main_job_level)
  if not main or type(a) ~= 'table' then return nil end
  local d = header(ctx, 'abilities'); d.source = 'windower-api'
  d.mainJob, d.subJob = main, jobref(ctx, p.sub_job_id, p.sub_job_level) or J.null
  d.jobAbilityIds = idlist(J, a.job_abilities)
  d.jobTraitIds = idlist(J, a.job_traits)
  d.petCommandIds = idlist(J, a.pet_commands)
  d.weaponSkillIds = idlist(J, a.weapon_skills)
  local sk = main_weapon_skill(ctx)
  d.weaponType = (sk and ctx.res.skills[sk]) and {skillId = sk, name = ctx.res.skills[sk].en} or J.null
  return d, 'ok'
end

---------------------------------------------------------------- id lists
function M.key_items(ctx)
  if type(ctx.key_items) ~= 'table' then return nil end
  local d = header(ctx, 'key_items'); d.source = 'windower-api'; d.keyItemIds = idlist(ctx.J, ctx.key_items)
  return d, 'ok'
end
local function is_trust(ctx, id) local s = ctx.res.spells[id]; return s ~= nil and s.type == 'Trust' end
-- Never replace a fuller list already on disk with an empty or clearly partial one (more than 10% / 2 ids smaller).
-- get_spells() can be empty or partial at zone-in / login; a shrink that large is not a real un-learn or a res change.
local function shrunk(ctx, sec, key, n)
  if type(ctx.prev_ids) ~= 'function' then return false end
  local prev = ctx.prev_ids(sec, key)
  if type(prev) ~= 'table' or #prev == 0 then return false end
  return n == 0 or (#prev - n) > math.max(2, #prev * 0.1)
end
function M.spells(ctx)
  if type(ctx.spells) ~= 'table' then return nil end
  local d = header(ctx, 'spells'); d.source = 'windower-api'
  d.spellIds = idlist(ctx.J, ctx.spells, function(id) return ctx.res.spells[id] ~= nil and id > 0 and not is_trust(ctx, id) end)
  if shrunk(ctx, 'spells', 'spellIds', #d.spellIds) then return nil end
  return d, 'ok'
end
function M.trusts(ctx)
  if type(ctx.spells) ~= 'table' then return nil end
  local d = header(ctx, 'trusts'); d.source = 'windower-api'
  d.trustIds = idlist(ctx.J, ctx.spells, function(id) return is_trust(ctx, id) end)
  if shrunk(ctx, 'trusts', 'trustIds', #d.trustIds) then return nil end
  return d, 'ok'
end

---------------------------------------------------------------- 0x056 missions / quests
local function part(ctx, ty) local c = ctx.state.p056 and ctx.state.p056[ty]; if c then return D.unhex(c.hex), c.t end end
local function newest_part_time(ctx)
  local t
  for _, c in pairs(ctx.state.p056 or {}) do if not t or c.t > t then t = c.t end end
  return t
end
M.QUEST_LOGS = {
  {0, 'san_d_oria', "San d'Oria", 0x50, 0x90, 32}, {1, 'bastok', 'Bastok', 0x58, 0x98, 32},
  {2, 'windurst', 'Windurst', 0x60, 0xA0, 32}, {3, 'jeuno', 'Jeuno', 0x68, 0xA8, 32},
  {4, 'other_areas', 'Other Areas', 0x70, 0xB0, 32}, {5, 'outlands', 'Outlands', 0x78, 0xB8, 32},
  {6, 'aht_urhgan', 'Aht Urhgan', 0x80, 0xC0, 16}, {7, 'crystal_war', 'Crystal War', 0x88, 0xC8, 16},
  {8, 'abyssea', 'Abyssea', 0xE0, 0xE8, 32}, {9, 'adoulin', 'Adoulin', 0xF0, 0xF8, 32},
  {10, 'coalition', 'Coalition', 0x100, 0x108, 32},
}
local function hexs(s) return (s:gsub('.', function(c) return string.format('%02x', c:byte()) end)) end
-- Names (generated ci_names.lua) < bundled overrides (ci_name_overrides.lua) < user overrides (data/name_overrides.lua)
local NAMES = require('ci_names')
local OVR = require('ci_name_overrides')
local function lookup2(t, a, b) local x = type(t) == 'table' and t[a]; if type(x) == 'table' then return x[b] end end
local function quest_name(ctx, log, id)
  local u = ctx.user_names or {}
  local n = lookup2(u.names, log, id) or lookup2(OVR.names, log, id) or lookup2(NAMES.quests, log, id)
  if type(n) == 'string' and n ~= '' then return n end
end
local function mission_name(ctx, log, id)
  local u = ctx.user_names or {}
  local n = lookup2(u.missions, log, id) or lookup2(OVR.missions, log, id) or lookup2(NAMES.missions, log, id)
  if type(n) == 'string' and n ~= '' then return n end
end
M.quest_name, M.mission_name = quest_name, mission_name
local function relocation(ctx, log, id)   -- user entries first
  for _, list in ipairs({(ctx.user_names or {}).relocate or {}, OVR.relocate or {}}) do
    for _, r in ipairs(list) do if r.from_log == log and r.id == id then return r end end
  end
end
local function hidden(ctx, log, id)
  local u = ctx.user_names or {}
  return (u.hide and u.hide[log] and u.hide[log][id]) or (OVR.hide and OVR.hide[log] and OVR.hide[log][id]) or false
end
function M.quests(ctx)
  local J = ctx.J
  local logs, byid, any = J.array({}), {}, false
  for _, L in ipairs(M.QUEST_LOGS) do
    local cur, comp = part(ctx, L[4]), part(ctx, L[5])
    local entry = {logId = L[1], key = L[2], name = L[3], currentCount = 0, completedCount = 0, quests = J.array({})}
    if cur or comp then
      any = true
      cur = (cur or string.rep('\0', 32)):sub(1, L[6]); comp = (comp or string.rep('\0', 32)):sub(1, L[6])
      entry.offerHex, entry.completedHex, entry.have = hexs(cur), hexs(comp), true
      entry.cur, entry.comp, entry.nbits = cur, comp, L[6] * 8
    end
    logs[#logs + 1] = entry; byid[L[1]] = entry
  end
  if not any then return nil end
  local function add(to, q)
    to.quests[#to.quests + 1] = q
    if q.status == 'current' then to.currentCount = to.currentCount + 1 else to.completedCount = to.completedCount + 1 end
  end
  for _, e in ipairs(logs) do
    if e.have then
      for b = 0, e.nbits - 1 do
        local o, c = D.bit(e.cur, b), D.bit(e.comp, b)
        if c or o then
          local status = c and 'completed' or 'current'
          local r = relocation(ctx, e.logId, b)
          if r and byid[r.to_log] then
            add(byid[r.to_log], {id = r.to_id or b, name = r.name or quest_name(ctx, e.logId, b) or J.null, status = status,
              packetOrigin = {logId = e.logId, bit = b}})
          elseif not hidden(ctx, e.logId, b) then
            add(e, {id = b, name = quest_name(ctx, e.logId, b) or J.null, status = status})
          end
        end
      end
    end
  end
  local out = J.array({})
  for _, e in ipairs(logs) do
    if e.have then
      table.sort(e.quests, function(a, b) if a.id ~= b.id then return a.id < b.id end return (a.packetOrigin and 1 or 0) < (b.packetOrigin and 1 or 0) end)
      out[#out + 1] = {logId = e.logId, key = e.key, name = e.name, currentCount = e.currentCount, completedCount = e.completedCount,
        offerHex = e.offerHex, completedHex = e.completedHex, quests = e.quests}
    end
  end
  local d = header(ctx, 'quests', ctx.iso(newest_part_time(ctx))); d.source = 'packet-0x056'; d.logs = out
  return d, (#out == #M.QUEST_LOGS) and 'ok' or 'partial'
end

local NOTE_UNMAPPED = 'packet id; name not in table'
local NOTE_AMBIGUOUS = 'id 0 can mean first mission or not started'
local MLOG = {rise_of_the_zilart = 3, chains_of_promathia = 4, treasures_of_aht_urhgan = 5, wings_of_the_goddess = 6,
  a_crystalline_prophecy = 7, a_moogle_kupo_d_etat = 8, a_shantotto_ascension = 9, seekers_of_adoulin = 10,
  rhapsodies_of_vana_diel = 11, the_voracious_resurgence = 12, assault = 13, campaign = 14}
-- {chapterKey, chapter, part type, offset in the 32-byte part, kind}; kind: u16|u32|lo4|hi4
local CURRENT = {
  {'nation', nil, 0xFFFF, 0x04, 'u32'},
  {'rise_of_the_zilart', 'Rise of the Zilart', 0xFFFF, 0x08, 'u32'},
  {'chains_of_promathia', 'Chains of Promathia', 0xFFFF, 0x0C, 'u32'},
  {'a_crystalline_prophecy', 'A Crystalline Prophecy', 0xFFFF, 0x14, 'lo4'},
  {'a_moogle_kupo_d_etat', "A Moogle Kupo d'Etat", 0xFFFF, 0x14, 'hi4'},
  {'a_shantotto_ascension', 'A Shantotto Ascension', 0xFFFF, 0x15, 'lo4'},
  {'seekers_of_adoulin', 'Seekers of Adoulin', 0xFFFF, 0x18, 'u32'},
  {'rhapsodies_of_vana_diel', "Rhapsodies of Vana'diel", 0xFFFF, 0x1C, 'u32'},
  {'treasures_of_aht_urhgan', 'Treasures of Aht Urhgan', 0x0080, 0x14, 'u32'},
  {'wings_of_the_goddess', 'Wings of the Goddess', 0x0080, 0x18, 'u32'},
  {'assault', 'Assault', 0x0080, 0x10, 'u32'},
  {'campaign', 'Campaign', 0x0080, 0x1C, 'u32'},
  {'the_voracious_resurgence', 'The Voracious Resurgence', 0xFFFE, 0x00, 'u32'},
}
M.CURRENT_MISSIONS = CURRENT
local COMPLETED = {
  -- storylineKey, storyline, part, offset, name-log, chapterKey (matches current[].chapterKey; additive, storylineKey unchanged)
  {'san_d_oria', "San d'Oria", 0x00D0, 0x00, 0, 'san_d_oria'},
  {'bastok', 'Bastok', 0x00D0, 0x08, 1, 'bastok'},
  {'windurst', 'Windurst', 0x00D0, 0x10, 2, 'windurst'},
  {'rise_of_the_zilart_status_ids', 'Rise of the Zilart (status ids)', 0x00D0, 0x18, 3, 'rise_of_the_zilart'},
  {'treasures_of_aht_urhgan', 'Treasures of Aht Urhgan', 0x00D8, 0x00, 5, 'treasures_of_aht_urhgan'},
  {'wings_of_the_goddess', 'Wings of the Goddess', 0x00D8, 0x08, 6, 'wings_of_the_goddess'},
}
local NATION_KEYS = {[0] = 'san_d_oria', [1] = 'bastok', [2] = 'windurst'}
-- Storylines with no completed bitfield: the 0xFFFF / 0xFFFE value is the current mission and the client itself
-- shows the completed ones from it (XiPackets world/server/0x0056: Expansion_CoP, Expansion_Addons, Expansion_SoA,
-- Expansion_RoV, Expansion_TVR "show both the current mission as well as the completed missions"; fields.lua 0x056
-- comment "COP, SOA, and ROV do not have a 'completed' missions packet"). Completed = every mission row before the
-- current one in the story order (ci_mission_order.lua: DAT row order, checked by datnames to rise with the id).
-- 0 = no information (XiPackets: no active or completed missions, or Tales' Beginning); 999 = SoA / RoV / TVR
-- original line completed (XiPackets). {chapterKey, name log, storyline, options}
local ORDER = require('ci_mission_order')
local DERIVED = {
  {'chains_of_promathia', 4, 'Chains of Promathia', {branches = {{325, 350, 'The Road Forks'}, {530, 577, 'Three Paths'}}}},
  {'a_crystalline_prophecy', 7, 'A Crystalline Prophecy', {}},
  {'a_moogle_kupo_d_etat', 8, "A Moogle Kupo d'Etat", {}},
  {'a_shantotto_ascension', 9, 'A Shantotto Ascension', {}},
  {'seekers_of_adoulin', 10, 'Seekers of Adoulin', {done999 = true}},
  {'rhapsodies_of_vana_diel', 11, "Rhapsodies of Vana'diel", {done999 = true}},
  {'the_voracious_resurgence', 12, 'The Voracious Resurgence', {done999 = true, only999 = true}},
}
M.DERIVED_MISSIONS = DERIVED
local function derive_completed(ctx, dv, cur)
  local J = ctx.J
  local key, log, name, opt = dv[1], dv[2], dv[3], dv[4]
  local rows = ORDER[log]
  if type(cur) ~= 'number' or cur <= 0 or cur == 65535 or type(rows) ~= 'table' then return nil end
  local e = {storylineKey = key, chapterKey = key, storyline = name, count = 0, completed = J.array({}), bitfieldHex = J.null,
    source = 'derived-from-current', derivedFrom = {missionId = cur, name = mission_name(ctx, log, cur) or J.null}, note = ''}
  local all = opt.done999 and cur == 999
  if opt.only999 and not all then
    e.source, e.note = 'not_captured', 'current value is not a verified DAT id for this storyline; completed missions not derived'
    return e
  end
  local limit = cur
  if not all then
    local known = false
    for _, r in ipairs(rows) do if not r.h and r[1] == cur then known = true end end
    if not known then
      e.source, e.note = 'not_captured', 'current mission id ' .. cur .. ' is not in the DAT table; completed missions not derived'
      return e
    end
    for _, b in ipairs(opt.branches or {}) do
      if cur >= b[1] and cur < b[2] then
        limit = b[1]
        e.note = 'inside ' .. b[3] .. ': its parallel sub-missions are reported in a field whose layout is not verified, so only missions before ' .. b[3] .. ' are listed'
      end
    end
  end
  local chapter
  for _, r in ipairs(rows) do
    if r.h then chapter = r.chapter
    elseif all or r[1] < limit then
      local m = {id = r[1], name = mission_name(ctx, log, r[1]) or J.null}
      if chapter and chapter ~= name then m.chapter = chapter end
      e.completed[#e.completed + 1] = m
    end
  end
  e.count = #e.completed
  if all then e.note = 'value 999: storyline completed' end
  return e
end
function M.missions(ctx)
  local J = ctx.J
  local pf = part(ctx, 0xFFFF)
  local any = pf or part(ctx, 0x0080) or part(ctx, 0x00D0) or part(ctx, 0x00D8) or part(ctx, 0xFFFE)
  if not any then return nil end
  local nation_id = pf and D.s32('\0\0\0\0' .. pf, 0x04)   -- 'Nation' int at packet 0x04 (part offset 0x00)
  if nation_id and not NATIONS[nation_id] then nation_id = nil end
  if nation_id == nil and ctx.player and NATIONS[ctx.player.nation] then nation_id = ctx.player.nation end
  local s061 = p061(ctx)
  local current, cur_vals = J.array({}), {}
  for _, c in ipairs(CURRENT) do
    local data = part(ctx, c[3])
    if data then
      local key, name = c[1], c[2]
      if key == 'nation' then
        if nation_id == nil then data = nil else key, name = NATION_KEYS[nation_id], NATIONS[nation_id] end
      end
      if data then
        local d4 = '\0\0\0\0' .. data          -- so packet-relative helpers work: part offset o = packet offset o+4
        local v
        if c[5] == 'u32' then v = D.s32(d4, c[4] + 4)          -- fields.lua ctype 'int'
        elseif c[5] == 'lo4' then v = D.u8(d4, c[4] + 4) % 16
        else v = floor(D.u8(d4, c[4] + 4) / 16) end
        local log = (c[1] == 'nation') and nation_id or MLOG[key]
        local e = {chapterKey = key, chapter = name, missionId = v, name = J.null, state = 'unmapped', note = NOTE_UNMAPPED}
        if v == 65535 or v == -1 then e.state, e.note = 'none', ''
        else
          local nm = log and mission_name(ctx, log, v)
          if v == 0 then
            if nm then e.name, e.state, e.note = nm, 'active', NOTE_AMBIGUOUS else e.state, e.note = 'none', '' end
          elseif nm then
            e.name, e.state, e.note = nm, 'active', (log == 3) and ('ROZ status id ' .. v) or ''
          end
        end
        current[#current + 1] = e
        cur_vals[c[1]] = v
      end
    end
  end
  local completed = J.array({})
  for _, c in ipairs(COMPLETED) do
    local data = part(ctx, c[3])
    if data then
      local bytes = data:sub(c[4] + 1, c[4] + 8)
      local ids = J.array({})
      for _, b in ipairs(D.bits_set(bytes, 64)) do ids[#ids + 1] = {id = b, name = mission_name(ctx, c[5], b) or J.null} end
      completed[#completed + 1] = {storylineKey = c[1], chapterKey = c[6], storyline = c[2], count = #ids, completed = ids,
        bitfieldHex = hexs(bytes), source = 'packet-0x056'}
    end
  end
  for _, dv in ipairs(DERIVED) do
    local e = derive_completed(ctx, dv, cur_vals[dv[1]])
    if e then completed[#completed + 1] = e end
  end
  local pc = J.object({})
  for ty, c in pairs(ctx.state.p056 or {}) do pc[tostring(ty)] = ctx.iso(c.t) end
  local d = header(ctx, 'missions', ctx.iso(newest_part_time(ctx))); d.source = 'packet-0x056'
  d.allegiance = {nation = nation_id and {id = nation_id, name = NATIONS[nation_id]} or J.null, rank = s061 and s061.nationRank or J.null}
  d.current, d.completed, d.partsCapturedAt = current, completed, pc
  local full = pf and part(ctx, 0x0080) and part(ctx, 0x00D0) and part(ctx, 0x00D8) and part(ctx, 0xFFFE)
  return d, full and 'ok' or 'partial'
end

---------------------------------------------------------------- travel
-- Abyssea maw unlock: examining the present-day maw flags that zone's Abyssea quest
-- (BG-Wiki Dawn of Death: https://www.bg-wiki.com/ffxi/Dawn_of_Death ;
--  FFXIclopedia: after the first-examine cutscene, Horst/Vincent can teleport to that maw).
-- Offer or completed bit in the Abyssea quest log (0x056 types 0xE0 / 0xE8) means opened.
-- Empyreal Paradox (zone 255) is not in this list (different access) and stays inference/manual only.
local ABYSSEA_MAW_QUEST = {  -- [Abyssea-log quest id] = destination zone id (catalog maw:abyssea:<id>)
  [163] = 132, -- A Goldstruck Gigas      -> Abyssea - La Theine
  [164] =  15, -- To Paste a Peiste       -> Abyssea - Konschtat
  [165] =  45, -- Megadrile Menace        -> Abyssea - Tahrongi
  [172] = 217, -- The Beast of Bastore    -> Abyssea - Vunkerl
  [173] = 216, -- A Delectable Demon      -> Abyssea - Misareaux
  [174] = 215, -- A Fluttery Fiend        -> Abyssea - Attohwa
  [176] = 218, -- A Beaked Blusterer      -> Abyssea - Altepa
  [177] = 253, -- A Man-eating Mite       -> Abyssea - Uleguerand
  [178] = 254, -- An Ulcerous Uragnite    -> Abyssea - Grauberg
}
local function abyssea_from_quests(ctx)
  local offer, done = part(ctx, 0xE0), part(ctx, 0xE8)
  if not offer and not done then return nil end
  local ids, any = {}, false
  local function eat(bytes)
    if not bytes then return end
    for _, b in ipairs(D.bits_set(bytes, 256)) do
      local z = ABYSSEA_MAW_QUEST[b]
      if z then ids[z] = true; any = true end
    end
  end
  eat(offer); eat(done)
  if not any then return nil end
  return ids
end
local function words_hex(J, words)
  if type(words) ~= 'table' then return J.null end
  local out = J.array({})
  for i = 1, 8 do out[i] = string.format('0x%08x', words[i] or 0) end
  return out
end
local function arr(J, t) local a = J.array({}); for i, v in ipairs(t or {}) do a[i] = v end return a end
local function iso_or_null(ctx, t) if t then return ctx.iso(t) end return ctx.J.null end
function M.travel(ctx)
  local J, T = ctx.J, ctx.state.travel or {}
  local nr = {status = 'not_received', capturedAt = J.null}
  local function blk(extra_ok, extra_nr, t)
    local b = {}
    if extra_ok then b.status = 'ok'; b.capturedAt = iso_or_null(ctx, t); for k, v in pairs(extra_ok) do b[k] = v end
    else b.status = 'not_received'; b.capturedAt = J.null; for k, v in pairs(extra_nr) do b[k] = J.null end end
    return b
  end
  local d = header(ctx, 'travel')
  local s061, t061 = p061(ctx)
  local hpz = s061 and s061.homePointZone
  d.homePointSet = blk((hpz and hpz > 0) and {zoneId = hpz} or nil, {zoneId = 1}, t061)
  local hp = T.hp
  d.homePoints = blk(hp and {registeredIndexes = arr(J, hp.idx), raw = hp.words and words_hex(J, hp.words) or J.null,
    rhapsodyInWhite = J.null} or nil, {registeredIndexes = 1, raw = 1, rhapsodyInWhite = 1}, hp and hp.t)
  local sg = T.sg
  local riw = J.null
  if sg then if sg.riw == nil then riw = J.null else riw = sg.riw end end
  d.survivalGuides = blk(sg and {registeredOffsets = arr(J, sg.off), raw = sg.words and words_hex(J, sg.words) or J.null,
    rhapsodyInWhite = riw} or nil, {registeredOffsets = 1, raw = 1, rhapsodyInWhite = 1}, sg and sg.t)
  local wp = T.wp
  d.waypoints = blk(wp and {menuId = wp.menu, raw = words_hex(J, wp.words), registeredOffsets = wp.off and arr(J, wp.off) or J.null} or nil, {menuId = 1, raw = 1, registeredOffsets = 1}, wp and wp.t)
  local mw = T.maws
  local has_maw = (mw and (next(mw.opened or {}) or next(mw.add or {}) or next(mw.remove or {}) or type(mw.abyssea) == 'table' or next(mw.abysseaAdd or {}) or next(mw.abysseaRemove or {}))) or abyssea_from_quests(ctx)
  if has_maw then
    mw = mw or {}
    local opened = {}
    for z in pairs(mw.opened or {}) do opened[#opened + 1] = z end
    table.sort(opened)
    local function setlist(s) local l = {}; for z in pairs(s or {}) do l[#l + 1] = z end table.sort(l) return arr(J, l) end
    local abys_set = {}
    local have_abys = false
    if type(mw.abyssea) == 'table' then
      for z in pairs(mw.abyssea) do abys_set[z] = true; have_abys = true end
    end
    local from_q = abyssea_from_quests(ctx)
    if from_q then for z in pairs(from_q) do abys_set[z] = true; have_abys = true end end
    local abys
    if have_abys then
      local l = {}; for z in pairs(abys_set) do l[#l + 1] = z end; table.sort(l); abys = arr(J, l)
    else abys = J.null end
    d.maws = {status = 'ok', capturedAt = ctx.iso(mw.t or ctx.now), source = mw.source or 'manual', openedZoneIds = arr(J, opened),
      abysseaOpenedIds = abys,
      manual = {add = setlist(mw.add), remove = setlist(mw.remove), abysseaAdd = setlist(mw.abysseaAdd), abysseaRemove = setlist(mw.abysseaRemove)}}
  else
    d.maws = {status = 'not_received', capturedAt = J.null, source = J.null, openedZoneIds = J.null, abysseaOpenedIds = J.null,
      manual = {add = J.array({}), remove = J.array({}), abysseaAdd = J.array({}), abysseaRemove = J.array({})}}
  end
  local un = s061 and s061.unity
  d.unity = blk(un and {id = un.id, rank = un.rank, points = un.points} or nil, {id = 1, rank = 1, points = 1}, t061)
  -- Incoming 0x008 (fields.lua 'Visited Zones' bit[384] at 0x04). Bit n = zone id n, LSB first in each byte:
  -- the client tests EnterZoneTbl[zid >> 3] & (1 << (zid & 7)) (XiPackets world/server/0x0008), and LandSandBoat
  -- copies its per-zone-id m_ZonesVisitedList straight into the packet (src/map/packets/s2c/0x008_enterzone.cpp).
  -- An all-zero table is not a real character's history: it is reported as not received, never 'ok' with no zones.
  local vz = T.visited
  local zids = vz and D.bits_set(D.unhex(vz.hex), 384)
  if zids and #zids == 0 then vz, zids = nil, nil end
  d.visitedZones = blk(vz and {zoneIds = arr(J, zids), raw = vz.hex} or nil, {zoneIds = 1, raw = 1}, vz and vz.t)
  -- Capture-health only: travel is 'partial' when a data type was never captured
  -- (waypoints still not_received, a menu never opened, 0x061/0x008 missing).
  -- A short registeredIndexes / registeredOffsets list is normal progress and
  -- does not make a block (or the section) partial.
  local n_ok, n = 0, 0
  for _, k in ipairs({'homePointSet', 'homePoints', 'survivalGuides', 'waypoints', 'maws', 'unity', 'visitedZones'}) do
    n = n + 1; if d[k].status == 'ok' then n_ok = n_ok + 1 end
  end
  return d, (n_ok == n and 'ok') or (n_ok > 0 and 'partial') or 'not_received'
end

---------------------------------------------------------------- bags
function M.bag(ctx, bag_id)
  local J = ctx.J
  local rb = ctx.res.bags[bag_id]; if not rb then return nil end
  local b = ctx.items(bag_id)
  if type(b) ~= 'table' then return nil end
  local items, used = J.array({}), 0
  local max = tonumber(b.max) or 0
  for slot = 1, max do
    local it = b[slot]
    if type(it) == 'table' and type(it.id) == 'number' and it.id > 0 and it.id ~= 65535 then
      used = used + 1
      local ri = ctx.res.items[it.id]
      local e = {slot = slot, id = it.id, name = ri and ri.en or ('#' .. it.id), count = it.count or 1}
      e.enchantment = enchantment(ctx, it)
      items[#items + 1] = e
    end
  end
  local d = header(ctx, 'bag'); d.source = 'windower-api'
  d.bag = {id = bag_id, key = rb.api, name = rb.en, access = rb.access}
  d.mogHouse = (ctx.info and ctx.info.mog_house ~= nil) and (ctx.info.mog_house and true or false) or J.null
  if b.enabled == nil then d.enabled = J.null else d.enabled = b.enabled and true or false end
  d.used, d.max, d.items = used, max, items
  return d, 'ok'
end
---------------------------------------------------------------- alter_ego_points (0x08E, incoming only; since 0.3.0)
local KI_CIPHER_BRACELET = 3361
local KI_CELESTITE_CASE = 3375
local AEP_CAP = 1000
-- Fallback table matching Windower res/alter_ego_points.lua (commit be9975cf, verified on PC1 2026-12-18).
local AEP_META = {
  [8]  = {en = 'Max HP',        max_level = 60, gain = 5},
  [9]  = {en = 'Max MP',        max_level = 60, gain = 2},
  [10] = {en = 'STR',           max_level = 60, gain = 1},
  [11] = {en = 'DEX',           max_level = 60, gain = 1},
  [12] = {en = 'VIT',           max_level = 60, gain = 1},
  [13] = {en = 'AGI',           max_level = 60, gain = 1},
  [14] = {en = 'INT',           max_level = 60, gain = 1},
  [15] = {en = 'MND',           max_level = 60, gain = 1},
  [16] = {en = 'CHR',           max_level = 60, gain = 1},
  [17] = {en = 'Combat Skills', max_level = 60, gain = 1},
  [18] = {en = 'Magic Skills',  max_level = 60, gain = 1},
}
local function has_ki(ctx, ki_id)
  if type(ctx.key_items) ~= 'table' then return nil end
  for _, id in ipairs(ctx.key_items) do if id == ki_id then return true end end
  return false
end
local function item_name(ctx, item_id)
  local it = ctx.res and ctx.res.items and ctx.res.items[item_id]
  return it and it.en or ('Item #' .. tostring(item_id))
end

function M.alter_ego_points(ctx)
  local J = ctx.J
  local unlocked = has_ki(ctx, KI_CIPHER_BRACELET)
  local d = header(ctx, 'alter_ego_points')
  d.source = '0x08E'
  d.unlocked = (unlocked == nil) and J.null or unlocked
  d.cap = AEP_CAP
  local st = ctx.state and ctx.state.p08e
  local parsed = (type(st) == 'table' and type(st.hex) == 'string') and D.p08e(D.unhex(st.hex)) or nil
  if not parsed then
    d.unspent = J.null
    d.totalSpent = J.null
    d.upgrades = J.array({})
    d.capturedAt = J.null
    d.note = (unlocked == false)
      and 'Alter Ego Points not unlocked (requires Cipher Bracelet key item).'
      or 'Not yet captured — zone once to capture incoming 0x08E.'
    return d, (unlocked == false and 'ok' or 'not_received')
  end
  local aep_res = ctx.res and ctx.res.alter_ego_points
  local upgrades, total_spent = J.array({}), 0
  for _, id in ipairs(D.AEP_IDS) do
    local meta = AEP_META[id]
    local r = aep_res and aep_res[id]
    local name = (r and r.en) or meta.en
    local max_lv = (r and tonumber(r.max_level)) or meta.max_level
    local gain = meta.gain
    local u = parsed.upgrades[id] or {level = 0, nextCost = 0}
    local spent = D.aep_spent_for_level(u.level)
    total_spent = total_spent + spent
    upgrades[#upgrades + 1] = {
      id = id,
      name = name,
      level = u.level,
      maxLevel = max_lv,
      gainPerLevel = gain,
      totalBonus = u.level * gain,
      nextCost = u.nextCost,
      spentTotal = spent,
    }
  end
  d.unspent = parsed.unspent
  d.totalSpent = total_spent
  d.upgrades = upgrades
  d.capturedAt = tonumber(st.t) and ctx.iso(st.t) or J.null
  local live = ctx.live_seen and ctx.live_seen.p08e
  if ctx.live_seen ~= nil and not live then
    d.updatedAt = d.capturedAt ~= J.null and d.capturedAt or d.updatedAt
    return d, 'stale'
  end
  return d, 'ok'
end

---------------------------------------------------------------- celestite (0x08F, incoming only; since 0.3.0)
local CELESTITE_MIN_SLOTS = 4   -- December 2026 retail has 4 equipment slots (#1-#4); include any higher unlocked slot too
function M.celestite(ctx)
  local J = ctx.J
  local unlocked = has_ki(ctx, KI_CELESTITE_CASE)
  local d = header(ctx, 'celestite')
  d.source = '0x08F'
  d.unlocked = (unlocked == nil) and J.null or unlocked
  local st = ctx.state and ctx.state.p08f
  local parsed = (type(st) == 'table' and type(st.hex) == 'string') and D.p08f(D.unhex(st.hex)) or nil
  if not parsed then
    d.owned = J.array({})
    d.sets = J.array({})
    d.capturedAt = J.null
    d.note = (unlocked == false)
      and 'Trust Ascension / Celestite not unlocked (requires Celestite Case key item).'
      or 'Not yet captured — zone once to capture incoming 0x08F.'
    return d, (unlocked == false and 'ok' or 'not_received')
  end
  local owned = J.array({})
  for _, idx in ipairs(parsed.owned) do
    local iid = D.CELESTITE_BASE_ID + idx
    owned[#owned + 1] = {index = idx, itemId = iid, name = item_name(ctx, iid)}
  end
  local sets = J.array({})
  for _, set in ipairs(parsed.sets) do
    local slots = J.array({})
    for s = 1, 10 do
      local sl = set.slots[s]
      if s <= CELESTITE_MIN_SLOTS or sl.level > 0 or sl.celestiteIndex > 0 then
        local eq_id = sl.celestiteIndex > 0 and (D.CELESTITE_BASE_ID + sl.celestiteIndex) or nil
        slots[#slots + 1] = {
          slot = sl.slot,
          level = sl.level,
          locked = (sl.level == 0),
          celestiteIndex = sl.celestiteIndex,
          celestiteItemId = eq_id or J.null,
          celestiteName = eq_id and item_name(ctx, eq_id) or J.null,
        }
      end
    end
    sets[#sets + 1] = {id = set.id, name = set.name, slots = slots}
  end
  d.owned = owned
  d.sets = sets
  d.capturedAt = tonumber(st.t) and ctx.iso(st.t) or J.null
  local live = ctx.live_seen and ctx.live_seen.p08f
  if ctx.live_seen ~= nil and not live then
    d.updatedAt = d.capturedAt ~= J.null and d.capturedAt or d.updatedAt
    return d, 'stale'
  end
  return d, 'ok'
end

-- Bag write decision (0.3.1). 'keep' = leave the file on disk as it is, 'wait' = keep the bag dirty until the game says
-- it finished loading it (incoming 0x01D), 'write' = write the bag literally as Windower holds it now.
-- o = {access, in_mh, empty, file_exists, loaded, manual}
--  * A Mog House bag read outside the Mog House while empty keeps its file (unchanged 0.2.x rule).
--  * A bag the game has not finished sending (no 0x01D for it since login) is never written: an empty read then is
--    indistinguishable from a genuinely empty bag. A manual //ci update writes such a bag only if it holds items.
--  * Once loaded, an empty bag is written as used 0, items [] (genuinely empty).
function M.bag_decision(o)
  if o.access == 'Mog House' and not o.in_mh and o.empty and o.file_exists then return 'keep' end
  if not o.loaded and not (o.manual and not o.empty) then return 'wait' end
  return 'write'
end

---------------------------------------------------------------- storage_slips (0.6.0, Windower libs/slips.lua; zero packets)
-- Decodes Porter Moogle Storage Slips (01-33) from local bag item extdata via Windower's slips library.
-- Owned slips with 0 stored items are still listed (count = 0, items = []) so the site knows which slips you carry.
function M.storage_slips(ctx)
  local J, slips_lib = ctx.J, ctx.slips
  if type(slips_lib) ~= 'table' or type(slips_lib.get_player_items) ~= 'function' then return nil end
  local ok, raw = pcall(slips_lib.get_player_items)
  if not ok or type(raw) ~= 'table' then return nil end

  -- Map slip_id -> {bag, bag_name, slot} by scanning bags for owned slip items
  local owned = {}
  local bag_map = {}
  for bid = 0, 17 do
    local rb = ctx.res.bags and ctx.res.bags[bid]
    if rb and rb.api then bag_map[rb.api] = {id = bid, key = rb.api, name = rb.en or rb.api} end
  end
  local all_items = ctx.items()
  if type(all_items) == 'table' then
    local storages = slips_lib.default_storages or {'inventory', 'safe', 'storage', 'locker', 'satchel', 'sack', 'case', 'wardrobe', 'safe2', 'wardrobe2', 'wardrobe3', 'wardrobe4', 'wardrobe5', 'wardrobe6', 'wardrobe7', 'wardrobe8'}
    for _, bkey in ipairs(storages) do
      local bag = all_items[bkey]
      if type(bag) == 'table' then
        local bmax = tonumber(bag.max) or #bag
        for slot = 1, bmax do
          local it = bag[slot]
          if type(it) == 'table' and type(it.id) == 'number' and it.id > 0 then
            local snum = type(slips_lib.get_slip_number_by_id) == 'function' and slips_lib.get_slip_number_by_id(it.id) or nil
            if type(snum) == 'number' and not owned[it.id] then
              local bm = bag_map[bkey]
              owned[it.id] = {slip_number = snum, bag = bkey, bag_name = bm and bm.name or bkey, slot = slot}
            end
          end
        end
      end
    end
  end

  -- Collect every owned slip plus any slip that has decoded items in raw
  local seen = {}
  local slip_list = J.array({})
  local total_items = 0

  local function add_slip(slip_id, loc, item_ids)
    if seen[slip_id] then return end
    seen[slip_id] = true
    local snum = (loc and loc.slip_number)
      or (type(slips_lib.get_slip_number_by_id) == 'function' and slips_lib.get_slip_number_by_id(slip_id))
      or 0
    local sres = ctx.res.items and ctx.res.items[slip_id]
    local sname = (sres and sres.en) or string.format('Storage Slip %02d', snum)
    local items = J.array({})
    if type(item_ids) == 'table' then
      for _, iid in ipairs(item_ids) do
        if type(iid) == 'number' and iid > 0 then
          local ir = ctx.res.items and ctx.res.items[iid]
          items[#items + 1] = {id = iid, name = (ir and ir.en) or ('Item #' .. tostring(iid))}
        end
      end
    end
    table.sort(items, function(a, b)
      if a.name ~= b.name then return a.name < b.name end
      return a.id < b.id
    end)
    total_items = total_items + #items
    slip_list[#slip_list + 1] = {
      slip_number = snum,
      slip_id = slip_id,
      slip_name = sname,
      bag = loc and loc.bag or J.null,
      bag_name = loc and loc.bag_name or J.null,
      slot = loc and loc.slot or J.null,
      count = #items,
      items = items,
    }
  end

  for slip_id, loc in pairs(owned) do
    add_slip(slip_id, loc, raw[slip_id])
  end
  for slip_id, item_ids in pairs(raw) do
    if type(slip_id) == 'number' and type(item_ids) == 'table' and #item_ids > 0 and not seen[slip_id] then
      add_slip(slip_id, nil, item_ids)
    end
  end

  table.sort(slip_list, function(a, b)
    if a.slip_number ~= b.slip_number then return a.slip_number < b.slip_number end
    return a.slip_id < b.slip_id
  end)

  local d = header(ctx, 'storage_slips')
  d.source = 'windower-slips'
  d.total_slips = #slip_list
  d.total_items = total_items
  d.slips = slip_list
  return d, 'ok'
end

return M
