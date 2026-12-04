#!/usr/bin/env python3
"""What stands between a storyline and its pack, mission by mission.

    make readiness [MISSIONS=rov [CHAPTER=1] | SOURCE=quests/jeuno]
    .venv/bin/python -I tools/readiness.py missions/rov [--json]
    .venv/bin/python -I tools/readiness.py missions/rov:1          one chapter of it (tools/storylines.py)

A row a mission or quest, in story order (tools/storylines.py), with what a pack of it still lacks:

    scenes        how many it has, and how many of those the decoder could not read
    lines         the lines it voices; a line heard in two missions is the first one's
    no speaker    lines of dialogue nobody is named for (helper/cast_as.yaml names them); these stop a pack
    no voice      the voices its lines need that ElevenLabs has none of (the lock, helper/elevenlabs_voices.json),
                  each with the backends it is missing for in brackets. A speaker on a pool voice is shown as
                  that voice, with who needs it: `elvaan_m_elder-0 (Kamui) [elevenlabs, moss]`. The backends
                  looked at are `elevenlabs` (the lock) and `moss` (a reference clip in helper/voices/moss/refs/
                  on this machine: the clips are never committed). Kokoro and Piper use stock voices and lack none.
    kept / send   lines whose audio is already kept in masters/elevenlabs/, and the characters of the rest

Then the storyline's total, the voices still to make for each backend (MOSS's list also has the ones ElevenLabs
already has), and the scripts of its folder that have no scene at all (a mission with no cutscene,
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


BACKENDS = ("elevenlabs", "moss")   # the ones a voice has to be made for; Kokoro and Piper have stock voices


def table(entries, lines, requests, kept, blocked, undecoded, needs=None):
    """A row an entry: {"name", "scenes", "unread", "lines", "no_speaker", "no_voice", "voices", "kept",
    "characters"}. `requests` are the lines' in order (each names its voice and has its voice id, or None),
    `kept` says whether a request's audio is kept, `blocked` are the corpus's unattributed records, `undecoded`
    scenes not read. `needs(speaker)` gives (the voice the speaker is on: their pool voice, else their own name;
    whether MOSS has a clip for it); without it every speaker is on a voice of their own that MOSS has.
    `no_voice` names the speakers ElevenLabs has no voice for; `voices` is {voice: {"speakers", "missing"}} for
    each voice some backend lacks, `missing` being those backends in BACKENDS' order."""
    owner = owners(entries)
    needs = needs or (lambda speaker: (speaker, True))
    rows = [{"name": e["name"], "scenes": len(e["scenes"]), "unread": sum(s in undecoded for s in e["scenes"]),
             "lines": 0, "no_speaker": 0, "no_voice": [], "voices": {}, "kept": 0, "characters": 0} for e in entries]
    for line, request in zip(lines, requests):
        n = owner_of(line["sources"], owner)
        if n is None:
            continue
        row, voice = rows[n], request["items"][0]["voice"]
        row["lines"] += 1
        if not request["body"]["voice_id"] and voice not in row["no_voice"]:
            row["no_voice"].append(voice)
        on, clip = needs(voice)
        missing = [b for b, has in zip(BACKENDS, (bool(request["body"]["voice_id"]), clip)) if not has]
        if missing:
            entry = row["voices"].setdefault(on, {"speakers": [], "missing": missing})
            if voice != on and voice not in entry["speakers"]:
                entry["speakers"].append(voice)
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


def voice_label(voice, entry):
    """`elvaan_m_elder-0 (Kamui) [elevenlabs, moss]`: the voice, who is on it when it is a pool's, what lacks it."""
    who = f" ({', '.join(sorted(entry['speakers']))})" if entry["speakers"] else ""
    return f"{voice}{who} [{', '.join(entry['missing'])}]"


