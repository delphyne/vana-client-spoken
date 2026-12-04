#!/usr/bin/env python3
"""A scene's lines as vana-client shows them: its own event code run headless, every menu path walked.

    .venv/bin/python -I tools/runner.py 249:50 [--params 0,0,0,0,0,0,0,1]     what one scene says, by text id

The decoder (tools/xievent.py) reads a scene's bytecode and says which lines it can reach; what a line then looks
like on screen it has to work out again in Python (tools/ffxitext.py), and three things it got wrong in one day:
a speaker another actor's thread renames, a wait code left in the text, an item name the scene sets from a
constant. `vana-client event-run <zone> <event> --json` (our branch cmd-expand-message) runs the event with the
client's own code and prints each message with its speaker's name as shown and its text as a mod's `message`
event has it, which is exactly a pack line's key. This module drives it and lays the result over the decoder's
rows (as_shown):

- A run follows one path, so a scene is run for each way it is started (the numbers the scripts pass it,
  storylines.params, and every combination of the values its bytecode tests, event_options), for a player of
  each sex, and for every answer to every menu it shows (walk): a run's answers are a prefix, the menu after
  them is answered each way in turn, and a path stops where it brings nothing new.
- A line the runs reached takes the runner's speaker and texts: the name shown when it was said, only the
  combinations of his/her the game says, item names and numbers filled in. A line they did not reach stays as
  the decoder has it and carries `unreached`.
- A line with a slot (an item, a number) is taken from the runner only when the value is known: the scene sets
  that number itself before the line (a constant moved into the parameter), or the scripts start the scene with
  one. Otherwise the server decides it at play time and the runner's text is wrong in that place.
- Such a line whose slots are items or key items is kept under its template instead, the text with `<item>` or
  `<key item>` where the name goes: the client's `message` event gives a mod the same template in play, so the
  pack has one file for the line, said with a stand-in word (ffxitext.STAND_INS), whatever the item. A line
  with a number in it, or a choice by one, has no template that holds and stays the decoder's (live-only).

The runner is vana-client, not retail: it is as right as the client's event code. It answers a mid-event question
to the server with nothing, so a scene that waits on one may take another path than in play. The client binary
is SPOKEN_CLIENT, else ../vana-client/target/release/vana-client, else its ci-test build; SPOKEN_RUNNER=0 leaves
the decoder alone. Runs are kept in data/runner/ and made again when the binary or the game's files change.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import ffxitext  # noqa: E402

CLIENT_REPO = HERE.parent.parent / "vana-client"
CANDIDATES = [CLIENT_REPO / "target/release/vana-client", CLIENT_REPO / "target/ci-test/vana-client"]
CACHE = HERE.parent / "data" / "runner"
PLAYER_NAME = "Zzplayer"          # a name no line holds; it becomes the <player> token
DEPTH, RUNS = 8, 150              # how many menus deep a path goes, and the runs one start of a scene may take
PARAM_BASE, PARAMS = 0x1002, 8
MOV = 0x03
STAND_IN_KINDS = {"item", "key_item"}   # the fills a pack line can stand in for (ffxitext.STAND_INS)


def binary():
    """The client to run, or None: SPOKEN_CLIENT, else the newest of the peer repo's builds that has --json."""
    named = os.environ.get("SPOKEN_CLIENT")
    found = [Path(named)] if named else sorted((p for p in CANDIDATES if p.exists()),
                                               key=lambda p: -p.stat().st_mtime)
    for path in found:
        if not path.exists():
            continue
        try:
            usage = subprocess.run([str(path), "event-run", "--help"], capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if "--json" in usage.stdout:
            return path
    return None


def squeeze(text, player=PLAYER_NAME):
    """A message's text as a pack keys it: the player's name the token, white space single."""
    return re.sub(r"[ \t\n\v\f\r]+", " ", text.replace(player, ffxitext.PLAYER)).strip(" \t\n\v\f\r")


class Runner:
    """`run(zone, event, params, choices, female)` gives a run's JSON objects; the default calls the binary."""

    def __init__(self, path=None, cache=CACHE, run=None, stamp=None):
        self.path, self.cache = path, Path(cache) if cache else None
        self.run = run or self.call
        self.stamp = stamp or (f"{path.stat().st_size}-{int(path.stat().st_mtime)}" if path else "test")
        self.runs = 0

    def call(self, zone, event, params, choices, female):
        cmd = [str(self.path), "event-run", str(zone), str(event), "--json", "--player", PLAYER_NAME]
        for p in params:
            cmd += ["--param", str(p)]
        for c in choices:
            cmd += ["--choice", str(c)]
        if female:
            cmd.append("--female")
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=180).stdout
        except subprocess.TimeoutExpired:
            return []
        return [json.loads(line) for line in out.splitlines() if line.startswith("{")]

    def walk(self, zone, event, params, female):
        """Every line one start of a scene says, over its menu paths: ({text id: [(speaker, text)]} in the
        order first said, {text id: [(speaker, template, the kinds filled in)]} for the lines with something
        filled in, whether every run finished, the runs made)."""
        said, templates, finished, runs = {}, {}, True, 0
        queue = [()]
        while queue and runs < RUNS:
            prefix = queue.pop(0)
            got = self.run(zone, event, params, prefix, female)
            runs += 1
            if not got or not got[-1].get("finished"):
                finished = False
            new, menus = False, []
            for m in got:
                if m.get("kind") == "message":
                    line = (squeeze(m.get("speaker") or ""), squeeze(m.get("text") or ""))
                    lines = said.setdefault(m["id"], [])
                    if line not in lines:
                        lines.append(line)
                        new = True
                    if m.get("template"):
                        kinds = sorted({f["kind"] for f in m.get("fills") or []})
                        shape = (line[0], squeeze(m["template"]), kinds)
                        if shape not in templates.setdefault(m["id"], []):
                            templates[m["id"]].append(shape)
                elif m.get("kind") == "choice":
                    menus.append(m)
            if len(menus) > len(prefix) and len(prefix) < DEPTH:
                menu = menus[len(prefix)]
                # a menu that comes round again (they loop until "never mind") is answered every way twice
                # at most along a path, unless the way here said something new
                seen = sum(1 for k in range(len(prefix)) if menus[k]["id"] == menu["id"])
                if new or seen < 2:
                    queue += [prefix + (index,) for index, _ in menu["options"]]
        self.runs += runs
        return said, templates, finished, runs

    def said(self, zone, event, param_sets, files_key=""):
        """{"lines": {text id: [[speaker, text]]}, "templates": {text id: [[speaker, template, kinds]]},
        "finished", "runs"} for a scene over every start in `param_sets` and a player of each sex; kept in the
        cache under what was asked and what answered."""
        param_sets = [tuple(p) for p in param_sets] or [()]
        key = hashlib.sha256(json.dumps([self.stamp, files_key, param_sets, DEPTH, RUNS, "templates"]).encode()).hexdigest()[:16]
        path = self.cache / str(zone) / f"{event}.json" if self.cache else None
        if path and path.exists():
            kept = json.loads(path.read_text(encoding="utf-8"))
            if kept.get("key") == key:
                return kept
        lines, templates, finished, runs = {}, {}, True, 0
        starts = [(params, female) for params in param_sets for female in (False, True)]
        with ThreadPoolExecutor(max_workers=min(8, len(starts))) as pool:
            for said, shapes, done, made in pool.map(lambda s: self.walk(zone, event, s[0], s[1]), starts):
                finished, runs = finished and done, runs + made
                for into, found in ((lines, said), (templates, shapes)):
                    for text_id, rows in found.items():
                        have = into.setdefault(str(text_id), [])
                        have += [list(row) for row in rows if list(row) not in have]
        out = {"key": key, "lines": lines, "templates": templates, "finished": finished, "runs": runs}
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        return out


