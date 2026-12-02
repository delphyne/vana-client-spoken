#!/usr/bin/env python3
"""Switch Spoken on in a vana-client profile and grant it the permissions mod.toml asks for.

What the client's Mods page does by hand: an entry {"name": "spoken", "enabled": true} in the profile's config.json
`mods` list, and the permissions in mod-data/grants.json beside it.

    tools/enable.py                      the player's own profile
    tools/enable.py --profile cutscenes  the cutscene player's profile (~/.cache/vana-cutscenes/client)
    tools/enable.py --config PATH        any profile, by its config.json

The client writes its config.json when it closes, so a change made to the config of a client that is running is
lost. With a vana-client running, this stops unless told which is the case: --other-profile (the client that runs
uses another profile: go ahead) or --grants-only (write only the grants, which the client does not write back).
Standard library only (3.11 or newer, for tomllib).
"""
import argparse
import json
import os
import subprocess
import sys
import tomllib

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def data_dir():
    if sys.platform == "darwin":
        return os.path.expanduser("~/Library/Application Support/vana-client")
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), "vana-client")


def own_config():
    if sys.platform == "darwin":
        return os.path.join(data_dir(), "config.json")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), "vana-client", "config.json")


def profile_paths(args):
    """(config.json, grants.json) of the profile asked for."""
    if args.config:
        config = os.path.abspath(args.config)
        return config, os.path.join(os.path.dirname(config), "mod-data", "grants.json")
    if args.profile == "cutscenes":
        base = os.path.expanduser("~/.cache/vana-cutscenes/client")
        return os.path.join(base, "config.json"), os.path.join(base, "mod-data", "grants.json")
    return own_config(), os.path.join(data_dir(), "mod-data", "grants.json")


def running():
    return subprocess.run(["pgrep", "-x", "vana-client"], capture_output=True).returncode == 0


def write_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def enable(config_path, mod):
    """True when the config was changed."""
    with open(config_path, encoding="utf-8") as f:
        config = json.load(f)
    mods = config.setdefault("mods", [])
    entry = next((m for m in mods if m.get("name") == mod), None)
    if entry and entry.get("enabled"):
        return False
    if entry:
        entry["enabled"] = True
    else:
        mods.append({"name": mod, "enabled": True})
    write_json(config_path, config)
    return True


def grant(grants_path, mod, permissions):
    """The permissions newly granted."""
    grants = {}
    if os.path.isfile(grants_path):
        with open(grants_path, encoding="utf-8") as f:
            grants = json.load(f)
    held = grants.get(mod) or []
    new = [p for p in permissions if p not in held]
    if new:
        grants[mod] = held + new
        os.makedirs(os.path.dirname(grants_path), exist_ok=True)
        write_json(grants_path, grants)
    return new


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--profile", choices=["own", "cutscenes"], default="own")
    ap.add_argument("--config", help="a profile's config.json, in place of --profile")
    ap.add_argument("--mod", default="spoken", help="the mod's id (its folder's name in the client's mods folder)")
    ap.add_argument("--other-profile", action="store_true", help="the vana-client that is running uses another profile")
    ap.add_argument("--grants-only", action="store_true", help="write only the grants")
    args = ap.parse_args(argv)

    with open(os.path.join(HERE, "mod.toml"), "rb") as f:
        permissions = tomllib.load(f).get("permissions", [])
    config, grants = profile_paths(args)
    if not os.path.isfile(config):
        sys.exit(f"no config at {config}: start that profile once first")
    if running() and not (args.other_profile or args.grants_only):
        sys.exit("a vana-client is running, and it writes its config.json when it closes: close it first, or pass "
                 "--other-profile if it runs on another profile, or --grants-only")

    new = grant(grants, args.mod, permissions)
    print(f"{grants}: {args.mod} " + (f"granted {', '.join(new)}" if new else "already holds " + (", ".join(permissions) or "nothing")))
    if args.grants_only:
        print(f"{config}: not touched (--grants-only); switch {args.mod} on once the client is closed")
        return 0
    changed = enable(config, args.mod)
    print(f"{config}: {args.mod} " + ("switched on" if changed else "is already on"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
