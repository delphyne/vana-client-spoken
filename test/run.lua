-- The tests: every test/test_*.lua, under plain Lua (5.4, as the client; 5.5 also runs them), from the repo root.
--
--   lua test/run.lua            all of them
--   lua test/run.lua args       test/test_args.lua alone
--
-- Each test file returns { ["what it checks"] = function() ... end }; a test fails by raising an error (assert,
-- or the helpers in test/t.lua). require() finds lib/ as the client does: names from the mod's top folder.
package.path = "./?.lua;./?/init.lua;" .. package.path

local only = arg[1]
local files = {}
if only then
  files[1] = "test/test_" .. only .. ".lua"
else
  local p = io.popen('ls test/test_*.lua 2>/dev/null')
  for f in p:lines() do files[#files + 1] = f end
  p:close()
end

local passed, failed = 0, 0
for _, file in ipairs(files) do
  local suite = dofile(file)
  local names = {}
  for name in pairs(suite) do names[#names + 1] = name end
  table.sort(names)
  for _, name in ipairs(names) do
    local ok, err = pcall(suite[name])
    if ok then
      passed = passed + 1
    else
      failed = failed + 1
      io.stderr:write(("FAIL %s: %s\n  %s\n"):format(file, name, tostring(err)))
    end
  end
end
print(("%d passed, %d failed"):format(passed, failed))
os.exit(failed == 0 and #files > 0)
