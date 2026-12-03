#!/usr/bin/env python3
"""What stands between a storyline and its pack, mission by mission.

    make readiness [MISSIONS=rov | SOURCE=quests/jeuno]
    .venv/bin/python -I tools/readiness.py missions/rov [--json]

A row a mission or quest, in story order (tools/storylines.py), with what a pack of it still lacks:

    scenes        how many it has, and how many of those the decoder could not read
    lines         the lines it voices; a line heard in two missions is the first one's
    no speaker    lines of dialogue nobody is named for (helper/cast_as.yaml names them); these stop a pack
    no voice      its speakers with no ElevenLabs voice in the lock (helper/elevenlabs_voices.json)
    kept / send   lines whose audio is already kept in masters/elevenlabs/, and the characters of the rest

Then the storyline's total, and the scripts of its folder that have no scene at all (a mission with no cutscene,
or one the scripts' reader cannot follow). Reads the game's files, the lock and the masters; asks the service
nothing, so it is free and says nothing of the account's allowance (make render does).
"""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import storylines  # noqa: E402


def owners(entries):
    """{(zone, event): the number of the first entry it is a scene of}."""
    out = {}
    for n, e in enumerate(entries):
        for scene in e["scenes"]:
            out.setdefault(scene, n)
    return out


def owner_of(sources, owner):
    """The first entry, in story order, any of a line's sources is a scene of; None when none is."""
    found = [owner[(s["zone"], s["event"])] for s in sources if (s["zone"], s["event"]) in owner]
    return min(found) if found else None


def table(entries, lines, requests, kept, blocked, undecoded):
    """A row an entry: {"name", "scenes", "unread", "lines", "no_speaker", "no_voice", "kept", "characters"}.
    `requests` are the lines' in order (each names its voice and has its voice id, or None), `kept` says whether
    a request's audio is kept, `blocked` are the corpus's unattributed records, `undecoded` scenes not read."""
    owner = owners(entries)
    rows = [{"name": e["name"], "scenes": len(e["scenes"]), "unread": sum(s in undecoded for s in e["scenes"]),
             "lines": 0, "no_speaker": 0, "no_voice": [], "kept": 0, "characters": 0} for e in entries]
    for line, request in zip(lines, requests):
        n = owner_of(line["sources"], owner)
        if n is None:
            continue
        row, voice = rows[n], request["items"][0]["voice"]
        row["lines"] += 1
        if not request["body"]["voice_id"] and voice not in row["no_voice"]:
            row["no_voice"].append(voice)
        if request["body"]["voice_id"] and kept(request):
            row["kept"] += 1
        else:
            row["characters"] += request["characters"]
    for record in blocked:
        n = owner_of(record["sources"], owner)
        if n is not None:
            rows[n]["no_speaker"] += 1
    return rows


def ready(row):
    return row["lines"] > 0 and row["kept"] == row["lines"] and not row["no_speaker"] and not row["unread"]


def report(source, rows, sceneless, log=print):
    width = max([len(r["name"]) for r in rows] + [20])
    log(f"{source}: {len(rows)} missions or quests with scenes")
    log(f"{'':{width}}  scenes  lines   kept  to send  what is missing")
    for r in rows:
        missing = []
        if r["unread"]:
            missing.append(f"{r['unread']} scenes not read")
        if r["no_speaker"]:
            missing.append(f"{r['no_speaker']} lines with no speaker")
        if r["no_voice"]:
            missing.append("no voice: " + ", ".join(sorted(r["no_voice"])))
        if not r["lines"]:
            missing.append("nothing voiced in its scenes")
        elif r["kept"] < r["lines"] and not r["no_voice"]:
            missing.append("audio (make render)")
        log(f"{r['name']:{width}}  {r['scenes']:6}  {r['lines']:5}  {r['kept']:5}  {r['characters']:7,}  "
            + ("ready" if ready(r) else "; ".join(missing)))
    voices = sorted({v for r in rows for v in r["no_voice"]})
    log(f"{'total':{width}}  {sum(r['scenes'] for r in rows):6}  {sum(r['lines'] for r in rows):5}  "
        f"{sum(r['kept'] for r in rows):5}  {sum(r['characters'] for r in rows):7,}  "
        f"{sum(ready(r) for r in rows)} of {len(rows)} ready; {len(voices)} speakers with no voice")
    if sceneless:
        log("scripts with no scene at all: " + ", ".join(sceneless))


def scripts_without_scenes(lsb, source, entries):
    """The scripts of a LandSandBoat folder that no entry came from, by file name."""
    kind, _, name = source.partition("/")
    folder = Path(lsb) / "scripts" / kind / name
    if not folder.is_dir():
        return []
    have = {Path(e["file"]).name for e in entries}
    return sorted(p.stem for p in folder.glob("*.lua") if p.name not in have and p.stem != "helpers")


def gather(source, lsb, game, masters_root, lock, lexicon_path, cast_as, exclude):
    import build_pack as bp
    import corpus as extraction
    import elevenlabs_masters
    import elevenlabs_render as er
    import spoken_helper as sh
    import xidat
    client = xidat.Client(game or xidat.CLIENT_DEFAULT)
    entries = storylines.entries(lsb, source)
    undecoded = []
    rows = list(extraction.decoded(client, storylines.scenes(lsb, source), undecoded,
                                   storylines.tables(lsb, source)))
    lines, _, blocked = bp.corpus(rows, cast_as=bp.cast_as_table(cast_as),
                                  exclude=extraction.Exclude.load(exclude, moves=extraction.MOVES))
    masters = elevenlabs_masters.Masters(masters_root or elevenlabs_masters.ROOT)
    requests = er.requests_for(lines, er.pack_scripts(client, rows, lines),
                               er.cast_lock(er.load_lock(lock or er.LOCK)), masters,
                               lexicon=sh.Lexicon.load(lexicon_path, backend="elevenlabs"))
    made = table(entries, lines, requests, lambda r: masters.has("speech", r["body"]), blocked, set(undecoded))
    return made, scripts_without_scenes(lsb, source, entries)


def main(argv=None):
    import xievent
    here = HERE.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="missions/<folder> or quests/<area> (tools/storylines.py lists them)")
    ap.add_argument("--lsb", default=str(xievent.LSB_DEFAULT))
    ap.add_argument("--client", default=None, help="the game's install, for its DATs")
    ap.add_argument("--masters", default=None)
    ap.add_argument("--lock", default=None)
    ap.add_argument("--lexicon", default=str(here / "helper/lexicon.yaml"))
    ap.add_argument("--cast-as", default=str(here / "helper/cast_as.yaml"))
    ap.add_argument("--exclude", default=str(here / "helper/exclude.yaml"))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        rows, sceneless = gather(args.source, args.lsb, args.client, args.masters, args.lock, args.lexicon,
                                 args.cast_as, args.exclude)
    except (FileNotFoundError, ValueError) as e:
        print(e, file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({"source": args.source, "entries": rows, "no_scenes": sceneless}, ensure_ascii=False, indent=1))
    else:
        report(args.source, rows, sceneless)
    return 0


if __name__ == "__main__":
    sys.exit(main())
