-- init.lua run against stand-ins for the client's API, in its own environment so nothing leaks into the other
-- tests. The "message" and "message_end" events and the audio handles are the API the mod is written for
-- (see the head of init.lua); the stand-ins are that API as planned.
local T = require("test.t")

local MANIFEST = { pack = "test", version = "0.1", lines = {
  { speaker = "Iroha", text = "Master... I met him...the ambassador.", file = "Iroha/master.opus" },
  { speaker = "Balamor", text = "Hm? Her?", file = "Balamor/hm-her.opus" },
  { speaker = "Balamor", text = "Oho! Look who we have here, <player>!", file = "Balamor/oho.opus" },
  { speaker = "", text = "The wind howls.", file = "_/wind.opus" },
} }

local function client(overrides)
  local c = {
    lines = {}, advances = 0, appended = {}, files = {}, live = {}, stopped = {}, played = {}, levels = {},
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
    },
    fs = {
      list = function(path) return path == "audio" and { "test/" } or {} end,
      read = function(path)
        if path == "audio/test/manifest.json" then return "manifest" end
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
    T.equal(c.played, { "audio/test/Balamor/hm-her.opus" })
    T.equal(c.levels, { 0.5 })
  end,
  ["the text is joined to one line and the player's name is the token"] = function()
    local c = client()
    c.message(1, "Iroha", "Master...\nI met him...the ambassador.", true)
    c.message(2, "Balamor", "Oho! Look who we have here, Lion!", true)
    T.equal(c.played, { "audio/test/Iroha/master.opus", "audio/test/Balamor/oho.opus" })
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
  ["narration is spoken unless switched off"] = function()
    local c = client()
    c.message(1, nil, "The wind howls.", false)
    T.equal(c.played, { "audio/test/_/wind.opus" })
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
  ["helper mode queues the line and a stop, and plays nothing"] = function()
    local c = client({ mode = "helper" })
    local info = c.message(1, "Balamor", "Oho! Look who we have here, Lion!", true)
    c.fire("message_end", info, "confirm")
    T.equal(c.played, {})
    local rows = c.written("queue.jsonl")
    T.equal({ rows[1].seq, rows[1].speaker, rows[1].text, rows[1].prompted, rows[1].zone },
      { 1, "Balamor", "Oho! Look who we have here, <player>!", true, 261 })
    T.equal({ rows[2].seq, rows[2].stop, rows[2].reason }, { 2, true, "advance" })
  end,
  ["helper mode advances when the helper says the line is done"] = function()
    local c = client({ mode = "helper", auto_advance = true })
    c.message(1, "Balamor", "Hm? Her?", true)
    c.frame()
    T.equal(c.advances, 0)
    c.files["status.json"] = "status"
    c.decoded = { status = { seq = 1, state = "done" } }
    c.frame()
    c.frame()
    T.equal(c.advances, 1)
  end,
  ["the commands: test, stop, packs"] = function()
    local c = client()
    c.command("test", "Balamor", ":", "Hm?", "Her?")
    T.equal(c.played, { "audio/test/Balamor/hm-her.opus" })
    T.equal(c.lines[#c.lines], "Spoken: playing audio/test/Balamor/hm-her.opus")
    c.command("stop")
    T.equal(c.stopped, { 1 })
    c.command("packs")
    T.equal(c.lines[#c.lines], "Spoken: test 0.1 (4 lines)")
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
