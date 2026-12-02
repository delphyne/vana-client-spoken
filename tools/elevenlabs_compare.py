#!/usr/bin/env python3
"""One scene through ElevenLabs three ways, to hear whether the script around
a line improves how it is read (docs/ElevenLabs-Handoff.md).

    make elevenlabs-compare [SCENE=261:34]            the plan and what it would cost; sends nothing
    make elevenlabs-compare [SCENE=261:34] GO=1       render, then open audio/compare/<zone>-<event>/index.html
    .venv/bin/python -I tools/elevenlabs_compare.py --help

The three ways:

    single     each line alone: POST /v1/text-to-speech/<voice>. What the handoff plans today.
    context    the same request with previous_text and next_text, the scene's lines before and after. The
               model reads them for how to say the line; only the line is spoken. One voice per request, so
               --context same gives only the speaker's own unbroken run of lines, any (the default) the
               neighbouring lines whoever says them.
    dialogue   whole stretches of the scene in one request: POST /v1/text-to-dialogue/with-timestamps, each
               turn in its speaker's voice, cut back into a clip per line at the turn starts the reply gives.

Both of the last two read a line by its script, and a scene's lines are not one script: after a menu each answer
has its own lines, and a line may have a wording per earlier answer. So the scene is split where it forks
(tools/scene_script.py): the script stops at the fork; each way on is a script of its own that starts with the
line before the fork again and, after a menu, the player's answer; and a new script picks up where the ways
rejoin. In the context way those two are only context. In the dialogue way they are turns like any other (the
answer in the narrator's voice), so they are paid for: their audio is kept under dialogue/extra/ and listed at
the foot of the page, though no pack would use it.

A voice is the one in the account's `ffxi` collection named as the speaker; a speaker with none stops the run
before anything is sent. Every reply is kept in masters/elevenlabs/ by a hash of what was asked
(tools/elevenlabs_masters.py), so a second run sends only what is new, and each request sent is added to the
ledger there. What is under audio/compare/ is cut from those and can be made again for nothing. The text sent has the player's slot filled, a
stage direction turned into an audio tag where TAGS has one (dropped otherwise), and the lexicon's IPA inline in
slashes.

The page lists every line of every branch in the order of the event's code, so playing a whole way plays each
branch in turn. The dialogue endpoint may not take the model the other two use: --dialogue-model sets it apart.
"""

import argparse
import base64
import html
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
import elevenlabs_render as er  # noqa: E402
from elevenlabs_render import (CONTEXT_CHARS, FORMAT, MODEL, PLAYER_WORD, context_of, item_voice, plain,  # noqa: E402,F401
                               seed_of, spoken, voice_name, whole_script)

WAYS = ("single", "context", "dialogue")
DIALOGUE_CHARS = 2000       # a request's inputs together: the docs' advice for a reliable reply
DIALOGUE_VOICES = 10        # distinct voices a request may name


def chunks(script, sent, lines, chars=DIALOGUE_CHARS, voices=DIALOGUE_VOICES):
    """A script as runs of its item numbers, each within a dialogue request's limits, broken between items."""
    out, size, names = [[]], 0, set()
    for i, item in enumerate(script):
        grown = names | {item_voice(item, lines)}
        if out[-1] and (size + len(sent[i]) > chars or len(grown) > voices):
            out.append([])
            size, grown = 0, {item_voice(item, lines)}
        out[-1].append(i)
        size, names = size + len(sent[i]), grown
    return [c for c in out if c]


