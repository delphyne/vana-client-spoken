-- lib/: the pure parts, under plain Lua.
local T = require("test.t")
local text = require("lib.text")
local packs = require("lib.packs")
local Voice = require("lib.voice")
local misses = require("lib.misses")

-- An in-memory folder tree: path -> content, a folder being any path with something under it.
local function tree(files)
  return {
    list = function(path)
      local seen, out = {}, {}
      for name in pairs(files) do
        if name:sub(1, #path + 1) == path .. "/" then
          local rest = name:sub(#path + 2)
          local first, more = rest:match("^([^/]+)(/?)")
          local entry = first .. more
          if not seen[entry] then
            seen[entry] = true
            out[#out + 1] = entry
          end
        end
      end
      table.sort(out)
      return out
    end,
    -- a manifest here is a Lua table: read hands out a token for it, as a file's text, and decode gives it back;
    -- any other text stands for bad JSON
    read = function(path)
      local content = files[path]
      if type(content) == "table" then return "table:" .. path end
      return content
    end,
    decode = function(content)
      local path = content:match("^table:(.*)$")
      if not path then error("bad json") end
      return files[path]
    end,
  }
end

local function manifest(version, lines)
  return { pack = "x", version = version, lines = lines }
end

local RHAPSODIES = manifest("0.2", {
  { speaker = "Iroha", text = "Master... I met him...the ambassador.", file = "Iroha/master.1a2b.opus", duration = 3.1 },
  { speaker = "Balamor", text = "Hm? Her?", file = "Balamor/hm-her.3c4d.opus" },
  { speaker = "", text = "The wind howls.", file = "_/the-wind.5e6f.opus" },
  { speaker = "Iroha", text = "Well met, <player>.", file = "Iroha/well-met.7a8b.opus" },
  { speaker = 3, text = "not a row", file = "x" },
})

-- A fake of the client's audio: handles count up; finish(h) ends a sound as running out would.
local function audio()
  local a = { next = 0, live = {}, stopped = {}, levels = {}, played = {} }
  function a.play(path, volume)
    if a.fail then error(a.fail, 0) end
    a.next = a.next + 1
    a.live[a.next] = true
    a.levels[a.next] = volume
    a.played[#a.played + 1] = path
    return a.next
  end
  function a.stop(h) a.live[h] = nil; a.stopped[#a.stopped + 1] = h end
  function a.playing(h) return a.live[h] == true end
  function a.volume(h, v) a.levels[h] = v end
  function a.finish(h) a.live[h] = nil end
  return a
end

return {
  ["player_token swaps whole words only"] = function()
    T.equal({ text.player_token("Lion", "Lion, meet Lionel. Lion's here, Lion.", "Lion") },
      { "<player>", "<player>, meet Lionel. <player>'s here, <player>." })
  end,
  ["player_token leaves the line alone without a name"] = function()
    T.equal({ text.player_token("Iroha", "Well met.", nil) }, { "Iroha", "Well met." })
    T.equal({ text.player_token("Iroha", "Well met.", "") }, { "Iroha", "Well met." })
  end,
  ["player_token takes a name with pattern characters as it is"] = function()
    T.equal({ text.player_token("A", "Hello, A.b! Not Axb.", "A.b") }, { "A", "Hello, <player>! Not Axb." })
  end,
  ["squeeze joins pages and line breaks into one line"] = function()
    T.equal(text.squeeze("  Master...\nI met him...\n\n the ambassador. "), "Master... I met him... the ambassador.")
  end,
  ["split reads a typed line"] = function()
    T.equal({ text.split("Iroha : Well met.") }, { "Iroha", "Well met." })
    T.equal({ text.split("The wind howls.") }, { "", "The wind howls." })
  end,

  ["load indexes each pack's manifest"] = function()
    local index = packs.load("audio", tree({ ["audio/rhapsodies/manifest.json"] = RHAPSODIES }))
    T.equal(packs.describe(index), { "rhapsodies 0.2 (4 lines)" })
    T.equal(packs.lookup(index, "Balamor", "Hm? Her?").path, "audio/rhapsodies/Balamor/hm-her.3c4d.opus")
    T.equal(packs.lookup(index, "", "The wind howls.").path, "audio/rhapsodies/_/the-wind.5e6f.opus")
    T.equal(packs.lookup(index, "Iroha", "Hm? Her?"), nil)
    T.equal(index.warnings, {})
  end,
  ["load with no audio folder is an empty index"] = function()
    local index = packs.load("audio", tree({}))
    T.equal(packs.describe(index), { "no audio packs installed under audio" })
    local broken = packs.load("audio", { list = function() error("no such folder") end })
    T.equal(broken.lines, 0)
  end,
  ["load skips a download in progress, a folder with no manifest and a bad manifest"] = function()
    local index = packs.load("audio", tree({
      ["audio/rhapsodies/manifest.json"] = RHAPSODIES,
      ["audio/rhapsodies.part/manifest.json"] = RHAPSODIES,
      ["audio/empty/Iroha/x.opus"] = "",
      ["audio/broken/manifest.json"] = "{",
      ["audio/odd/manifest.json"] = { pack = "odd" },
      ["audio/readme.txt"] = "not a pack",
    }))
    T.equal(packs.describe(index), { "rhapsodies 0.2 (4 lines)" })
    T.equal(#index.warnings, 4)
  end,
  ["the first pack by name wins a line two packs have"] = function()
    local other = manifest("1.0", { { speaker = "Balamor", text = "Hm? Her?", file = "b.opus" } })
    local index = packs.load("audio", tree({
      ["audio/rhapsodies/manifest.json"] = RHAPSODIES, ["audio/adoulin/manifest.json"] = other,
    }))
    T.equal(packs.lookup(index, "Balamor", "Hm? Her?").path, "audio/adoulin/b.opus")
    T.equal(index.conflicts, 1)
  end,
  ["diagnose finds the same text under another name and a line that differs by punctuation"] = function()
    local index = packs.load("audio", tree({ ["audio/rhapsodies/manifest.json"] = RHAPSODIES }))
    T.equal(packs.diagnose(index, "", "Hm? Her?").speakers_with_text, { "Balamor" })
    T.equal(packs.diagnose(index, "Balamor", "Hm?  Her").near, { { speaker = "Balamor", text = "Hm? Her?" } })
    T.equal(packs.diagnose(index, "Balamor", "Hm? Her?").near, {})
  end,

  ["a new line does not cut the one sounding"] = function()
    local a = audio()
    local v = Voice.new(a)
    T.equal({ v:open(1, "one.opus", 0.5, false) }, { true })
    T.equal({ v:open(2, "two.opus", 0.5, true) }, { true })
    T.equal(a.stopped, {})
    T.equal(v:count(), 2)
    T.equal(a.levels, { 0.5, 0.5 })
  end,
  ["a confirm cuts that line only"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "one.opus", 1, false)
    v:open(2, "two.opus", 1, true)
    v:close(2, "confirm")
    T.equal(a.stopped, { 2 })
    T.equal(a.playing(1), true)
  end,
  ["a line that closes by itself, or gives way to the next, runs on"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "one.opus", 1, false)
    v:close(1, "timed")
    v:open(2, "two.opus", 1, true)
    v:close(2, "replaced")
    T.equal(a.stopped, {})
    T.equal(v:busy(), true)
    T.equal(v:count(), 2)
  end,
  ["a cancel cuts the line as a confirm does"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "one.opus", 1, true)
    v:close(1, "cancel")
    T.equal(a.stopped, { 1 })
  end,
  ["the event's end stops every line"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "one.opus", 1, false)
    v:open(2, "two.opus", 1, true)
    v:close(2, "event_end")
    v:stop_all()
    T.equal(#a.stopped, 2)
    T.equal(v:count(), 0)
    T.equal(v:due(), nil)
  end,
  ["a line with no audio makes no sound and is not advanced"] = function()
    local a = audio()
    local v = Voice.new(a)
    T.equal({ v:open(1, nil, 1, true) }, { true })
    T.equal(a.played, {})
    T.equal(v:due(), nil)
  end,
  ["a sound that cannot start is reported"] = function()
    local a = audio()
    a.fail = "not an Opus file"
    local v = Voice.new(a)
    T.equal({ v:open(1, "bad.opus", 1, true) }, { false, "not an Opus file" })
    T.equal(v:due(), nil)
  end,
  ["an advance is due once, when every line has finished"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "overlap.opus", 1, false)
    v:open(2, "waiting.opus", 1, true)
    T.equal(v:due(), nil)
    a.finish(2)
    T.equal(v:due(), nil)   -- the other line still sounds
    a.finish(1)
    T.equal(v:due(), 2)
    T.equal(v:due(), nil)
  end,
  ["no advance for a line that does not wait, or after it closed"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "one.opus", 1, false)
    a.finish(1)
    T.equal(v:due(), nil)
    v:open(2, "two.opus", 1, true)
    v:close(2, "confirm")
    T.equal(v:due(), nil)
  end,
  ["set_volume reaches every line sounding"] = function()
    local a = audio()
    local v = Voice.new(a)
    v:open(1, "one.opus", 1, false)
    v:open(2, "two.opus", 1, false)
    v:set_volume(0.25)
    T.equal(a.levels, { 0.25, 0.25 })
  end,

  ["a miss row says what was looked up and what is near it"] = function()
    local index = packs.load("audio", tree({ ["audio/rhapsodies/manifest.json"] = RHAPSODIES }))
    local row = misses.row(index, "unknown", nil,
      { speaker = "", text = "Hm? Her?", id = 0x26, zone = 261, event = 34, kind = "event", waiting = true },
      { player = "Lion", pos = { x = 1, y = 2, z = 3 } }, 1000)
    T.equal(row.speakers_with_text, { "Balamor" })
    T.equal({ row.reason, row.zone, row.event, row.id, row.waiting, row.player, row.t },
      { "unknown", 261, 34, 0x26, true, "Lion", 1000 })
    T.equal(row.packs, { "rhapsodies 0.2 (4 lines)" })
  end,
}
