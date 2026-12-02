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
--     "cancel", "timed", "replaced" or "event_end".
--   branch mod-audio-handles: audio.play(path, volume) -> handle; audio.stop(handle); audio.playing(handle);
--     audio.volume(handle, level); Ogg Opus files; several handles at once; event "sound_end" (handle, how):
--     how is "finished", "stopped", "taken" or "failed".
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
local test_serial = 0    -- `spoken test` lines count down from here, clear of the client's serials
local last               -- the last line heard: { speaker, text, path or miss }
local helper = { current = nil, waiting = false, advanced = nil }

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
  index = packs.load(AUDIO_DIR, { list = fs.list, read = fs.read, decode = json.decode })
  return index
end

local function report_packs()
  for _, line in ipairs(packs.describe(index)) do say(line) end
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
  note(("missed (%s) %s: %s"):format(reason, line.speaker, line.text))
  if not (settings.get("log") or debug_on) then return end
  local ok, err = pcall(function()
    fs.append(MISS_FILE, json.encode(misses.row(index, reason, detail, line, whereabouts(), os.time())) .. "\n")
  end)
  if not ok then note("cannot write " .. MISS_FILE .. ": " .. tostring(err)) end
end

-------------------------------------------------------------------------------
-- helper mode: the queue file (docs/Protocol.md)

local function queue(entry)
  seq = seq + 1
  entry.seq = seq
  local ok, err = pcall(fs.append, QUEUE_FILE, json.encode(entry) .. "\n")
  if not ok then note("cannot write " .. QUEUE_FILE .. ": " .. tostring(err)) end
  return seq
end

local function helper_status()
  local ok, content = pcall(fs.read, STATUS_FILE)
  if not ok or type(content) ~= "string" or content == "" then return nil end
  local decoded, status = pcall(json.decode, content)
  return decoded and type(status) == "table" and status or nil
end

-------------------------------------------------------------------------------
-- the lines

-- The line as a pack keys it: the player's name is the token, the text is one line.
local function keyed(info)
  local me = game.player()
  local speaker, line = text.player_token(info.speaker or "", text.squeeze(info.text or ""), me and me.name)
  return {
    speaker = speaker, text = line, id = info.id, zone = info.zone or game.zone(), event = info.event,
    kind = info.kind, waiting = info.waiting and true or false,
  }
end

-- Speaks one message; true, or false with the reason.
local function speak(info)
  local line = keyed(info)
  if line.text == "" then return false, "empty" end
  last = { speaker = line.speaker, text = line.text }
  if settings.get("mode") == "helper" then
    helper.current = queue({ speaker = line.speaker, text = line.text, prompted = line.waiting, id = line.id,
      zone = line.zone, t = os.time() })
    helper.waiting = line.waiting
    return true
  end
  local entry = packs.lookup(index, line.speaker, line.text)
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
  note("playing " .. entry.path)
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
  if settings.get("mode") == "helper" and helper.current then
    queue({ stop = true, reason = reason })
    helper.current, helper.waiting = nil, false
  end
end

events.on("message", function(info)
  if wanted(info) then speak(info) end
end)

events.on("message_end", function(info, how)
  voice:close(info.serial, how)
  if settings.get("mode") == "helper" and helper.current and how ~= "timed" and how ~= "replaced" then
    queue({ stop = true, reason = how == "confirm" and "advance" or "release" })
    helper.current, helper.waiting = nil, false
  end
end)

-- A zone change ends the event first, so this covers zoning too.
events.on("event_end", function()
  stop_all("release")
end)

events.on("unload", function()
  voice:stop_all()
end)

events.on("settings_changed", function(key)
  if key == "volume" then
    voice:set_volume(level())
  elseif key == "enabled" and not settings.get("enabled") then
    stop_all("command")
  elseif key == "mode" then
    stop_all("mode")
  end
end)

-- Auto-advance: once per waiting message, when everything sounding has finished. Never over a menu, where an
-- advance would pick the option under the cursor.
local function advance_due()
  if settings.get("mode") == "helper" then
    if not (helper.current and helper.waiting) or helper.advanced == helper.current then return false end
    local status = helper_status()
    if not (status and status.seq == helper.current and status.state == "done") then return false end
    helper.advanced = helper.current
    return true
  end
  return voice:due() ~= nil
end

-- A sound is over: a line of ours that ran out (or that the game took the voice of) makes way for its speaker's
-- next line. Every mod's sounds come here; Voice knows its own.
events.on("sound_end", function(handle, how)
  local ours = voice:ended(handle, how)
  if ours and how == "taken" then note("the game took a line's voice for another sound") end
end)

-- Only auto-advance looks every frame, and it asks the client nothing: a menu may be up when the last line ends,
-- and helper mode waits on the helper's status file.
events.on("frame", function()
  if not settings.get("auto_advance") then return end
  local e = game.event()
  if e and e.menu then return end
  if advance_due() then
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
        say("no status from the helper yet (is it running?)")
      else
        say(("helper: seq %s %s%s"):format(tostring(status.seq), tostring(status.state),
          status.message and (" (" .. tostring(status.message) .. ")") or ""))
      end
    else
      say(("%d line(s) sounding, %d waiting their turn"):format(voice:count(), voice:queued()))
    end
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
      say(("queued seq %d"):format(seq))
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

-------------------------------------------------------------------------------
-- start

load_packs()
if #index.warnings > 0 then
  log.warn(("%d pack warning(s); //spoken packs"):format(#index.warnings))
end