def plan(lines, voice_ids, lexicon=None, model=MODEL, dialogue_model=None, context_chars=CONTEXT_CHARS,
         same=False, dialogue_chars=DIALOGUE_CHARS, player_word=PLAYER_WORD, output_format=FORMAT, scripts=None):
    """Every request of each way, before anything is sent: {way: [request]}. A request has `call` and `body`
    (what the Client call is given), `items` (what each piece of its audio is: {"role", "line", "voice",
    "text"}, one for a speech request, one a turn for a dialogue), `lines` (the line numbers it makes audio to
    keep) and `characters` (what is spoken, which is what is billed). `scripts` is the scene as
    tools/scene_script.py splits it; without it the lines are one script. `voice_ids` maps a voice's name to
    its id; a name it lacks gets None, which `missing` lists and `run` must not be given."""
    scripts = whole_script(lines) if scripts is None else scripts
    requests = {way: [] for way in WAYS}

    def what(item):
        return {"role": item["role"], "line": item["line"], "voice": item_voice(item, lines), "text": item["text"]}

    for n, line in enumerate(lines):
        text = spoken(line["text"], lexicon, player_word)
        requests["single"].append({
            "lines": [n], "call": "speech", "characters": len(text),
            "items": [{"role": "line", "line": n, "voice": voice_name(line), "text": line["text"]}],
            "body": {"voice_id": voice_ids.get(voice_name(line)), "text": text, "model": model,
                     "output_format": output_format, "seed": seed_of(line["speaker"], line["text"])}})
    for script in scripts:
        sent = [spoken(item["text"], lexicon, player_word) for item in script]
        for at, item in enumerate(script):
            if item["role"] != "line":
                continue
            base = requests["single"][item["line"]]
            requests["context"].append(dict(base, body=dict(
                base["body"], previous_text=context_of(script, at, -1, context_chars, same, lines),
                next_text=context_of(script, at, 1, context_chars, same, lines))))
        for chunk in chunks(script, sent, lines, dialogue_chars):
            if not any(script[i]["role"] == "line" for i in chunk):
                continue
            inputs = [{"text": sent[i], "voice_id": voice_ids.get(item_voice(script[i], lines))} for i in chunk]
            requests["dialogue"].append({
                "lines": [script[i]["line"] for i in chunk if script[i]["role"] == "line"], "call": "dialogue",
                "characters": sum(len(sent[i]) for i in chunk), "items": [what(script[i]) for i in chunk],
                "body": {"inputs": inputs, "model": dialogue_model or model, "output_format": output_format,
                         "seed": seed_of(*(f"{script[i]['speaker']}\0{script[i]['text']}" for i in chunk))}})
    requests["context"].sort(key=lambda r: r["lines"][0])
    return requests


def missing(requests, voice_ids, ways=WAYS):
    """The voice names these ways need and the account's collection lacks."""
    return sorted({item["voice"] for way in ways for r in requests[way] for item in r["items"]
                   if not voice_ids.get(item["voice"])})


def describe(lines, requests, voice_ids, ways=WAYS, log=print, scripts=None):
    """The plan as a person reads it: who speaks, and what each way sends and is billed for."""
    names = {}
    for way in ways:
        for r in requests[way]:
            for item in r["items"]:
                names.setdefault(item["voice"], set()).add((item["role"], item["text"]))
    log(f"{len(lines)} lines" + (f" in {len(scripts)} scripts" if scripts is not None else ""))
    for name, said in sorted(names.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        log(f"  {len(said):4}  {name:24} {voice_ids.get(name) or 'NO VOICE in the collection'}")
    total = 0
    for way in ways:
        rows = requests[way]
        spoken_chars = sum(r["characters"] for r in rows)
        total += spoken_chars
        extra = ""
        if way == "context":
            around = sum(len(r["body"]["previous_text"]) + len(r["body"]["next_text"]) for r in rows)
            extra = f", plus {around:,} of context (the docs do not say whether context is billed)"
        if way == "dialogue":
            spare = sum(1 for r in rows for item in r["items"] if item["role"] != "line")
            extra = f", {spare} of its turns spare (a line said again before a branch, or the player's answer)"
        log(f"{way:9} {len(rows):3} requests, {spoken_chars:,} characters spoken{extra}; "
            f"model {rows[0]['body']['model'] if rows else '-'}")
    log(f"{total:,} characters spoken in all, before any model's cost multiplier")
    return total


def pcm_rate(output_format):
    match = re.fullmatch(r"pcm_(\d+)", output_format)
    if not match:
        raise ValueError(f"the output format must be raw PCM (pcm_48000, pcm_44100, ...) so a dialogue can be "
                         f"cut by sample, not {output_format!r}")
    return int(match.group(1))


def cut(pcm, rate, segments, count):
    """A dialogue's audio as one piece per input: each runs from where its first segment starts to where the
    next input's does (the last to the end), so no breath between turns is lost. An input with no segment
    gets b""."""
    starts = {}
    for seg in segments:
        i = seg.get("dialogue_input_index")
        if isinstance(i, int) and 0 <= i < count:
            at = float(seg.get("start_time_seconds") or 0.0)
            starts[i] = min(at, starts.get(i, at))
    marks = sorted((at, i) for i, at in starts.items())
    out = [b""] * count
    for n, (at, i) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(pcm) / 2 / rate
        first = 0 if n == 0 else int(at * rate) * 2     # anything before the first turn belongs to it
        out[i] = pcm[first:int(end * rate) * 2 if n + 1 < len(marks) else len(pcm)]
    return out


def write_wav(path, pcm, rate):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)


