-- Spoken: reads NPC dialogue aloud. Each message the client shows is looked up, by speaker and text, in the audio
-- packs installed under audio/, and its file is played; a line no pack has is silent. In helper mode the line is
-- written to a queue file for the developer's live speech helper instead (docs/Protocol.md).
--
-- This is the glue to the client's API; what can be tested without it is in lib/.
--
-- NEEDS TWO ADDITIONS TO vana-client'S MOD API that are on branches of our fork, not in a release (the plan:
-- vana-client-workspace handoffs/2026-12-01-spoken-port.md). On a client without them this mod loads and its
-- commands work, but it hears no line and plays nothing:
--   branch mod-message-event: events "message" (info) and "message_end" (info, how): info = { serial, id, zone,
--     event, speaker, speaker_id, text, waiting, kind }; kind is "event", "npc" or "system"; how is "confirm",
--     "cancel", "timed", "replaced" or "event_end". info.template is the text with what the game filled in
--     replaced by <player>, <number>, <item> and <key item> (nil when nothing was); a line no pack has by its
--     text is looked for by its template.
--   branch mod-audio-handles: audio.play(path, volume) -> handle; audio.stop(handle); audio.playing(handle);
--     audio.volume(handle, level); Ogg Opus files; several handles at once; event "sound_end" (handle, how):
--     how is "finished", "stopped", "taken" or "failed".
--   branch mod-music-duck: audio.duck_music(level?) caps the music at a share of full volume, or lifts the cap.
--     Without it the mod speaks as before and leaves the music alone.
local text = require("lib.text")
local packs = require("lib.packs")
local Voice = require("lib.voice")
local misses = require("lib.misses")

local PREFIX = "Spoken: "
local AUDIO_DIR = "audio"
local QUEUE_FILE, STATUS_FILE, MISS_FILE = "queue.jsonl", "status.json", "misses.jsonl"

local voice = Voice.new(audio)
local index = packs.new(AUDIO_DIR)
local debug_on = false
local seq = 0            -- helper mode: the queue's entry number
local session = os.time()   -- and what tells this load's entries from an earlier load's in the helper's answers
local test_serial = 0    -- `spoken test` lines count down from here, clear of the client's serials
local last               -- the last line heard: { speaker, text, path or miss }
-- helper mode: the lines whose audio the helper is making (queue id -> { serial, line }), how many, and when the
-- seconds since the status file was last read
local helper = { pending = {}, count = 0, looked = 0 }

local function say(line)
  chat.add(PREFIX .. line)
end

local function note(line)
  if debug_on then say(line) end
end

local function level()
  return math.max(0, math.min(100, settings.get("volume") or 100)) / 100
end

local function load_packs()
  index = packs.load(AUDIO_DIR, { list = fs.list, read = fs.read, decode = json.decode }, settings.get("generator"))
  return index
end

local function report_packs()
  for _, line in ipairs(packs.describe(index)) do say(line) end
  local order = packs.describe_order(index)
  if order then say("  voices: " .. order) end
  for _, warning in ipairs(index.warnings) do say("  " .. warning) end
  if index.conflicts > 0 then
    say(("  %d lines are in more than one pack; the first pack by name wins"):format(index.conflicts))
  end
end

-- Where we are, for the miss log; nil for anything the game does not answer.
local function whereabouts()
  local me = game.player()
  local target = game.target()
  return {
    player = me and me.name,
    pos = me and me.pos and { x = me.pos.x, y = me.pos.y, z = me.pos.z },
    target = target and { name = target.name, id = target.id, index = target.index },
  }
end

local function log_miss(reason, detail, line)
  note(("missed (%s%s) %s: %s"):format(reason, detail and (": " .. tostring(detail)) or "", line.speaker, line.text))
  if not (settings.get("log") or debug_on) then return end
  local ok, err = pcall(function()
    fs.append(MISS_FILE, json.encode(misses.row(index, reason, detail, line, whereabouts(), os.time())) .. "\n")
  end)
  if not ok then note("cannot write " .. MISS_FILE .. ": " .. tostring(err)) end
end

-------------------------------------------------------------------------------
-- helper mode: the queue and status files (docs/Protocol.md). The helper only makes the audio; a line it has made
-- is played here like a pack's line, so the same rules hold.

-- Appends an entry; a line (one with text) gets an id, which is returned.
local function queue(entry)
  if entry.text then
    seq = seq + 1
    entry.id = ("%d-%d"):format(session, seq)
  end
  local ok, err = pcall(fs.append, QUEUE_FILE, json.encode(entry) .. "\n")
  if not ok then note("cannot write " .. QUEUE_FILE .. ": " .. tostring(err)) end
  return entry.id
