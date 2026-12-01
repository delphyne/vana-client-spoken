-- Installed audio packs: finds every <root>/<pack>/manifest.json, builds the lookup index in memory, and answers
-- "which file speaks this line" by speaker plus text (docs/Audio-Packs.md). Pure Lua: the file calls and the JSON
-- decoder are passed in, so the tests run outside the game.
--
-- A manifest: { "pack": "rhapsodies", "version": "0.2", "lines": [ { "speaker": "Iroha", "text": "...",
-- "file": "Iroha/i-bid-you.7f3a.opus", "duration": 3.2 }, ... ] }. The version is in the manifest, not the path:
-- an upgrade replaces the folder (downloaded beside it as <pack>.part, then swapped).
local packs = {}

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

function packs.new(root)
  return {
    root = root,
    packs = {},     -- { name, version, lines }
    by_key = {},    -- speaker\ntext -> { pack, version, path, duration }
    by_text = {},   -- text -> { speakers }
    by_fold = {},   -- fold(speaker)\nfold(text) -> { { speaker, text } }
    warnings = {},
    lines = 0,
    conflicts = 0,  -- lines a pack earlier in name order already had; the first pack wins
  }
end

-- Adds one decoded manifest under the folder name it was found in.
function packs.add(index, name, manifest)
  if type(manifest) ~= "table" or type(manifest.lines) ~= "table" then
    index.warnings[#index.warnings + 1] = ("%s: manifest has no lines, ignored"):format(name)
    return
  end
  local version = tostring(manifest.version or "?")
  local count = 0
  for _, row in ipairs(manifest.lines) do
    if type(row.speaker) == "string" and type(row.text) == "string" and type(row.file) == "string" then
      local k = key(row.speaker, row.text)
      if index.by_key[k] then
        index.conflicts = index.conflicts + 1
      else
        index.by_key[k] = {
          pack = name, version = version, duration = row.duration,
          path = index.root .. "/" .. name .. "/" .. row.file,
        }
        add(index.by_text, row.text, row.speaker)
        add(index.by_fold, key(fold(row.speaker), fold(row.text)), { speaker = row.speaker, text = row.text })
        count = count + 1
      end
    end
  end
  index.packs[#index.packs + 1] = { name = name, version = version, lines = count }
  index.lines = index.lines + count
end

-- The index over every pack under root. io supplies list(path) (names, a folder's ending in "/"; nil or an error
-- when there is no such folder), read(path) (the whole file or nil) and decode(text) (JSON to tables; may raise).
function packs.load(root, io)
  local index = packs.new(root)
  local ok, names = pcall(io.list, root)
  if not ok or type(names) ~= "table" then return index end
  local folders = {}
  for _, name in ipairs(names) do
    if name:sub(-1) == "/" then folders[#folders + 1] = name:sub(1, -2) end
  end
  table.sort(folders)
  for _, name in ipairs(folders) do
    if name:find("%.part$") then
      index.warnings[#index.warnings + 1] = ("%s: download in progress, ignored"):format(name)
    else
      local read_ok, content = pcall(io.read, root .. "/" .. name .. "/manifest.json")
      if not read_ok or type(content) ~= "string" then
        index.warnings[#index.warnings + 1] = ("%s: no manifest.json, ignored"):format(name)
      else
        local decoded, manifest = pcall(io.decode, content)
        if decoded then
          packs.add(index, name, manifest)
        else
          index.warnings[#index.warnings + 1] = ("%s: manifest unreadable (%s)"):format(name, tostring(manifest))
        end
      end
    end
  end
  return index
end

function packs.lookup(index, speaker, text)
  return index.by_key[key(speaker, text)]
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

-- "rhapsodies 0.2 (1193 lines)" per pack, or a note that nothing is installed.
function packs.describe(index)
  if #index.packs == 0 then return { "no audio packs installed under " .. index.root } end
  local out = {}
  for _, p in ipairs(index.packs) do
    out[#out + 1] = ("%s %s (%d lines)"):format(p.name, p.version, p.lines)
  end
  return out
end

return packs
