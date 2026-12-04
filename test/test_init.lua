-- init.lua run against stand-ins for the client's API, in its own environment so nothing leaks into the other
-- tests. The "message" and "message_end" events and the audio handles are the API the mod is written for
-- (see the head of init.lua); the stand-ins are that API as planned.
local T = require("test.t")

local MANIFEST = { pack = "test", version = "0.1", lines = {
  { speaker = "Iroha", text = "Master... I met him...the ambassador.", file = "Iroha/master.opus" },
  { speaker = "Balamor", text = "Hm? Her?", file = "Balamor/hm-her.opus" },
  { speaker = "Balamor", text = "Oho! Look who we have here, <player>!", file = "Balamor/oho.opus" },
  { speaker = "", text = "The wind howls.", file = "_/wind.opus" },
  { speaker = "Balamor", text = "Bring <player> three <item>.", file = "Balamor/bring.opus" },
} }

-- The same pack from another generator, which lacks the narration line.
local MOSS = { pack = "test", generator = "moss", version = "0.1", lines = {
  { speaker = "Iroha", text = "Master... I met him...the ambassador.", file = "Iroha/master.opus" },
  { speaker = "Balamor", text = "Hm? Her?", file = "Balamor/hm-her.opus" },
} }

-- overrides: settings; moss: the test pack is installed from MOSS as well as Kokoro
local function client(overrides, moss)
  local c = {
    generators = moss and { "kokoro/", "moss/" } or { "kokoro/" }, moss = moss,
    lines = {}, advances = 0, appended = {}, files = {}, live = {}, stopped = {}, played = {}, levels = {}, ducks = {},
    settings = { enabled = true, narration = true, auto_advance = false, volume = 100, log = false, mode = "audio" },
    menu = false, me = { name = "Lion", pos = { x = 1, y = 2, z = 3 } }, handle = 0,
  }
  for k, v in pairs(overrides or {}) do c.settings[k] = v end
  local handlers, registered = {}, {}

  local env = setmetatable({
    chat = { add = function(line) c.lines[#c.lines + 1] = line end },
    log = { warn = function() end, info = function() end },
    settings = { get = function(key) return c.settings[key] end },
    commands = {
      register = function(name, fn) registered[name] = fn end,
      usage = function(name) return { "//" .. name .. " stop" } end,
    },
    events = { on = function(name, fn)
      handlers[name] = handlers[name] or {}
      table.insert(handlers[name], fn)
    end },
    game = {
      player = function() return c.me end,
      target = function() return nil end,
      zone = function() return 261 end,
      event = function() return { menu = c.menu and { question = "?" } or nil } end,
    },
    actions = { advance = function() c.advances = c.advances + 1 end },
    audio = {
      play = function(path, volume)
        c.handle = c.handle + 1
        c.live[c.handle], c.levels[c.handle] = true, volume
        c.played[#c.played + 1] = path
        return c.handle
      end,
      stop = function(h) c.live[h] = nil; c.stopped[#c.stopped + 1] = h end,
      playing = function(h) return c.live[h] == true end,
      volume = function(h, v) c.levels[h] = v end,
      duck_music = function(level) c.ducks[#c.ducks + 1] = level or "lifted" end,
    },
    fs = {
      list = function(path)
        if path == "audio" then return { "test/" } end
        if path == "audio/test" then return c.generators end
        return {}
      end,
      read = function(path)
        if path == "audio/test/kokoro/manifest.json" then return "manifest" end
        if path == "audio/test/moss/manifest.json" and c.moss then return "moss" end
        return c.files[path]
      end,
      append = function(path, data)
        c.appended[path] = c.appended[path] or {}
        table.insert(c.appended[path], data)
      end,
    },
    -- rows are kept as tables: encode hands back a token the test resolves with c.row
    json = {
      decode = function(content)
        if content == "manifest" then return MANIFEST end
        if content == "moss" then return MOSS end
        return c.decoded and c.decoded[content] or error("bad json")
      end,
      encode = function(value)
        c.rows = c.rows or {}
        c.rows[#c.rows + 1] = value
        return "row" .. #c.rows
      end,
    },
    require = require, ipairs = ipairs, pairs = pairs, tostring = tostring, tonumber = tonumber, type = type,
    pcall = pcall, error = error, table = table, math = math, string = string, os = { time = function() return 1000 end },
  }, { __index = function(_, name) error("init.lua read the global '" .. name .. "'", 2) end })

  local chunk = assert(loadfile("init.lua", "t", env))
  chunk()

  function c.fire(name, ...)
    for _, fn in ipairs(handlers[name] or {}) do fn(...) end
  end
  function c.command(...) registered.spoken(...) end
  function c.message(serial, speaker, text, waiting, kind)
    local info = { serial = serial, id = 0x8000 + serial, zone = 261, event = 34, speaker = speaker, text = text,
      waiting = waiting or false, kind = kind or (speaker and "event" or "system") }
    c.fire("message", info)
    return info
  end
  function c.frame() c.fire("frame", 0.016) end
  -- the helper's status file says this, and enough frames pass for the mod to look at it
  function c.helper(status)
    c.files["status.json"] = "status"
    c.decoded = c.decoded or {}
    c.decoded.status = status
  end
  function c.wait() for _ = 1, 8 do c.frame() end end
  function c.finish(h)
    c.live[h] = nil
    c.fire("sound_end", h, "finished")
  end
  -- the rows appended to a file, as the tables they were encoded from
  function c.written(path)
    local out = {}
    for _, data in ipairs(c.appended[path] or {}) do out[#out + 1] = c.rows[tonumber(data:match("^row(%d+)"))] end
    return out
  end
  return c
end

return {
  ["a line a pack has is played at the voice volume"] = function()
    local c = client({ volume = 50 })
    c.message(1, "Balamor", "Hm? Her?", true)
    T.equal(c.played, { "audio/test/kokoro/Balamor/hm-her.opus" })
    T.equal(c.levels, { 0.5 })
  end,
  ["the text is joined to one line and the player's name is the token"] = function()
    local c = client()
    c.message(1, "Iroha", "Master...\nI met him...the ambassador.", true)
    c.message(2, "Balamor", "Oho! Look who we have here, Lion!", true)
    T.equal(c.played, { "audio/test/kokoro/Iroha/master.opus", "audio/test/kokoro/Balamor/oho.opus" })
  end,
  ["a second line does not cut the first; a confirm cuts only its own"] = function()
    local c = client()
    local first = c.message(1, "Iroha", "Master... I met him...the ambassador.", false)
    local second = c.message(2, "Balamor", "Hm? Her?", true)
    T.equal(c.stopped, {})
    c.fire("message_end", first, "timed")
    T.equal(c.stopped, {})
    c.fire("message_end", second, "confirm")
    T.equal(c.stopped, { 2 })
    T.equal(c.live[1], true)
  end,
  ["the event's end stops everything"] = function()
    local c = client()
    c.message(1, "Iroha", "Master... I met him...the ambassador.", false)
    c.message(2, "Balamor", "Hm? Her?", true)
    c.fire("event_end", 34, 261, false)
    T.equal(#c.stopped, 2)
  end,
  ["the music is capped from an event's first spoken line until the event ends"] = function()
    local c = client()
    c.message(1, "Balamor", "No pack has this line.", true)
    T.equal(c.ducks, {})
    c.message(2, "Balamor", "Hm? Her?", true)
    c.message(3, "Iroha", "Master... I met him...the ambassador.", true)
    T.equal(c.ducks, { 0.5 })
    c.fire("event_end", 34, 261, false)
    T.equal(c.ducks, { 0.5, "lifted" })
    c.fire("event_end", 34, 261, false)
    T.equal(c.ducks, { 0.5, "lifted" })
    c.message(4, "Balamor", "Hm? Her?", true)
    T.equal(c.ducks, { 0.5, "lifted", 0.5 })
    c.settings.duck = 30
    c.fire("settings_changed", "duck")
    T.equal(c.ducks, { 0.5, "lifted", 0.5, "lifted", 0.3 })
    c.fire("unload")
    T.equal(#c.ducks, 6)
  end,
  ["the music is left alone at 100, and by a line outside an event"] = function()
    local c = client({ duck = 100 })
    c.message(1, "Balamor", "Hm? Her?", true)
    T.equal(c.ducks, {})
    c = client()
    c.fire("message", { serial = 1, id = 9, zone = 261, speaker = "Balamor", text = "Hm? Her?", waiting = false, kind = "npc" })
    T.equal(c.played, { "audio/test/kokoro/Balamor/hm-her.opus" })
    T.equal(c.ducks, {})
  end,
  ["a line no pack has by its text is found by the client's template"] = function()
    local c = client()
    c.fire("message", { serial = 1, id = 9, zone = 261, event = 34, speaker = "Balamor", waiting = true, kind = "event",
      text = "Bring Lion three\nbee pollen.", template = "Bring <player> three\n<item>." })
    T.equal(c.played, { "audio/test/kokoro/Balamor/bring.opus" })
    -- a template that finds nothing is a miss like any other
    c.fire("message", { serial = 2, id = 11, zone = 261, event = 34, speaker = "Iroha", waiting = true, kind = "event",
      text = "Take the dew.", template = "Take <item>." })
    T.equal(#c.played, 1)
  end,
  ["narration is spoken unless switched off"] = function()
    local c = client()
    c.message(1, nil, "The wind howls.", false)
    T.equal(c.played, { "audio/test/kokoro/_/wind.opus" })
    local quiet = client({ narration = false })
    quiet.message(1, nil, "The wind howls.", false)
    T.equal(quiet.played, {})
  end,
  ["nothing is spoken while switched off"] = function()
    local c = client({ enabled = false })
    c.message(1, "Balamor", "Hm? Her?", true)
    T.equal(c.played, {})
  end,
  ["a line no pack has is silent, and logged when the log is on"] = function()
    local c = client({ log = true })
    c.message(1, "Balamor", "A line no pack has.", true)
    T.equal(c.played, {})
    local row = c.written("misses.jsonl")[1]
    T.equal({ row.reason, row.speaker, row.text, row.zone, row.event, row.id, row.player },
      { "unknown", "Balamor", "A line no pack has.", 261, 34, 0x8001, "Lion" })
    local silent = client()
    silent.message(1, "Balamor", "A line no pack has.", true)
    T.equal(silent.written("misses.jsonl"), {})
  end,
  ["auto-advance waits for every line, fires once, and never over a menu"] = function()
    local c = client({ auto_advance = true })
    c.message(1, "Iroha", "Master... I met him...the ambassador.", false)
    c.message(2, "Balamor", "Hm? Her?", true)
    c.frame()
    T.equal(c.advances, 0)
    c.finish(2)
    c.frame()
    T.equal(c.advances, 0)
    c.finish(1)
    c.menu = true
    c.frame()
    T.equal(c.advances, 0)
    c.menu = false
    c.frame()
    c.frame()
    T.equal(c.advances, 1)
  end,
  ["no auto-advance when it is off, or for a line with no audio"] = function()
    local c = client()
    c.message(1, "Balamor", "Hm? Her?", true)
    c.finish(1)
    c.frame()
    T.equal(c.advances, 0)
    local missed = client({ auto_advance = true })
    missed.message(1, "Balamor", "A line no pack has.", true)
    missed.frame()
    T.equal(missed.advances, 0)
  end,
  ["a volume change reaches the lines sounding"] = function()
    local c = client()
    c.message(1, "Balamor", "Hm? Her?", true)
    c.settings.volume = 20
    c.fire("settings_changed", "volume", 20)
    T.equal(c.levels, { 0.2 })
  end,
  ["helper mode asks the helper for the line and plays what it makes"] = function()
    local c = client({ mode = "helper" })
    c.message(1, "Balamor", "Oho! Look who we have here, Lion!", true)
    T.equal(c.played, {})
    local row = c.written("queue.jsonl")[1]
    local id = row.id
    T.equal({ type(id), row.speaker, row.text, row.prompted, row.zone },
      { "string", "Balamor", "Oho! Look who we have here, <player>!", true, 261 })
    c.helper({ ready = {} })
    c.wait()
    T.equal(c.played, {})
    c.helper({ ready = { [id] = "helper/cache/abc.wav" } })
    c.wait()
    T.equal(c.played, { "helper/cache/abc.wav" })
    c.wait()
    T.equal(c.played, { "helper/cache/abc.wav" })   -- once
  end,
  ["helper mode keeps a speaker's lines in order, whichever is made first"] = function()
    local c = client({ mode = "helper" })
    c.message(1, "Balamor", "One.", false)
    c.message(2, "Balamor", "Two.", false)
    c.message(3, "Iroha", "Three.", false)
    local rows = c.written("queue.jsonl")
    c.helper({ ready = { [rows[2].id] = "two.wav", [rows[3].id] = "three.wav" } })
    c.wait()
    T.equal(c.played, { "three.wav" })   -- Iroha talks over Balamor's silence; his second waits for his first
    c.helper({ ready = { [rows[1].id] = "one.wav", [rows[2].id] = "two.wav" } })
    c.wait()
    T.equal(c.played, { "three.wav", "one.wav" })
    c.finish(2)
    T.equal(c.played, { "three.wav", "one.wav", "two.wav" })
  end,
  ["helper mode: a line confirmed before it is made is cancelled and never heard"] = function()
    local c = client({ mode = "helper" })
    local info = c.message(1, "Balamor", "Hm? Her?", true)
    local id = c.written("queue.jsonl")[1].id
    c.fire("message_end", info, "confirm")
    T.equal(c.written("queue.jsonl")[2].cancel, id)
    c.helper({ ready = { [id] = "late.wav" } })
    c.wait()
    T.equal(c.played, {})
  end,
  ["helper mode: the event's end tells the helper to stop, and a failed line is a miss"] = function()
    local c = client({ mode = "helper", log = true })
    c.message(1, "Balamor", "Hm? Her?", true)
    c.fire("event_end", 34, 261, false)
    local rows = c.written("queue.jsonl")
    T.equal({ rows[2].stop, rows[2].reason }, { true, "release" })
    c.message(2, "Balamor", "<Sigh>", true)
    rows = c.written("queue.jsonl")
    c.helper({ ready = {}, failed = { [rows[3].id] = "stage direction only" } })
    c.wait()
    local miss = c.written("misses.jsonl")[1]
    T.equal({ miss.reason, miss.detail }, { "helper", "stage direction only" })
  end,
  ["helper mode advances when the line the helper made has been heard"] = function()
    local c = client({ mode = "helper", auto_advance = true })
    c.message(1, "Balamor", "Hm? Her?", true)
    c.wait()
    T.equal(c.advances, 0)   -- still being made
    c.helper({ ready = { [c.written("queue.jsonl")[1].id] = "hm.wav" } })
    c.wait()
    T.equal(c.advances, 0)   -- sounding
    c.finish(1)
    c.frame()
    c.frame()
    T.equal(c.advances, 1)
  end,
  ["with a pack from two generators, the best installed speaks and the other fills in"] = function()
    local c = client(nil, true)
    c.message(1, "Balamor", "Hm? Her?", true)
    c.message(2, nil, "The wind howls.", false)
    T.equal(c.played, { "audio/test/moss/Balamor/hm-her.opus", "audio/test/kokoro/_/wind.opus" })
  end,
  ["the Voices setting picks the generator, at once"] = function()
    local c = client({ generator = "kokoro" }, true)
    c.message(1, "Balamor", "Hm? Her?", false)
    c.settings.generator = "moss"
    c.fire("settings_changed", "generator", "moss")
    c.message(2, "Iroha", "Master... I met him...the ambassador.", false)
    c.settings.generator = "elevenlabs"   -- not installed: the best installed again
    c.fire("settings_changed", "generator", "elevenlabs")
    c.finish(1)   -- Balamor's first line is over, so his next need not wait its turn
    c.message(3, "Balamor", "Hm? Her?", false)
    T.equal(c.played, { "audio/test/kokoro/Balamor/hm-her.opus", "audio/test/moss/Iroha/master.opus",
      "audio/test/moss/Balamor/hm-her.opus" })
  end,
  ["the commands: test, stop, packs"] = function()
    local c = client()
    c.command("test", "Balamor", ":", "Hm?", "Her?")
    T.equal(c.played, { "audio/test/kokoro/Balamor/hm-her.opus" })
    T.equal(c.lines[#c.lines], "Spoken: playing audio/test/kokoro/Balamor/hm-her.opus")
    c.command("stop")
    T.equal(c.stopped, { 1 })
    c.command("packs")
    T.equal(c.lines[#c.lines], "Spoken:   voices: kokoro only")
    c.command("test", "Nobody", ":", "Nothing.")
    T.equal(c.lines[#c.lines], "Spoken: missed (unknown) Nobody: Nothing.")
    c.command("status")
    c.command("reload")
    c.command("debug")
    c.command()
    c.command("nonsense")
    T.equal(c.lines[#c.lines], "Spoken: unknown command; //spoken help")
  end,
}