def safe_name(text):
    return re.sub(r"[^A-Za-z0-9]+", "-", text).strip("-") or "line"


def clip_name(i, line):
    return f"{i + 1:03d}-{safe_name(voice_name(line))}.wav"


def run(client, lines, requests, out, ways=WAYS, log=print, masters=None):
    """Send what the masters do not already hold and write <out>/<way>/NNN-Speaker.wav for every line. Returns
    ({way: None or the error that stopped it}, extras): one way failing leaves the others to finish, and
    `extras` are the spare turns of the dialogues, [{"file", "role", "voice", "text"}], kept under
    <out>/dialogue/extra/ because they were paid for."""
    out = Path(out)
    masters = masters or elevenlabs_masters.Masters()
    results, extras = {}, []
    for way in ways:
        sent = 0
        try:
            for number, request in enumerate(requests[way]):
                body = request["body"]
                rate = pcm_rate(body["output_format"])
                call = request["call"]
                if not masters.has(call, body):
                    headers, reply = getattr(client, call)(**body)
                    masters.store(call, body, reply, headers, {
                        "way": way, "lines": [n + 1 for n in request["lines"]], "characters": request["characters"]})
                    sent += 1
                reply = masters.load(call, body)
                pieces = [reply] if call == "speech" else cut(
                    base64.b64decode(reply.get("audio_base64") or ""), rate, reply.get("voice_segments") or [],
                    len(request["items"]))
                for turn, (item, piece) in enumerate(zip(request["items"], pieces)):
                    if not piece:
                        log(f"{way}: no audio in the reply for {item['role']} {item['text'][:50]!r}")
                    if item["role"] == "line":
                        write_wav(out / way / clip_name(item["line"], lines[item["line"]]), piece, rate)
                    else:
                        name = f"extra/{number + 1:02d}-{turn + 1:02d}-{item['role']}-{safe_name(item['voice'])}.wav"
                        write_wav(out / way / name, piece, rate)
                        extras.append({"file": f"{way}/{name}", "role": item["role"], "voice": item["voice"],
                                       "text": item["text"]})
            results[way] = None
            log(f"{way}: {len(requests[way])} requests, {sent} sent now, the rest already kept")
        except (el.ApiError, ValueError) as e:
            results[way] = e
            log(f"{way}: stopped after {sent} requests sent: {e}")
    return results, extras