end

local function helper_status()
  local ok, content = pcall(fs.read, STATUS_FILE)
  if not ok or type(content) ~= "string" or content == "" then return nil end
  local decoded, status = pcall(json.decode, content)
  return decoded and type(status) == "table" and status or nil
end

local function helper_forget(id)
  if helper.pending[id] then
    helper.pending[id] = nil
    helper.count = helper.count - 1
  end
end

-- The helper is not to make what nobody waits for any more.
local function helper_clear(reason)
  if helper.count > 0 then queue({ stop = true, reason = reason }) end
  helper.pending, helper.count = {}, 0
end

-- Looks at the helper's answers for the lines we wait on: a ready one is given to the voice, a failed one is a miss.
local function helper_poll()
  local status = helper_status()
  if not status then return end
  local ready, failed = status.ready or {}, status.failed or {}
  for id, want in pairs(helper.pending) do
    if ready[id] then
      helper_forget(id)
      if voice:ready(want.serial, ready[id]) then note("playing " .. tostring(ready[id])) end
    elseif failed[id] then
      helper_forget(id)
      voice:failed(want.serial)
      log_miss("helper", tostring(failed[id]), want.line)
    end
  end
end

-------------------------------------------------------------------------------
-- the lines

-- The line as a pack keys it: the player's name is the token, the text is one line.
local function keyed(info)
  local me = game.player()
  local speaker, line = text.player_token(info.speaker or "", text.squeeze(info.text or ""), me and me.name)
  -- The client's template of the line (branch mod-message-event): the text with <item> and the like where the
  -- game filled something in, which is how a pack keys a line whose item only the server knows.
  local template = info.template and text.squeeze(info.template) or nil
  return {
    speaker = speaker, text = line, template = template ~= line and template or nil, id = info.id,
    zone = info.zone or game.zone(), event = info.event,
    kind = info.kind, waiting = info.waiting and true or false,
  }
end

-- The music under an event's voices (the "duck" setting): capped from the first line of an event that is spoken
-- until the event ends, with audio.duck_music (branch mod-music-duck; without it the music is left alone). The
-- client lowers only music that is louder than the cap, and puts it back when the cap is lifted.
local ducked = false

local function duck()
  local cap = math.max(0, math.min(100, settings.get("duck") or 50))
  if not audio.duck_music or cap >= 100 then return end
  audio.duck_music(cap / 100)
  ducked = true
end

local function lift()
  if ducked and audio.duck_music then audio.duck_music() end
  ducked = false
end

-- Speaks one message; true, or false with the reason.
local function speak(info)
  local line = keyed(info)
  if line.text == "" then return false, "empty" end
  last = { speaker = line.speaker, text = line.text }
  if settings.get("mode") == "helper" then
    local me = game.player()
    local id = queue({ speaker = line.speaker, text = line.text, prompted = line.waiting, message = line.id,
      zone = line.zone, player = me and me.name, t = os.time() })
    helper.pending[id] = { serial = info.serial, line = line }
    helper.count = helper.count + 1
    voice:expect(info.serial, level(), line.waiting, line.speaker)
    if info.event and not ducked then duck() end
    return true
  end
  local entry = packs.lookup(index, line.speaker, line.text)
  if not entry and line.template then entry = packs.lookup(index, line.speaker, line.template) end
  local ok, err = voice:open(info.serial, entry and entry.path, level(), line.waiting, line.speaker)
  if not entry then
    last.miss = "unknown"
    log_miss("unknown", nil, line)
    return false, "unknown"
  elseif not ok then
    last.miss = "play_failed"
    log_miss("play_failed", err, line)
    return false, "play_failed", err
  end
  last.path = entry.path
  note("playing " .. entry.path)   -- the path names the pack and the generator
  if info.event and not ducked then duck() end   -- a line outside an event has no end to lift it at
  return true
end

-- A line that waited for its speaker's turn and then could not start.
voice.on_error = function(path, why)
  note(("could not play %s: %s"):format(path, why))
end

local function wanted(info)
  if not settings.get("enabled") then return false end
  if (info.kind == "system" or not info.speaker or info.speaker == "") and not settings.get("narration") then
    return false
  end
  return true
end

local function stop_all(reason)
  voice:stop_all()
  helper_clear(reason)
end

events.on("message", function(info)
  if wanted(info) then speak(info) end
end)

events.on("message_end", function(info, how)
  voice:close(info.serial, how)
  if how == "timed" or how == "replaced" then return end
  -- The player moved past a line the helper has not made yet: it need not make it.
  for id, want in pairs(helper.pending) do
    if want.serial == info.serial then
      helper_forget(id)
      queue({ cancel = id })
    end
  end
end)