def to_make(rows):
    """{backend: {voice: its speakers}} over every row: what each backend still has to be given."""
    out = {b: {} for b in BACKENDS}
    for r in rows:
        for voice, entry in r["voices"].items():
            for b in entry["missing"]:
                out[b].setdefault(voice, set()).update(entry["speakers"])
    return out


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
            lacking = {v: e for v, e in r["voices"].items() if "elevenlabs" in e["missing"]}
            missing.append("no voice: " + ", ".join(voice_label(v, lacking[v]) for v in sorted(lacking)))
        if not r["lines"]:
            missing.append("nothing voiced in its scenes")
        elif r["kept"] < r["lines"] and not r["no_voice"]:
            missing.append("audio (make render)")
        log(f"{r['name']:{width}}  {r['scenes']:6}  {r['lines']:5}  {r['kept']:5}  {r['characters']:7,}  "
            + ("ready" if ready(r) else "; ".join(missing)))
    make = to_make(rows)
    log(f"{'total':{width}}  {sum(r['scenes'] for r in rows):6}  {sum(r['lines'] for r in rows):5}  "
        f"{sum(r['kept'] for r in rows):5}  {sum(r['characters'] for r in rows):7,}  "
        f"{sum(ready(r) for r in rows)} of {len(rows)} ready; {len(make['elevenlabs'])} voices with no ElevenLabs voice")
    for backend in BACKENDS:
        voices = make[backend]
        names = ", ".join(v + (f" ({', '.join(sorted(voices[v]))})" if voices[v] else "") for v in sorted(voices))
        log(f"voices to make for {backend}: {len(voices)}" + (f": {names}" if voices else ""))
    if sceneless:
        log("scripts with no scene at all: " + ", ".join(sceneless))


MOSS_REFS = HERE.parent / "helper" / "voices" / "moss" / "refs"


def voice_needs(pool, voices_path=None, refs=MOSS_REFS, shares=None):
    """What `table` asks of a speaker: (the voice they are on, whether MOSS has its clip). `pool` is
    elevenlabs_render.pool_of's: a speaker's pool voice, or None for one with a voice of their own. MOSS's name
    for the voice is helper/voices.json's (a pool voice's own name; `cait-sith` for Cait Sith; `iroha` for Volto
    Oscuro, who shares hers), and it has the voice when refs/<that name>.wav is on this machine."""
    import cast
    moss = json.loads(Path(voices_path or cast.VOICES).read_text(encoding="utf-8")).get("moss") or {}

    def needs(speaker):
        # a speaker who shares a character's own voice (Cait Sith Naoi: Cait Sith's) is on that voice
        on = pool(speaker) or (shares(speaker) if shares else None) or speaker
        clip = moss.get(speaker) or moss.get("" if on.startswith("narrator") else on) or on
        return on, (Path(refs) / f"{clip}.wav").exists()
    return needs


def scripts_without_scenes(lsb, source, entries):
    """The scripts of a LandSandBoat folder that no entry came from, by file name; of a chapter
    (`missions/rov:1`), those of its folder whose names start with the chapter (`1_09_...`)."""
    whole, chapter = storylines.split(source)
    kind, _, name = whole.partition("/")
    folder = Path(lsb) / "scripts" / kind / name
    if not folder.is_dir():
        return []
    have = {Path(e["file"]).name for e in entries}
    return sorted(p.stem for p in folder.glob("*.lua") if p.name not in have and p.stem != "helpers"
                  and (chapter is None or p.stem.split("_")[0] == chapter))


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
    rows = extraction.as_shown(client, lsb, source, rows)[0]
    lines, _, blocked = bp.corpus(rows, cast_as=bp.cast_as_table(cast_as),
                                  exclude=extraction.Exclude.load(exclude, moves=extraction.MOVES))
    masters = elevenlabs_masters.Masters(masters_root or elevenlabs_masters.ROOT)
    requests = er.requests_for(lines, er.pack_scripts(client, rows, lines),
                               er.cast_lock(er.load_lock(lock or er.LOCK)), masters,
                               lexicon=sh.Lexicon.load(lexicon_path, backend="elevenlabs"))
    made = table(entries, lines, requests, lambda r: masters.has("speech", r["body"]), blocked, set(undecoded),
                 voice_needs(er.pool_of(), shares=er.shares_of()))
    return made, scripts_without_scenes(lsb, source, entries)


def main(argv=None):
    import xievent
    here = HERE.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="missions/<folder> or quests/<area> (tools/storylines.py lists them); missions/rov:1 is a chapter")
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