# -- which of a line's slots are known -----------------------------------------------------------------------

def packed(args):
    """The index a grammar block's argument holds (vana-client's dat/dialog.rs: `0x?2` then three bytes)."""
    if len(args) >= 4 and not args[0] & 0x40 and args[0] & 0x3F == 2:
        return ((((args[2] & 0x7F) | (args[3] << 7)) << 7) | (args[1] & 0x7F)) & 0xFFFF
    return None


def needs(raw):
    """What a DAT entry's slots are filled from: the set of event numbers (0 is the first start parameter),
    or None when one of them is not an event number or cannot be read here (a work value, a string slot, a
    code this does not know). An empty set: nothing is filled in. As vana-client's dat/dialog.rs reads them:
    `0A n` and `0C n` take number n; a `01 len kind ...` block takes an item or key item from its literal
    (kinds 0x20-0x22, 0x30-0x32), from a number (0x23-0x25, 0x33-0x35, 0x36, 0x03, and 0x29's two) or from a
    work value (the rest); `7F 92 n` takes number n; the 7F codes of sex, capitals and waits take nothing."""
    out, i, n = set(), 0, len(raw)
    while i < n:
        c = raw[i]
        if c in (0x0A, 0x0C) and i + 1 < n:
            out.add(raw[i + 1])
            i += 2
        elif c == 0x01 and i + 1 < n:
            body = raw[i + 2:i + 2 + raw[i + 1]]
            i += 2 + raw[i + 1]
            if not body:
                continue
            kind, arg = body[0], packed(body[1:])
            if kind in (0x01, 0x02) or 0x20 <= kind <= 0x22 or 0x30 <= kind <= 0x32:
                continue
            if (0x23 <= kind <= 0x25 or 0x33 <= kind <= 0x35 or kind in (0x36, 0x03)) and arg is not None:
                out.add(arg)
            elif kind == 0x29 and arg is not None and packed(body[5:]) is not None:
                out |= {arg, packed(body[5:])}
            else:
                return None
        elif c == 0x7F and i + 1 < n:
            sub = raw[i + 1]
            if sub == 0x92 and i + 2 < n:
                out.add(raw[i + 2])
                i += 3
            elif sub in (0x85, 0x90, 0x91, 0x31, 0x32, 0x33, 0x37):
                i += 2
            elif sub in (0x34, 0x35, 0x36, 0x80):
                i += 3
            elif sub == 0x38:
                i += 4
            else:
                return None
        elif c in (0x10, 0x11, 0x12, 0x13, 0x16, 0x1A, 0x1C, 0x05, 0x0D, 0x0E, 0x18, 0x19, 0x1D) and i + 1 < n:
            return None                      # spells, abilities, work numbers, strings, the roster: not here
        else:
            i += 1
    return {a for a in out if a < PARAMS} if all(a < PARAMS for a in out) else None


