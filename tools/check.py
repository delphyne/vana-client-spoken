#!/usr/bin/env python3
"""Check mod.toml against the rules vana-client enforces (or silently works around) when it loads a mod.

- It parses as TOML.
- Every setting's type is one the client knows; an enum's default is one of its options.
- A setting with `values` has as many `options` (otherwise the client refuses the mod).
- An `int` or `number` row offers at most 201 values ((max - min) / step + 1); beyond that the client cuts the list,
  and a default outside what is left shows as the first value.
- A ranged default lies on the range and on a step.
- No command is named `lua` or `mods` (the client then does not load the mod).

    tools/check.py [mod.toml]        exit status 1 when anything is wrong
"""
import os
import sys

if sys.version_info < (3, 11):
    sys.exit(f"tools/check.py needs Python 3.11 or newer (tomllib); this is {sys.version.split()[0]}")
import tomllib

TYPES = {"bool", "int", "number", "enum", "string", "colour", "key"}
MAX_VALUES = 201


def check(path):
    with open(path, "rb") as f:
        manifest = tomllib.load(f)
    problems = []
    for key, s in manifest.get("settings", {}).items():
        kind = s.get("type", "")
        where = f"[settings.{key}]"
        if kind not in TYPES:
            problems.append(f"{where}: unknown type {kind!r}")
            continue
        if "values" in s:
            if len(s["values"]) != len(s.get("options", [])):
                problems.append(f"{where}: {len(s['values'])} values but {len(s.get('options', []))} options")
            if "default" in s and s["default"] not in s["values"]:
                problems.append(f"{where}: default {s['default']!r} is not one of its values")
            continue
        if kind == "enum":
            if s.get("default") not in s.get("options", []):
                problems.append(f"{where}: default {s.get('default')!r} is not one of its options")
        elif kind in ("int", "number"):
            lo, hi = s.get("min", 0), s.get("max", 100)
            step = s.get("step", 1 if kind == "int" else (hi - lo) / 20)
            count = int(round((hi - lo) / step)) + 1
            if count > MAX_VALUES:
                problems.append(f"{where}: {lo}..{hi} by {step} is {count} values, more than {MAX_VALUES}")
            d = s.get("default")
            if d is not None and not (lo <= d <= hi):
                problems.append(f"{where}: default {d} is outside {lo}..{hi}")
            elif d is not None and abs((d - lo) / step - round((d - lo) / step)) > 1e-9:
                problems.append(f"{where}: default {d} is not on a step of {step} from {lo}")
    for name in manifest.get("commands", {}):
        if name in ("lua", "mods"):
            problems.append(f"[commands.{name}]: {name!r} is the client's own command")
    return manifest, problems


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mod.toml")
    try:
        manifest, problems = check(path)
    except tomllib.TOMLDecodeError as e:
        sys.exit(f"{path}: not valid TOML: {e}")
    for p in problems:
        print(f"{path}: {p}", file=sys.stderr)
    if problems:
        sys.exit(1)
    print(f"{path}: {manifest.get('name', '?')} {manifest.get('version', '?')}, {len(manifest.get('settings', {}))} settings, {len(manifest.get('commands', {}))} commands ok")


if __name__ == "__main__":
    main()
