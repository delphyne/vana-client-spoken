#!/usr/bin/env python3
"""ElevenLabs for packs: every line asked for with the script around it, and nothing asked for twice
(docs/ElevenLabs-Handoff.md).

    make render [SCENE=261:34 | MISSIONS=rov [CHAPTER=1] | SOURCE=quests/jeuno] [SPEAKER=Name] [BUDGET=20000] [GO=1]
                    what the slice needs, what is already kept, and what the rest would cost; GO=1 sends it.
                    CHAPTER is one chapter of the storyline (the source missions/rov:1, tools/storylines.py)
    make pack VERSION=0.1 BACKEND=elevenlabs ...
                    the pack from what is kept (tools/build_pack.py): no request is made, so it cannot spend,
                    and it refuses while any line is missing

A line is one request: POST /v1/text-to-speech/<voice> with the text, the model, a seed made from the line, and
`previous_text` / `next_text`, the script before and after it. The model reads the context for how to say the
line and speaks only the line; the context is not billed (measured 2026-12-02: the same charge with and
without). The script is the scene as a player can hear it (tools/scene_script.py): it stops where the scene
forks, each branch starts with the line before the fork and, after a menu, the player's answer, and a new
script starts where the branches rejoin.

The reply is kept in masters/elevenlabs/ under a digest of the request (tools/elevenlabs_masters.py), so what
decides whether a line is paid for again is the line itself: the voice's id, the model, the output format,
the seed, and the text (after the player's word, the tag table and the lexicon). Change any of those for a
line and that line is a new request. The context (the plain text of its neighbours, CONTEXT_CHARS each side)
is sent with a new line and is part of what its reply is kept under, but a change to it alone does not send a
kept line again: the line keeps the take it has, asked for as it was then (the user, 2026-12-04: "we only
re-render when there is a change", after naming a "???" speaker would have re-sent the ten lines around it).
These rules keep a line from being paid for twice by accident:

- A line heard in several scenes has a context in each. It takes the first whose request is already kept,
  else its first scene's: adding a scene to a pack never re-renders a line.
- Voice ids come from helper/elevenlabs_voices.json, the lock, not from the account as it is today. A voice
  new to the `ffxi` collection is added to the lock; one whose id has changed (it was made again) is reported
  and left as locked until RELOCK=1, since its lines would all be new requests.
- A speaker with no voice of their own name in the lock takes their pool voice's (helper/voices.json's moss
  section, else the census: hume_m_adult-0), when the collection has a voice of that name. Moving a speaker
  to another voice of their pool (make cast-scenes) is then a new voice id for every line of theirs;
  helper/cast_voices.yaml keeps a speaker where they are, and a pooled speaker this sends lines for is
  added to it (hold_sent), so nobody rendered is moved afterwards.

The same request sent twice does not return the same audio (seen 2026-12-02: equal lengths, different
samples), so a kept reply is the only copy of that take.
"""

import argparse
import hashlib
import json
import re
import sys
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import elevenlabs as el  # noqa: E402
import elevenlabs_masters  # noqa: E402
import ffxitext  # noqa: E402

LOCK = HERE.parent / "helper" / "elevenlabs_voices.json"

MODEL = "eleven_v4"
FORMAT = "pcm_48000"        # raw 16-bit mono: lossless, and a dialogue can be cut by sample
CONTEXT_CHARS = 500         # of script each side of a line; the docs give no limit
NARRATOR = "narrator-0"     # the voice's name for a line with no speaker, and for the player's answers
PLAYER_WORD = "adventurer"
PLAYER = "<player>"

# Stage directions as the audio tags they are sent as; one not here is dropped. A start: the full table is
# still to be decided by ear (docs/ElevenLabs-Handoff.md, "Stage directions").
TAGS = {"gurgle": "[gurgles]", "sigh": "[sighs]", "gasp": "[gasps]", "sob": "[sobs]", "sniffle": "[sniffles]",
        "cough": "[coughs]", "laugh": "[laughs]", "chuckle": "[chuckles]", "groan": "[groans]", "yawn": "[yawns]"}
