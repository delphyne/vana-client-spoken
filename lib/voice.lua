-- The lines that are sounding. Several can sound at once: where two people talk over one another both are heard,
-- so a new line never cuts an old one. A line is cut only when the player moves past it (a confirm) or the event
-- ends. Pure Lua: the audio calls are passed in (play(path, volume) -> handle, stop(handle), playing(handle),
-- volume(handle, level)).
local Voice = {}
Voice.__index = Voice

function Voice.new(audio)
  return setmetatable({
    audio = audio,
    lines = {},        -- message serial -> { handle, path }
    waiting = nil,     -- the serial of the message on screen that waits for the player, if any
    spoke = false,     -- that message had audio
    advanced = nil,    -- the serial already advanced for
  }, Voice)
end

-- A message opened. path is its audio, or nil when no pack has it; waiting says the game waits for the player.
-- Returns true, or false and why when the sound could not start.
function Voice:open(serial, path, volume, waiting)
  local ok, handle = true, nil
  if path then
    ok, handle = pcall(self.audio.play, path, volume)
    if ok and handle == nil then ok, handle = false, "the client gave no handle" end
    if ok then self.lines[serial] = { handle = handle, path = path } end
  end
  if waiting then
    self.waiting, self.spoke = serial, path ~= nil and ok
  end
  if not ok then return false, tostring(handle) end
  return true
end

-- A message closed. how is the client's: "confirm" or "cancel" (the player, or an advance, dismissed it) and
-- "event_end" cut its sound; "timed" (it closed by itself) and "replaced" (another message took its window) let
-- it run on, which is how two people talking over one another are both heard.
function Voice:close(serial, how)
  if self.waiting == serial then self.waiting, self.spoke = nil, false end
  if how == "timed" or how == "replaced" then return end
  local line = self.lines[serial]
  if line then
    self.audio.stop(line.handle)
    self.lines[serial] = nil
  end
end

function Voice:stop_all()
  for serial, line in pairs(self.lines) do
    self.audio.stop(line.handle)
    self.lines[serial] = nil
  end
  self.waiting, self.spoke = nil, false
end

-- True while any line still sounds; finished ones are forgotten here.
function Voice:busy()
  local busy = false
  for serial, line in pairs(self.lines) do
    if self.audio.playing(line.handle) then
      busy = true
    else
      self.lines[serial] = nil
    end
  end
  return busy
end

function Voice:set_volume(level)
  for _, line in pairs(self.lines) do self.audio.volume(line.handle, level) end
end

-- The serial to advance past now, once per message: the waiting message had audio and every line has finished.
function Voice:due()
  local serial = self.waiting
  if not serial or not self.spoke or self.advanced == serial then return nil end
  if self:busy() then return nil end
  self.advanced = serial
  return serial
end

function Voice:count()
  local n = 0
  for _ in pairs(self.lines) do n = n + 1 end
  return n
end

return Voice