PAGE = """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s</title>
<style>
:root { color-scheme: light dark; --line: #8884; }
body { font: 15px/1.45 system-ui, sans-serif; margin: 0 auto; max-width: 1100px; padding: 16px; }
table { border-collapse: collapse; width: 100%%; }
th, td { border-top: 1px solid var(--line); padding: 6px 8px; text-align: left; vertical-align: top; }
td.n { opacity: .6; } td.who { white-space: nowrap; font-weight: 600; }
audio { width: 190px; height: 32px; } tr.now { background: #fd04; }
button { font: inherit; padding: 4px 10px; } p.note { opacity: .75; max-width: 70ch; }
</style>
<h1>%(title)s</h1>
<p class="note">%(note)s</p>
<p>Play the whole scene: %(buttons)s <button onclick="halt()">Stop</button></p>
<table><tr><th>#</th><th>Speaker</th><th>Line</th>%(heads)s</tr>
%(rows)s
</table>
%(extras)s
<script>
let going = null;
function halt() { going = null; document.querySelectorAll("audio").forEach(a => a.pause());
  document.querySelectorAll("tr.now").forEach(r => r.classList.remove("now")); }
function scene(way) {
  halt(); const mine = going = {}; const clips = [...document.querySelectorAll('audio[data-way="' + way + '"]')];
  let i = 0;
  const next = () => { if (going !== mine || i >= clips.length) return; const a = clips[i++];
    const row = a.closest("tr"); row.classList.add("now"); row.scrollIntoView({block: "nearest"});
    const on = () => { row.classList.remove("now"); next(); };
    a.onended = on; a.onerror = on; a.currentTime = 0; a.play().catch(on); };
  next();
}
</script></html>
"""


def page(title, lines, ways, note="", extras=()):
    cell = '<td><audio controls preload="none" data-way="{way}" src="{way}/{name}"></audio></td>'
    rows = "\n".join(
        f'<tr><td class="n">{i + 1}</td><td class="who">{html.escape(line["speaker"] or er.NARRATOR)}</td>'
        f'<td>{html.escape(line["text"])}</td>'
        + "".join(cell.format(way=way, name=clip_name(i, line)) for way in ways) + "</tr>"
        for i, line in enumerate(lines))
    spare = ""
    if extras:
        why = {"rewind": "the line before a branch, said again to lead into it",
               "response": "the player's answer"}
        spare = ("<h2>Spare audio from the dialogues</h2>\n<p class=\"note\">Turns that were there to be read, "
                 "not kept: paid for, so here they are.</p>\n<table><tr><th>What</th><th>Voice</th><th>Text</th>"
                 "<th></th></tr>\n" + "\n".join(
                     f'<tr><td>{html.escape(why.get(e["role"], e["role"]))}</td>'
                     f'<td class="who">{html.escape(e["voice"])}</td><td>{html.escape(e["text"])}</td>'
                     f'<td><audio controls preload="none" src="{html.escape(e["file"])}"></audio></td></tr>'
                     for e in extras) + "\n</table>")
    return PAGE % {
        "title": html.escape(title), "note": html.escape(note), "rows": rows, "extras": spare,
        "heads": "".join(f"<th>{way}</th>" for way in ways),
        "buttons": " ".join(f'<button onclick="scene(\'{way}\')">{way}</button>' for way in ways)}


def scene_lines(zone, event, game, cast_as, exclude):
    """(lines, scripts): the scene's voiced lines in the order of the event's code, as the pack builder finds
    them, and the scripts they make (needs the game's DATs)."""
    import build_pack as bp
    import corpus as extraction
    import scene_script
    import xidat
    import xievent
    client = xidat.Client(game or xidat.CLIENT_DEFAULT)
    rows = list(xievent.event_lines(client, [(zone, event)]))
    lines, _, blocked = bp.corpus(rows, cast_as=bp.cast_as_table(cast_as),
                                  exclude=extraction.Exclude.load(exclude, moves=extraction.MOVES))
    if blocked:
        raise ValueError(f"{len(blocked)} lines of this scene have no speaker; helper/cast_as.yaml must name them")
    return lines, scene_script.scene_scripts(client, zone, event, rows, lines)


