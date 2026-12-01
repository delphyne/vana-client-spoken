#!/usr/bin/env bash
# The globals the mod's Lua reads or writes must be vana-client's API or Lua's standard library. Anything else is a
# slip: usually a local used above the line that declares it, which Lua then reads as an undefined global (nil).
# lib/ must stay free of the client's API (test/ runs it under plain Lua), so it is held to Lua's own names.
#
#   tools/check-globals.sh [luac]
set -euo pipefail
LUAC="${1:-luac}"
cd "$(dirname "$0")/.."
LUA_STD=" math string table pcall ipairs pairs tonumber tostring type select error next require setmetatable
 getmetatable rawget rawset rawequal rawlen assert utf8 coroutine print os "
CLIENT_API=" hud settings game storage chat clock ui input events binds res packets commands client timer mods log
 audio json fs net actions filters sleep sleep_frames wait_until mod ipc draw render text timers devices lobby "
squeeze() { echo " $(echo $1) "; }
bad=0
check() { # file allowed-names
  local file=$1 allowed
  allowed=$(squeeze "$2")
  for name in $("$LUAC" -l -l -p "$file" | grep -E '(GET|SET)TABUP.*_ENV "' | grep -o '_ENV "[A-Za-z_][A-Za-z_0-9]*"' \
                | sed 's/_ENV "\(.*\)"/\1/' | sort -u); do
    case "$allowed" in
      *" $name "*) ;;
      *) echo "$file: global '$name' is not allowed here: a local used before it is declared?" >&2; bad=1 ;;
    esac
  done
}
check init.lua "$LUA_STD $CLIENT_API"
for f in lib/*.lua; do check "$f" "$LUA_STD"; done
[ "$bad" = 0 ] && echo "globals ok"
exit "$bad"
