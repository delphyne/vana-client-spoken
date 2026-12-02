-- One row per line no pack could speak, with what it takes to tell a text mismatch from a missing line from a bad
-- speaker attribution. Pure Lua: builds the row; init.lua encodes and appends it.
local packs = require("lib.packs")

local misses = {}

-- reason: "unknown" (no pack has the line), "play_failed" (detail says why), "helper" (helper mode: the helper
-- made no audio for it; detail says why).
-- line: { speaker, text, id, zone, event, kind, waiting }; where: { player, pos, target }, any of it nil.
function misses.row(index, reason, detail, line, where, now)
  local diagnosis = packs.diagnose(index, line.speaker, line.text)
  where = where or {}
  return {
    t = now,
    reason = reason,
    detail = detail,
    speaker = line.speaker,
    text = line.text,
    id = line.id,
    zone = line.zone,
    event = line.event,
    kind = line.kind,
    waiting = line.waiting or false,
    player = where.player,
    pos = where.pos,
    target = where.target,
    speakers_with_text = diagnosis.speakers_with_text,
    near = diagnosis.near,
    packs = packs.describe(index),
  }
end

return misses
