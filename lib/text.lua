-- What is left to do to a dialogue line before it is looked up. vana-client hands a mod the message already
-- decoded, with its codes filled in and its colours gone, so the Shift-JIS and control-byte work the Windower
-- addon did here is the client's now. Pure Lua: no client API.
local text = {}

local function plain(s)
  return (s:gsub("%p", "%%%0"))
end

-- The token a pack line carries where the game printed the player's name, so the same line is one key for every
-- player (docs/Audio-Packs.md).
text.PLAYER = "<player>"

-- Replaces every whole-word occurrence of the player's name in a line with the token, and the speaker when the
-- player is the one talking. Whole words only: a player called Lion must not swallow the start of "Lionel". Names
-- are letters only, so the frontier is a letter boundary.
function text.player_token(speaker, line, name)
  if not name or name == "" then return speaker, line end
  local pattern = "%f[%a]" .. plain(name) .. "%f[%A]"
  line = line:gsub(pattern, text.PLAYER)
  if speaker == name then speaker = text.PLAYER end
  return speaker, line
end

-- One space between words and none at the ends: a message's pages and line breaks join into one line.
function text.squeeze(line)
  return (line:gsub("%s+", " "):gsub("^ ", ""):gsub(" $", ""))
end

-- "Name : text" as typed after `spoken test`; a line with no name is narration.
function text.split(line)
  local speaker, rest = line:match("^(.-) : (.*)$")
  if speaker and #speaker < 32 then return text.squeeze(speaker), text.squeeze(rest) end
  return "", text.squeeze(line)
end

return text
