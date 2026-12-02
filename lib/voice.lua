-- The lines that are sounding. Two speakers can sound at once: where two people talk over one another both are
-- heard, so a new line never cuts another's. One speaker cannot talk over themself: a line whose speaker still has
-- a line sounding waits its turn and starts when that one ends. A line is cut only when the player moves past it
-- (a confirm) or the event ends. Nothing here polls: the client's sound_end event says when a sound is over
-- (Voice:ended), and that is when a speaker's next line starts. Pure Lua: the audio calls are passed in
-- (play(path, volume) -> handle, stop(handle), volume(handle, level); playing(handle) only for the trace).
local Voice = {}
Voice.__index = Voice

function Voice.new(audio)
  return setmetatable({
    audio = audio,
    lines = {},        -- message serial -> { handle, path, speaker }
    queue = {},        -- lines waiting for their speaker's turn, oldest first: { serial, path, volume, speaker }
    waiting = nil,     -- the serial of the message on screen that waits for the player, if any
    spoke = false,     -- that message had audio
    advanced = nil,    -- the serial already advanced for
    on_error = nil,    -- called (path, why) when a line that waited its turn could not start
    trace = nil,       -- called (what, serial, speaker, detail) at each thing that happens to a line, for debugging
  }, Voice)
end

function Voice:start(serial, path, volume, speaker)
  local ok, handle = pcall(self.audio.play, path, volume)
  if ok and handle == nil then ok, handle = false, "the client gave no handle" end
  if not ok then
    self:say("failed", serial, speaker, tostring(handle))
    return false, tostring(handle)
  end
  self.lines[serial] = { handle = handle, path = path, speaker = speaker }
  self:say("start", serial, speaker, ("handle %s %s"):format(tostring(handle), path))
  return true
end

function Voice:say(what, serial, speaker, detail)
  if self.trace then self.trace(what, serial, speaker, detail) end
end

-- Whether the speaker has a line sounding, or one waiting its turn.
function Voice:talking(speaker)
  if speaker == nil then return false end
  for _, q in ipairs(self.queue) do
    if q.speaker == speaker then return true end
  end
  for _, line in pairs(self.lines) do
    if line.speaker == speaker then return true end
  end
  return false
end

-- Starts each waiting line whose speaker has fallen silent, in the order the lines came.
function Voice:pump()
  local held, i = {}, 1
  while i <= #self.queue do
    local q = self.queue[i]
    local busy = held[q.speaker]
    if not busy then
      for _, line in pairs(self.lines) do
        if line.speaker == q.speaker then busy = true break end
      end
    end
    if busy then
      held[q.speaker] = true
      i = i + 1
    else
      table.remove(self.queue, i)
      local ok, why = self:start(q.serial, q.path, q.volume, q.speaker)
      if ok then
        held[q.speaker] = true
      else
        if self.waiting == q.serial then self.spoke = false end
        if self.on_error then self.on_error(q.path, why) end
      end
    end
  end
end

-- A message opened. path is its audio, or nil when no pack has it; waiting says the game waits for the player;
-- speaker is who says it ("" for narration, which is one speaker; nil for a line that waits for nobody).
-- Returns true, or false and why when the sound could not start. A line that has to wait its turn returns true.
function Voice:open(serial, path, volume, waiting, speaker)
  local ok, why = true, nil
  if path then
    if self:talking(speaker) then
      self.queue[#self.queue + 1] = { serial = serial, path = path, volume = volume, speaker = speaker }
      self:say("wait", serial, speaker, self:state())
    else
      ok, why = self:start(serial, path, volume, speaker)
    end
  end
  if waiting then
    self.waiting, self.spoke = serial, path ~= nil and ok
  end
  if not ok then return false, why end
  return true
end

-- A message closed. how is the client's: "confirm" or "cancel" (the player, or an advance, dismissed it) and
-- "event_end" cut its sound, or drop it if it had not started; "timed" (it closed by itself) and "replaced"
-- (another message took its window) let it run on, or keep its turn.
function Voice:close(serial, how)
  if self.waiting == serial then self.waiting, self.spoke = nil, false end
  if how == "timed" or how == "replaced" then return end
  for i, q in ipairs(self.queue) do
    if q.serial == serial then
      table.remove(self.queue, i)
      self:say("dropped", serial, q.speaker, how)
      break
    end
  end
  local line = self.lines[serial]
  if line then
    self.audio.stop(line.handle)
    self.lines[serial] = nil
    self:say("cut", serial, line.speaker, how)
    self:pump()   -- the speaker's next line need not wait for a line that was cut
  end
end

function Voice:stop_all()
  for serial, line in pairs(self.lines) do
    self.audio.stop(line.handle)
    self.lines[serial] = nil
  end
  self.queue = {}
  self.waiting, self.spoke = nil, false
end

-- The client says a sound is over (its sound_end event; how is "finished", "stopped", "taken" or "failed"). A
-- line of ours is forgotten, and its speaker's next line starts. True when the sound was a line held here: a cut
-- line was forgotten when it was cut, and other mods' sounds are not ours.
function Voice:ended(handle, how)
  for serial, line in pairs(self.lines) do
    if line.handle == handle then
      self.lines[serial] = nil
      self:say("ended", serial, line.speaker, how)
      self:pump()
      return true
    end
  end
  return false
end

-- True while any line still sounds or waits its turn.
function Voice:busy()
  return next(self.lines) ~= nil or #self.queue > 0
end

function Voice:set_volume(level)
  for _, line in pairs(self.lines) do self.audio.volume(line.handle, level) end
  for _, q in ipairs(self.queue) do q.volume = level end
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

-- The lines held, for the trace: each sounding line's serial, speaker, handle and whether the client says it plays.
function Voice:state()
  local out = {}
  for serial, line in pairs(self.lines) do
    out[#out + 1] = ("%s %s handle %s %s"):format(tostring(serial), tostring(line.speaker), tostring(line.handle),
      self.audio.playing(line.handle) and "playing" or "ended")
  end
  table.sort(out)
  return ("sounding [%s], %d waiting"):format(table.concat(out, "; "), #self.queue)
end

-- How many lines wait their turn.
function Voice:queued()
  return #self.queue
end

return Voice