def main(argv=None):
    here = HERE.parent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scene", nargs="?", default="261:34", metavar="ZONE:EVENT")
    ap.add_argument("--go", action="store_true", help="send the requests (they are billed); without it, only the plan")
    ap.add_argument("--way", action="append", choices=WAYS, help="only this way; repeatable (default: all three)")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--dialogue-model", default=None, help="the dialogue way's model, when it must differ "
                    "(the endpoint's own default is eleven_v3)")
    ap.add_argument("--context", choices=("any", "same"), default="any",
                    help="whose lines a line's context is: the neighbours', or only the speaker's own run")
    ap.add_argument("--context-chars", type=int, default=CONTEXT_CHARS)
    ap.add_argument("--dialogue-chars", type=int, default=DIALOGUE_CHARS)
    ap.add_argument("--limit", type=int, default=0, help="only the scene's first N lines, as one script")
    ap.add_argument("--narrator", default=er.NARRATOR, help="the voice's name for a line with no speaker and for "
                    "the player's answers (default: %(default)s)")
    ap.add_argument("--no-lexicon", action="store_true", help="send names as written, without inline IPA")
    ap.add_argument("--player-word", default=PLAYER_WORD)
    ap.add_argument("--out", default=None, help="default: audio/compare/<zone>-<event>")
    ap.add_argument("--masters", default=str(elevenlabs_masters.ROOT), help="where the paid-for replies are kept")
    ap.add_argument("--client", default=None, help="the game's install, for its DATs")
    ap.add_argument("--lexicon", default=str(here / "helper/lexicon.yaml"))
    ap.add_argument("--cast-as", default=str(here / "helper/cast_as.yaml"))
    ap.add_argument("--exclude", default=str(here / "helper/exclude.yaml"))
    args = ap.parse_args(argv)
    er.NARRATOR = args.narrator
    ways = tuple(w for w in WAYS if not args.way or w in args.way)
    zone, event = (int(n) for n in args.scene.split(":"))
    out = Path(args.out or here / "audio" / "compare" / f"{zone}-{event}")
    try:
        pcm_rate(FORMAT)
        lines, scripts = scene_lines(zone, event, args.client, args.cast_as, args.exclude)
        if args.limit:
            lines = lines[:args.limit]
            scripts = whole_script(lines)
        lexicon = None
        if not args.no_lexicon:
            import spoken_helper as sh
            lexicon = sh.Lexicon.load(args.lexicon, backend="elevenlabs")
        client, voice_ids, unread = None, {}, None
        try:
            client = el.Client(el.api_key(), timeout=300)
            voice_ids = er.collection_voices(client)
        except (el.KeyMissing, el.ApiError) as e:
            unread = e
        requests = plan(lines, voice_ids, lexicon, args.model, args.dialogue_model, args.context_chars,
                        args.context == "same", args.dialogue_chars, args.player_word, scripts=scripts)
        describe(lines, requests, voice_ids, ways, scripts=scripts)
        if unread:
            print(f"the account's voices were not read: {unread}", file=sys.stderr)
        lacking = missing(requests, voice_ids, ways)
        if not args.go:
            print("nothing sent: this was the plan" + (f"; still without a voice: {', '.join(lacking)}" if lacking else "")
                  + ". GO=1 (--go) renders it.")
            return 0
        if unread or lacking:
            print("not sent: " + (str(unread) if unread else f"no voice in the {el.COLLECTION} collection named "
                                  + ", ".join(lacking)), file=sys.stderr)
            return 1
        results, extras = run(client, lines, requests, out, ways, masters=elevenlabs_masters.Masters(args.masters))
        done = tuple(w for w in ways if results[w] is None)
        note = (f"Zone {zone}, event {event}. Model {args.model}"
                + (f"; dialogue on {args.dialogue_model}" if args.dialogue_model else "")
                + f". Context: {args.context} speaker, up to {args.context_chars} characters each side. "
                f"The scene is {len(scripts)} scripts: each branch is read on its own, after the line before it.")
        (out / "index.html").write_text(page(f"ElevenLabs three ways: {zone}:{event}", lines, done, note, extras),
                                        encoding="utf-8")
        print(f"listen: {out / 'index.html'}")
        return 0 if len(done) == len(ways) else 1
    except (el.KeyMissing, el.ApiError, ValueError, FileNotFoundError) as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
