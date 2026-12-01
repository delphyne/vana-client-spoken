-- Test helpers.
local T = {}

local function show(v)
  if type(v) ~= "table" then return type(v) == "string" and ("%q"):format(v) or tostring(v) end
  local keys = {}
  for k in pairs(v) do keys[#keys + 1] = k end
  table.sort(keys, function(a, b) return tostring(a) < tostring(b) end)
  local parts = {}
  for _, k in ipairs(keys) do parts[#parts + 1] = tostring(k) .. " = " .. show(v[k]) end
  return "{ " .. table.concat(parts, ", ") .. " }"
end
T.show = show

-- Deep equality of plain values and tables.
function T.equal(got, want)
  if show(got) ~= show(want) then
    error(("got %s, want %s"):format(show(got), show(want)), 2)
  end
end

return T
