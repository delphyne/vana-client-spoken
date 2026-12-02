-- Installed audio packs: finds every <root>/<pack>/<generator>/manifest.json, builds the lookup index in memory,
-- and answers "which file speaks this line" by speaker plus text (docs/Audio-Packs.md). Pure Lua: the file calls
-- and the JSON decoder are passed in, so the tests run outside the game.
--
-- The generator is the speech engine a pack's audio was made with ("kokoro", "moss", "elevenlabs"). It is a folder
-- of the pack so that one pack can be installed from several at once, and the player picks which to hear: the
-- preferred generator's file speaks a line when it has one, and the others fill in the lines it lacks.
--
-- A manifest: { "pack": "rhapsodies", "generator": "moss", "version": "0.2", "lines": [ { "speaker": "Iroha",
-- "text": "...", "file": "Iroha/i-bid-you.7f3a.opus", "duration": 3.2 }, ... ] }. The version is in the manifest,
-- not the path: an upgrade replaces the generator's folder (built beside it as <generator>.part, then swapped).
local packs = {}

-- Which generator speaks a line when the player has no preference, or theirs lacks it: best first. One not named
-- here comes after these, by name.
packs.RANK = { "elevenlabs", "moss", "kokoro" }

local function key(speaker, text)
  return speaker .. "\n" .. text
end

-- Letters and digits only, lower case: two lines that differ by punctuation, spacing or quote style fold to the
-- same string.
local function fold(s)
  return (s:lower():gsub("[^a-z0-9]", ""))
end
packs.fold = fold