DIRECTION = re.compile(r"<(?!player>)([A-Za-z][A-Za-z ,'\-]{0,39})>")
IPA_BLOCK = re.compile(r"\[\[(.+?)\]\]")




def tidy(text):
    text = text.replace("♪", "")   # a sing-song mark the game draws; nothing to say
    text = re.sub(r"\s+([,.!?;:…])", r"\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def spoken(text, lexicon=None, player_word=PLAYER_WORD, tags=TAGS):
    """What is sent for a line: the player's slot filled, each stage direction as its audio tag or dropped,
    and the lexicon's pronunciations as /ipa/ (stress marks kept: taking them out was for MOSS)."""
    text = ffxitext.stand_in(text, player_word)
    text = tidy(DIRECTION.sub(lambda m: " " + tags.get(m.group(1).strip().lower(), "") + " ", text))
    if lexicon is not None:
        text = IPA_BLOCK.sub(lambda m: "/" + m.group(1) + "/", lexicon.apply(text, phonemes=True))
    return text


def plain(text, player_word=PLAYER_WORD):
    """A line as script for another line's context: nothing in it is spoken, so no tags and no IPA."""
    return tidy(DIRECTION.sub(" ", ffxitext.stand_in(text, player_word)))


def voice_name(line):
    return line.get("as") or line["speaker"] or NARRATOR


def whole_script(lines):
    """The lines as one script, for a scene with no forks (or when they are not known)."""
    return [[{"role": "line", "line": n, "of": n, "speaker": line["speaker"], "text": line["text"]}
             for n, line in enumerate(lines)]]


def item_voice(item, lines):
    return voice_name(lines[item["of"]]) if item.get("of") is not None else NARRATOR


def seed_of(*parts):
    return int(hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()[:8], 16)


def context_of(script, at, step, chars, same, lines):
    """The script before (step -1) or after (step 1) the item at `at`: whole items, nearest first, up to `chars`
    characters; with `same`, only until someone else speaks."""
    taken, used, j = [], 0, at + step
    while 0 <= j < len(script):
        if same and item_voice(script[j], lines) != item_voice(script[at], lines):
            break
        text = plain(script[j]["text"])
        if text:
            if used + len(text) > chars:
                break
            taken.append(text)
            used += len(text) + 1
        j += step
    return " ".join(taken[::-1] if step < 0 else taken)


def pool_name(voice_ids, name):
    """The pool voice a speaker is on when no voice is named as they are (locked or not), else None."""
    if name in voice_ids or not hasattr(voice_ids, "pools"):
        return None
    return voice_ids.pools(name) or None


def line_request(script, at, lines, voice_ids, lexicon=None, model=MODEL, context_chars=CONTEXT_CHARS, same=False,
                 player_word=PLAYER_WORD, output_format=FORMAT):
    """The request for the line at `at` of a script: what tools/elevenlabs_compare.py's context way sends, so
    what that paid for is found again."""
    n = script[at]["line"]
    line = lines[n]
    text = spoken(line["text"], lexicon, player_word)
    item = {"role": "line", "line": n, "voice": voice_name(line), "text": line["text"]}
    pool = pool_name(voice_ids, voice_name(line))
    if pool:
        item["pool"] = pool
    return {"lines": [n], "call": "speech", "characters": len(text),
            "items": [item],
            "body": {"voice_id": voice_ids.get(voice_name(line)), "text": text, "model": model,
                     "output_format": output_format, "seed": seed_of(line["speaker"], line["text"]),
                     "previous_text": context_of(script, at, -1, context_chars, same, lines),
                     "next_text": context_of(script, at, 1, context_chars, same, lines)}}


def pack_scripts(client, rows, lines):
    """Every scene's scripts, scene after scene in the order the rows name them. A line heard in several
    scenes is a "line" in each, so each gives it a context to choose from."""
    import scene_script
    scenes, blocks, out = {}, {}, []
    import xievent
    for row in rows:
        scenes.setdefault((xievent.file_of(row), row["zone"], row["event"]), []).append(row)
    for (file, zone, event), scene_rows in scenes.items():   # a scene started from a shared file is read there
        if file not in blocks:
            blocks[file] = list(client.event_blocks(file))
        out += scene_script.scripts(scene_rows, lines, blocks[file], event, zone)
    return out


def requests_for(lines, scripts, voice_ids, masters=None, **settings):
    """One request a line, in the lines' order: of the contexts its scenes give it, the first whose reply is
    already kept, else the first. A line whose reply is kept under none of them, but under another context
    (the lines around it have changed since: a neighbour was given a speaker, a scene was split another way),
    is asked for as it was then, so it is found and not sent again: only a change to what is heard (the
    voice, the text sent, the model, the format) makes it a new request. The seed is made from the name a line
    is shown under, so a line the decoder renames keeps its take too."""
    chosen = [None] * len(lines)
    for script in scripts:
        for at, item in enumerate(script):
            if item["role"] != "line" or (chosen[item["line"]] and chosen[item["line"]][1]):
                continue
            request = line_request(script, at, lines, voice_ids, **settings)
            kept = bool(masters and masters.has("speech", request["body"]))
            if chosen[item["line"]] is None or kept:
                chosen[item["line"]] = (request, kept)
    for n, line in enumerate(lines):          # a line no scene's script holds is said alone
        if chosen[n] is None:
            chosen[n] = (line_request(whole_script([line])[0], 0, [line], voice_ids, **settings), False)
            chosen[n][0]["lines"], chosen[n][0]["items"][0]["line"] = [n], n
    out = []
    for request, kept in chosen:
        was = masters.kept_as("speech", request["body"]) if masters and not kept and request["body"]["voice_id"] else None
        if was:   # the take it has, with the context (and the seed) that was paid for
            request["body"] = {**request["body"], "seed": was.get("seed"),
                               "previous_text": was.get("previous_text", ""), "next_text": was.get("next_text", "")}
            request["context"] = "as kept"
        out.append(request)
    return out


# -- the lock: which voice a name means --------------------------------------------------------------------

def load_lock(path=LOCK):
    path = Path(path)
    return dict(json.loads(path.read_text(encoding="utf-8")).get("voices") or {}) if path.exists() else {}


def relock(locked, account, relock_all=False):
    """(voices, added, changed, gone): the lock after reading the account. A name new to the collection is
    added; a locked name whose id differs keeps the locked id unless `relock_all`; a locked name the
    collection no longer has stays locked (its kept lines are still its lines) and is reported."""
    voices = dict(locked)
    added = sorted(n for n in account if n not in locked)
    changed = sorted(n for n in account if n in locked and account[n] != locked[n])
    gone = sorted(n for n in locked if n not in account)
    for name in added + (changed if relock_all else []):
        voices[name] = account[name]
    return voices, added, changed, gone


class Voices(dict):
    """The lock as a line asks it: `get(speaker)` is the id of the voice named as the speaker, else of the
    character whose voice the speaker shares (`shares`: Cait Sith Naoi -> Cait Sith), else of the speaker's
    pool voice (`pools`: speaker -> pool voice name). `key(speaker)` is the name it was found under."""

    def __init__(self, locked, pools=None, shares=None):
        super().__init__(locked)
        self.pools = pools or (lambda name: None)
        self.shares = shares or (lambda name: None)

    def key(self, name):
        if name in self:
            return name
        owner = self.shares(name) if name else None
        if owner in self:
            return owner
        pool = self.pools(name) if name else None
        return pool if pool in self else None

    def get(self, name, default=None):
        key = self.key(name)
        return self[key] if key else default


def pool_of(voices_path=None, census_path=None):
    """speaker -> the pool voice cast.py gives them: helper/voices.json's moss section, else the census's
    race. (Someone with a design of their own is named there as that design, which is no pool voice.)"""
    import cast
    import casting
    here = Path(cast.__file__).resolve().parent
    cast_voices = json.loads(Path(voices_path or cast.VOICES).read_text(encoding="utf-8")).get("moss") or {}
    census_path = Path(census_path or here / "census.json")
    census = json.loads(census_path.read_text(encoding="utf-8")) if census_path.exists() else {}

    def pools(name):
        voice = (cast_voices.get(name) if name != "default" else None) or casting.census_voice(census, name, "moss")
        group, _, index = (voice or "").rpartition("-")
        return voice if group in casting.POOLS and index.isdigit() else None
    return pools


def shares_of(designs=None):
    """speaker -> the character whose own voice they speak with, when it is not theirs by name: a design's
    `also` in helper/voice_designs.yaml (Cait Sith Naoi and the other Cait Siths share Cait Sith's; Iroha Red
    Iroha's). The game shows the numbered Cait Siths by their own names, and ElevenLabs has one voice, named
    as the character. None for a speaker with no design, or whose design is their own."""
    if designs is None:
        import designs as designs_module
        designs = designs_module.load_default()
    by_design = {}
    for name, voice in designs.speakers.items():
        by_design.setdefault(voice, []).append(name)
    owner = {voice: names[0] for voice, names in by_design.items()}   # the design's own name is listed first

    def shares(name):
        first = owner.get(designs.voice_for_speaker(name))
        return first if first and first != name else None
    return shares


def cast_lock(locked, pools=None, shares=None):
    """The lock with the shared and the pool voices behind it: what requests_for is given."""
    return Voices(locked, pools or pool_of(), shares or shares_of())


def write_lock(voices, path=LOCK):
    Path(path).write_text(json.dumps({"collection": el.COLLECTION, "voices": dict(sorted(voices.items()))},
                                     indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def collection_voices(client):
    """Voice name -> id for the voices filed in our collection (a read; nothing is billed)."""
    ours = el.our_voices(client.voices(), client.collections())
    if ours is None:
        raise el.ApiError("no collection", f"the account has no voice collection titled {el.COLLECTION!r}")
    return {v.get("name") or "": v["voice_id"] for v in ours}


# -- a slice: what is kept, what is not, and sending the rest --------------------------------------------

def coverage(requests, masters, speakers=None):
    """Per voice: {"lines", "kept", "characters" (still to send), "voice_id"}; `speakers` limits it to those
    voice names. Then the requests still to send, in order."""
    table, todo = {}, []
    for request in requests:
        name = request["items"][0]["voice"]
        if speakers and name not in speakers:
            continue
        row = table.setdefault(name, {"lines": 0, "kept": 0, "characters": 0, "voice_id": request["body"]["voice_id"]})
        if request["items"][0].get("pool"):
            row["pool"] = request["items"][0]["pool"]
        row["lines"] += 1
        if row["voice_id"] and masters.has("speech", request["body"]):
            row["kept"] += 1
        else:
            row["characters"] += request["characters"]
            todo.append(request)
    return table, todo


def report(table, log=print):
    for name, row in sorted(table.items(), key=lambda kv: (-kv[1]["lines"], kv[0])):
        log(f"  {name:24} {row['lines']:5} lines, {row['kept']:5} kept, {row['lines'] - row['kept']:5} to send "
            f"({row['characters']:,} characters)  {row['voice_id'] or 'NO VOICE LOCKED'}"
            + (f"  ({row['pool']})" if row.get("pool") else ""))
    lines, kept = sum(r["lines"] for r in table.values()), sum(r["kept"] for r in table.values())
    characters = sum(r["characters"] for r in table.values())
    log(f"{lines} lines: {kept} kept, {lines - kept} to send, {characters:,} characters")
    return characters


def stops(table, characters, budget=0, allowance=None):
    """Why nothing may be sent: a voice not locked, or more characters than the budget or the month has left.
    (Characters, not credits: a model that bills less than one a character only leaves room to spare.)"""
    out = [f"no voice in the {el.COLLECTION} collection named {name}"
           + (f" or {row['pool']} (their pool voice)" if row.get("pool") else "")
           for name, row in sorted(table.items()) if not row["voice_id"]]
    if budget and characters > budget:
        out.append(f"{characters:,} characters is over the budget of {budget:,}")
    if allowance is not None and characters > allowance:
        out.append(f"{characters:,} characters is over the {allowance:,} the account has left this month")
    return out


def send(client, todo, masters, log=print):
    """Send each request and keep its reply as it arrives, so a run that stops loses nothing it paid for.
    Returns (sent, the error that stopped it or None)."""
    for n, request in enumerate(todo, 1):
        try:
            headers, audio = client.speech(**request["body"])
        except el.ApiError as e:
            return n - 1, e
        masters.store("speech", request["body"], audio, headers, {
            "way": "pack", "voice": request["items"][0]["voice"], "characters": request["characters"],
            "line": request["items"][0]["text"][:80]})
        if n % 25 == 0 or n == len(todo):
            log(f"  {n}/{len(todo)} sent")
    return len(todo), None


def hold_sent(requests, path=None):
    """Keep each pooled speaker of the requests just sent on the pool voice they were sent on: a line in
    helper/cast_voices.yaml (cast.hold), unless they have one. Returns the names added."""
    import cast
    voices = {r["items"][0]["voice"]: r["items"][0]["pool"] for r in requests
              if r["items"][0].get("pool") and r["items"][0]["voice"]}
    return cast.hold(voices, path or cast.FIXED)


# -- the pack builder's side: audio from what is kept, never from the service ----------------------------

class Kept:
    """What tools/build_pack.py needs of an engine, answered from the masters: where a line's WAV goes in
    the cache, and how to make it. Built from the lock, so it reads nothing from the account."""
    name = "elevenlabs"

    def __init__(self, lines, scripts, masters, cache_dir, voice_ids, **settings):
        self.masters, self.cache, self.voice_ids, self.settings = masters, Path(cache_dir), voice_ids, settings
        self.requests = requests_for(lines, scripts, voice_ids, masters, **settings)
        self.by_key = {(line["speaker"], line["text"]): r for line, r in zip(lines, self.requests)}
        self.by_wav = {}

    def missing(self):
        return [r for r in self.requests
                if not r["body"]["voice_id"] or not self.masters.has("speech", r["body"])]

    def spoken_for(self, line):
        return self.by_key[(line["speaker"], line["text"])]["body"]["text"]

    def wav_for(self, row):
        body = self.by_key[(row["speaker"], row["text"])]["body"]
        wav = self.cache / "elevenlabs" / f"{elevenlabs_masters.digest('speech', body)}.wav"
        self.by_wav[wav] = body
        return wav

    def synthesise(self, spoken_text, voice, wav):
        body = self.by_wav[Path(wav)]
        rate = int(re.fullmatch(r"pcm_(\d+)", body["output_format"]).group(1))
        with wave.open(str(wav), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(self.masters.load("speech", body))

    def voice_for(self, speaker):
        return speaker or NARRATOR

    def engine_record(self):
        used = sorted({r["items"][0]["voice"] for r in self.requests})
        return {"name": "elevenlabs", "model": self.settings.get("model", MODEL), "output_format": FORMAT,
                "context_characters": self.settings.get("context_chars", CONTEXT_CHARS),
                "voices": {name: self.voice_ids.get(name) for name in used}}


def gather(args):
    """(game client, rows, lines, skipped, blocked) for the slice the arguments name, as the pack builder
    finds them."""
    import build_pack as bp
    import corpus as extraction
    import xidat
    import xievent
    client = xidat.Client(args.client or xidat.CLIENT_DEFAULT)
    if args.scene:
        rows = list(xievent.event_lines(client, [tuple(int(n) for n in s.split(":")) for s in args.scene]))
    else:
        rows = []
        for source in args.source or [f"missions/{args.missions}"]:
            rows += extraction.rows_of(client, args.lsb or xievent.LSB_DEFAULT, source, args.companions)[0]
    lines, skipped, blocked = bp.corpus(rows, narration=not args.no_narration, cast_as=bp.cast_as_table(args.cast_as),
                                        exclude=extraction.Exclude.load(args.exclude, moves=extraction.MOVES))
    return client, rows, lines, skipped, blocked


def main(argv=None):
    global NARRATOR
    here = HERE.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scene", action="append", default=[], metavar="ZONE:EVENT")
    ap.add_argument("--source", action="append", default=[], help="missions/<folder>, quests/<region>, companions/<name>, or a chapter: missions/rov:1")
    ap.add_argument("--missions", default="rov")
    ap.add_argument("--speaker", action="append", help="only this voice's lines; repeatable")
    ap.add_argument("--budget", type=int, default=0, help="send nothing if the slice needs more characters than this")
    ap.add_argument("--go", action="store_true", help="send the requests (they are billed); without it, only the report")
    ap.add_argument("--relock", action="store_true", help="take the account's id for a voice whose id has changed")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--narrator", default=NARRATOR)
    ap.add_argument("--no-narration", action="store_true")
    ap.add_argument("--masters", default=str(elevenlabs_masters.ROOT))
    ap.add_argument("--lock", default=str(LOCK))
    ap.add_argument("--fixed", default=None, help="helper/cast_voices.yaml: a pooled speaker sent is added to it")
    ap.add_argument("--client", default=None, help="the game's install, for its DATs")
    ap.add_argument("--lsb", default=None)
    ap.add_argument("--lexicon", default=str(here / "helper/lexicon.yaml"))
    ap.add_argument("--cast-as", default=str(here / "helper/cast_as.yaml"))
    ap.add_argument("--exclude", default=str(here / "helper/exclude.yaml"))
    ap.add_argument("--companions", default=str(here / "helper/companions.yaml"))
    args = ap.parse_args(argv)
    NARRATOR = args.narrator
    try:
        import build_pack as bp
        import spoken_helper as sh
        game, rows, lines, _, blocked = gather(args)
        if blocked:
            print("\n".join(bp.blocked_report(blocked)), file=sys.stderr)
            return 1
        client = el.Client(el.api_key(), timeout=300)
        voices, added, changed, gone = relock(load_lock(args.lock), collection_voices(client), args.relock)
        for name in added:
            print(f"lock: {name} added")
        for name in changed:
            print(f"lock: {name}'s voice has a new id in the account; " + (
                "taken, so its lines are new requests" if args.relock else
                "the locked one is kept (RELOCK=1 takes the new one, and its lines are then all sent again)"))
        for name in gone:
            print(f"lock: {name} is no longer in the {el.COLLECTION} collection; its locked id is kept")
        if added or (changed and args.relock) or not Path(args.lock).exists():
            write_lock(voices, args.lock)
        masters = elevenlabs_masters.Masters(args.masters)
        lexicon = sh.Lexicon.load(args.lexicon, backend="elevenlabs")
        requests = requests_for(lines, pack_scripts(game, rows, lines), cast_lock(voices), masters, lexicon=lexicon,
                                model=args.model)
        table, todo = coverage(requests, masters, args.speaker)
        characters = report(table)
        if not todo:
            print("nothing to send: every line is kept")
            return 0
        sub = client.subscription()
        allowance = max((sub.get("character_limit") or 0) - (sub.get("character_count") or 0), 0)
        print(f"the account has {allowance:,} characters left this month")
        why = stops(table, characters, args.budget, allowance)
        if why:
            print("not sent: " + "; ".join(why), file=sys.stderr)
            return 1 if args.go else 0
        if not args.go:
            print("nothing sent: this was the report. GO=1 (--go) sends it.")
            return 0
        sent, error = send(client, todo, masters)
        print(f"{sent} of {len(todo)} sent" + (f"; stopped: {error}" if error else ""))
        held = hold_sent(todo[:sent], args.fixed)
        if held:
            print(f"cast_voices.yaml: {', '.join(held)} added, to stay on the pool voice just rendered")
        return 1 if error else 0
    except (el.KeyMissing, el.ApiError, ValueError, FileNotFoundError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