-- A zone change ends the event first, so this covers zoning too.
events.on("event_end", function()
  stop_all("release")
  lift()
end)

events.on("unload", function()
  voice:stop_all()
  lift()
end)

events.on("settings_changed", function(key)
  if key == "volume" then
    voice:set_volume(level())
  elseif key == "duck" then
    if ducked then lift(); duck() end   -- the new level now, for the event under way
  elseif key == "enabled" and not settings.get("enabled") then
    stop_all("command")
    lift()
  elseif key == "mode" then
    stop_all("mode")
  elseif key == "generator" then
    packs.prefer(index, settings.get("generator"))   -- the next line is looked for in the new order; no reload
  end
end)

-- A sound is over: a line of ours that ran out (or that the game took the voice of) makes way for its speaker's
-- next line. Every mod's sounds come here; Voice knows its own.
events.on("sound_end", function(handle, how)
  local ours = voice:ended(handle, how)
  if ours and how == "taken" then note("the game took a line's voice for another sound") end
end)

-- Two things look every frame, and neither asks the client anything. While the helper is making lines, its
-- status file is read ten times a second. Auto-advance: once per waiting message, when everything sounding has
-- finished; never over a menu, where an advance would pick the option under the cursor (and the menu may be up
-- when the last line ends, which is why this is not done from sound_end).
events.on("frame", function(dt)
  if helper.count > 0 then
    helper.looked = helper.looked + (tonumber(dt) or 0)
    if helper.looked >= 0.1 then
      helper.looked = 0
      helper_poll()
    end
  end
  if not settings.get("auto_advance") then return end
  local e = game.event()
  if e and e.menu then return end
  if voice:due() then
    note("auto-advancing")
    actions.advance()
  end
end)

-------------------------------------------------------------------------------
-- commands

-- A mod cannot change its own settings (the client has no call for it, and `/lua set` is the player's alone), so
-- there are no commands for them: the switches are on the mod's settings page.

local function usage()
  say("Spoken (work in progress)")
  for _, line in ipairs(commands.usage("spoken")) do say("  " .. line) end
end

local function command(sub, ...)
  local args = { ... }
  sub = sub and sub:lower() or "help"

  if sub == "help" then
    usage()

  elseif sub == "stop" then
    stop_all("command")
    say("stopped")

  elseif sub == "packs" then
    report_packs()

  elseif sub == "reload" then
    load_packs()
    report_packs()

  elseif sub == "status" then
    say("mode " .. tostring(settings.get("mode")) .. (settings.get("enabled") and "" or ", speaking off"))
    report_packs()
    if settings.get("mode") == "helper" then
      local status = helper_status()
      if not status then
        say("no status from the helper (is it running? make helper)")
      else
        local age = os.time() - (tonumber(status.t) or 0)
        say(("helper: %s, %s, last heard from %d s ago; %d line(s) being made"):format(tostring(status.backend),
          tostring(status.state), age, helper.count))
        if status.lexicon_error then say("  lexicon: " .. tostring(status.lexicon_error)) end
      end
    end
    say(("%d line(s) sounding, %d waiting their turn"):format(voice:count(), voice:queued()))
    if last then
      say(("last: %s: %s"):format(last.speaker, last.text))
      if last.path then say("  " .. last.path) end
      if last.miss then say("  missed: " .. last.miss) end
    end

  elseif sub == "test" then
    local speaker, line = text.split(table.concat(args, " "))
    test_serial = test_serial - 1
    local ok, reason, detail = speak({ serial = test_serial, speaker = speaker, text = line, waiting = false,
      kind = speaker == "" and "system" or "npc" })
    if settings.get("mode") == "helper" then
      say(("asked the helper for it (%d-%d)"):format(session, seq))
    elseif ok then
      say("playing " .. last.path)
    else
      say(("missed (%s%s) %s: %s"):format(tostring(reason), detail and (": " .. tostring(detail)) or "", speaker, line))
    end

  elseif sub == "debug" then
    debug_on = not debug_on
    say("debug " .. (debug_on and "on" or "off"))

  else
    say("unknown command; //spoken help")
  end
end

commands.register("spoken", command)

-- An earlier load's queue is of no use to anyone: the helper starts over when the file shrinks.
pcall(fs.write, QUEUE_FILE, "")

-------------------------------------------------------------------------------
-- start

load_packs()
if #index.warnings > 0 then
  log.warn(("%d pack warning(s); //spoken packs"):format(#index.warnings))
end