local function add(list_by_key, k, value)
  local list = list_by_key[k]
  if not list then
    list = {}
    list_by_key[k] = list
  end
  list[#list + 1] = value
end

-- The generators installed, in the order a line is looked for: the preferred one, then RANK, then the rest.
local function order(index)
  local out, seen = {}, {}
  local function take(name)
    if index.has[name] and not seen[name] then
      seen[name] = true
      out[#out + 1] = name
    end
  end
  if index.preferred then take(index.preferred) end
  for _, name in ipairs(packs.RANK) do take(name) end
  local rest = {}
  for name in pairs(index.has) do
    if not seen[name] then rest[#rest + 1] = name end
  end
  table.sort(rest)
  for _, name in ipairs(rest) do take(name) end
  return out
end

function packs.new(root)
  return {
    root = root,
    packs = {},      -- { name, generator, version, lines }
    by_key = {},     -- speaker\ntext -> generator -> { pack, generator, version, path, duration }
    by_text = {},    -- text -> { speakers }
    by_fold = {},    -- fold(speaker)\nfold(text) -> { { speaker, text } }
    has = {},        -- generator -> true, for those installed
    order = {},      -- the generators, in the order a line is looked for
    preferred = nil, -- the player's generator, or nil for none
    warnings = {},
    lines = 0,       -- distinct lines, whichever generators have them
    conflicts = 0,   -- lines an earlier pack of the same generator already had; the first pack by name wins
  }
end

-- The player's choice of generator: a name, or nil / "auto" for the best installed.
function packs.prefer(index, generator)
  index.preferred = (generator ~= nil and generator ~= "" and generator ~= "auto") and generator or nil
  index.order = order(index)
end

-- Adds one decoded manifest, found as <root>/<name>/<generator>/manifest.json.
function packs.add(index, name, generator, manifest)
  local where = name .. "/" .. generator
  if type(manifest) ~= "table" or type(manifest.lines) ~= "table" then
    index.warnings[#index.warnings + 1] = ("%s: manifest has no lines, ignored"):format(where)
    return
  end
  local version = tostring(manifest.version or "?")
  local count = 0
  for _, row in ipairs(manifest.lines) do
    if type(row.speaker) == "string" and type(row.text) == "string" and type(row.file) == "string" then
      local k = key(row.speaker, row.text)
      local by_generator = index.by_key[k]
      if not by_generator then
        by_generator = {}
        index.by_key[k] = by_generator
        add(index.by_text, row.text, row.speaker)
        add(index.by_fold, key(fold(row.speaker), fold(row.text)), { speaker = row.speaker, text = row.text })
        index.lines = index.lines + 1
      end
      if by_generator[generator] then
        index.conflicts = index.conflicts + 1
      else
        by_generator[generator] = {
          pack = name, generator = generator, version = version, duration = row.duration,
          path = index.root .. "/" .. where .. "/" .. row.file,
        }
        count = count + 1
      end
    end
  end
  index.packs[#index.packs + 1] = { name = name, generator = generator, version = version, lines = count }
  index.has[generator] = true
  index.order = order(index)
end

-- The folders in a listing (names ending in "/"), without the slash, sorted.
local function folders_of(names)
  local out = {}
  for _, name in ipairs(names) do
    if name:sub(-1) == "/" then out[#out + 1] = name:sub(1, -2) end
  end
  table.sort(out)
  return out
end

-- The index over every pack under root. io supplies list(path) (names, a folder's ending in "/"; nil or an error
-- when there is no such folder), read(path) (the whole file or nil) and decode(text) (JSON to tables; may raise).
-- prefer is the player's generator (packs.prefer).
function packs.load(root, io, prefer)
  local index = packs.new(root)
  packs.prefer(index, prefer)
  local ok, names = pcall(io.list, root)
  if not ok or type(names) ~= "table" then return index end
  local function warn(...)
    index.warnings[#index.warnings + 1] = string.format(...)
  end
  for _, name in ipairs(folders_of(names)) do
    local listed, inside = pcall(io.list, root .. "/" .. name)
    local generators = folders_of(listed and type(inside) == "table" and inside or {})
    local found = 0
    for _, generator in ipairs(generators) do
      local where = name .. "/" .. generator
      if generator:find("%.part$") then
        warn("%s: being built or downloaded, ignored", where)
        found = found + 1
      else
        local read_ok, content = pcall(io.read, root .. "/" .. where .. "/manifest.json")
        if read_ok and type(content) == "string" then
          found = found + 1
          local decoded, manifest = pcall(io.decode, content)
          if decoded then
            packs.add(index, name, generator, manifest)
          else
            warn("%s: manifest unreadable (%s)", where, tostring(manifest))
          end
        end
      end
    end
    if found == 0 then
      local old_ok, old = pcall(io.read, root .. "/" .. name .. "/manifest.json")
      if old_ok and type(old) == "string" then
        warn("%s: its manifest is not in a generator's folder (%s/<generator>/manifest.json), ignored", name, name)
      else
        warn("%s: no generator folder with a manifest.json, ignored", name)
      end
    end
  end
  return index
end

-- The file that speaks a line: the preferred generator's, else the best other generator's that has it.
function packs.lookup(index, speaker, text)
  local by_generator = index.by_key[key(speaker, text)]
  if not by_generator then return nil end
  for _, generator in ipairs(index.order) do
    if by_generator[generator] then return by_generator[generator] end
  end
  return nil
end

-- Why a line was missed: the same text spoken by other names, and lines that fold to the same letters (a
-- punctuation or quote difference).
function packs.diagnose(index, speaker, text, limit)
  limit = limit or 3
  local speakers = {}
  for _, s in ipairs(index.by_text[text] or {}) do
    if s ~= speaker then speakers[#speakers + 1] = s end
  end
  local near = {}
  for _, row in ipairs(index.by_fold[key(fold(speaker), fold(text))] or {}) do
    if (row.speaker ~= speaker or row.text ~= text) and #near < limit then near[#near + 1] = row end
  end
  return { speakers_with_text = speakers, near = near }
end

-- "rhapsodies/moss 0.2 (1193 lines)" per pack and generator, or a note that nothing is installed.
function packs.describe(index)
  if #index.packs == 0 then return { "no audio packs installed under " .. index.root } end
  local out = {}
  for _, p in ipairs(index.packs) do
    out[#out + 1] = ("%s/%s %s (%d lines)"):format(p.name, p.generator, p.version, p.lines)
  end
  return out
end

-- "moss first, then kokoro": the order lines are looked for in, or nil when nothing is installed.
function packs.describe_order(index)
  if #index.order == 0 then return nil end
  if #index.order == 1 then return index.order[1] .. " only" end
  return index.order[1] .. " first, then " .. table.concat(index.order, ", ", 2)
end

return packs