def sets_itself(blocks, cs):
    """The start parameters (0 to 7) an event's own code gives a constant: `03 <0x1002+n> <immediate>` in an
    entry of the event, the block's first or the wildcard's. Mhaura's event 50 puts item 9083 in the second
    before the line that asks for mandragora dewdrops."""
    import xievent
    found = set()
    for block in blocks:
        code = block["code"]
        seen, work = set(), list(xievent.event_entries(block, cs))
        while work:
            pos = work.pop()
            if pos in seen or pos >= len(code):
                continue
            seen.add(pos)
            try:
                ins = xievent.decode(code, pos)
            except xievent.DecodeError:
                continue
            if ins.op == MOV and PARAM_BASE <= ins.u16(1) < PARAM_BASE + PARAMS and ins.u16(3) & 0x8000:
                found.add(ins.u16(1) - PARAM_BASE)
            for kind, arg in ins.flow():
                if kind == "next":
                    work.append(ins.end)
                elif kind in ("jump", "call"):
                    work.append(arg)
    return found


def sent(param_sets):
    """The parameters every start the scripts name gives a number other than 0."""
    rows = [p for p in param_sets if p]
    return {n for n in range(PARAMS) if rows and all(len(p) > n and p[n] for p in rows)}


def other_choices(raw):
    """Whether a DAT entry holds a choice the runs may not have tried every way: `0C n [a/b]` by a number, or a
    plural by one (`7F 86` / `7F 92`). The sexes (`7F 85` / `90` / `91`) are all tried."""
    return bool(re.search(rb"\x0c.\[|\x7f[\x86\x92]", raw, re.S))


# -- the runner's lines over the decoder's rows ----------------------------------------------------------------

def as_shown(rows, runner, client, params_of=None, log=None):
    """The decoder's rows with the runner's lines laid over them (the module's head says how), and a count:
    {"scenes", "runs", "shown", "unreached", "unfinished": [(zone, event)], "renamed", "filled"}. `params_of`
    is {(zone, event): [start parameters]} from the scripts. Rows from a shared event file are left alone:
    event-run reads a zone's own."""
    import event_options
    import xievent
    counts = {"scenes": 0, "runs": 0, "shown": 0, "unreached": 0, "unfinished": [], "renamed": 0, "filled": 0,
              "stand_in": 0}
    scenes, order = {}, []
    for row in rows:
        key = (row["zone"], row["event"])
        if key not in scenes:
            scenes[key] = []
            order.append(key)
        scenes[key].append(row)
    cache, results = {}, {}
    for zone, event in order:
        if any("file" in r for r in scenes[(zone, event)]):
            continue
        if zone not in cache:
            cache[zone] = (list(client.event_blocks(zone)), client.dialog_bytes(zone), client.npcs(zone))
        blocks = cache[zone][0]
        starts = list((params_of or {}).get((zone, event), []))
        try:
            found = event_options.scene(client, zone, event, {})
            starts += [tuple(o["params"]) for o in (found["options"] or []) if tuple(o["params"]) not in starts]
        except Exception:      # an event the option reader cannot walk still runs as the scripts start it
            pass
        res = runner.said(zone, event, starts or [()], files_key=str(len(cache[zone][1])))
        counts["scenes"] += 1
        counts["runs"] += res["runs"]
        if not res["finished"]:
            counts["unfinished"].append((zone, event))
        results[(zone, event)] = (res, sets_itself(blocks, event) | sent(starts))
    out = []
    for row in rows:
        key = (row["zone"], row["event"])
        text_id = row.get("text_id")
        if key not in results or row["kind"] == "menu" or text_id is None:
            out.append(row)
            continue
        res, known = results[key]
        said = res["lines"].get(str(text_id))
        if not said:
            out.append(dict(row, unreached=True))
            counts["unreached"] += 1
            continue
        raw = cache[row["zone"]][1][text_id]
        need = needs(raw) if row.get("live_only") else set()
        template = need is None or not need <= known
        if template:
            # a slot the server fills at play time: the line under its template when that holds, else the
            # decoder's row stands
            shapes = [] if need is None or other_choices(raw) else res.get("templates", {}).get(str(text_id)) or []
            said = [(speaker, text) for speaker, text, kinds in shapes
                    if set(kinds) & STAND_IN_KINDS and set(kinds) <= STAND_IN_KINDS | {"player"}]
            if not said or len(said) != len(shapes):
                out.append(row)
                continue
        listed = cache[row["zone"]][2].get(row.get("speaker_id"), "") if row.get("speaker_id") else ""
        by_speaker = {}
        for speaker, text in said:
            if text and text not in by_speaker.setdefault(speaker, []):
                by_speaker[speaker].append(text)
        for speaker, texts in by_speaker.items():
            if other_choices(raw) and not row.get("live_only"):
                texts = texts + [t for t in row.get("variants") or [] if t not in texts]
            shown = dict(row, speaker=speaker, variants=texts, live_only=[], shown=True)
            if template:
                shown["stand_in"] = True
                counts["stand_in"] += 1
            shown.pop("renamed_from", None)
            shown.pop("rename_doubt", None)
            if row["kind"] == "say" and speaker != listed and listed:
                shown["renamed_from"] = listed
                counts["renamed"] += 1
            if row.get("live_only") and not template:
                counts["filled"] += 1
            counts["shown"] += 1
            out.append(shown)
    if log:
        log(summary(counts))
    return out, counts


def summary(counts):
    return (f"runner: {counts['scenes']} scenes in {counts['runs']} runs; {counts['shown']} lines as shown "
            f"({counts['filled']} with a slot filled in, {counts.get('stand_in', 0)} under a template), "
            f"{counts['unreached']} not reached"
            + (f"; did not finish: {', '.join(f'{z}:{e}' for z, e in counts['unfinished'][:8])}"
               + ("..." if len(counts['unfinished']) > 8 else "") if counts["unfinished"] else ""))


_default = []


def default():
    """The runner the tools use, or None (no client that has --json, or SPOKEN_RUNNER=0), found once."""
    if not _default:
        path = None if os.environ.get("SPOKEN_RUNNER") == "0" else binary()
        _default.append(Runner(path) if path else None)
    return _default[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes", nargs="+", metavar="ZONE:EVENT")
    ap.add_argument("--params", action="append", default=[], help="start parameters, comma separated; repeatable")
    args = ap.parse_args(argv)
    path = binary()
    if not path:
        print("no vana-client with event-run --json (build the client's integration branch, or set SPOKEN_CLIENT)",
              file=sys.stderr)
        return 1
    runner = Runner(path, cache=None)
    for scene in args.scenes:
        zone, event = (int(n) for n in scene.split(":"))
        res = runner.said(zone, event, [tuple(int(n) for n in p.split(",")) for p in args.params])
        print(f"{scene}: {res['runs']} runs" + ("" if res["finished"] else "; a run did not finish"))
        for text_id, lines in sorted(res["lines"].items(), key=lambda kv: int(kv[0])):
            for speaker, text in lines:
                print(f"  {text_id:>6}  {speaker or '-'}: {text}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
