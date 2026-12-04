#!/usr/bin/env python3
"""The audio ElevenLabs was paid for, kept so nothing is paid for twice (docs/ElevenLabs-Handoff.md, Masters).

    masters/elevenlabs/requests/<digest>.pcm    a speech reply: raw 16-bit mono audio, as returned
    masters/elevenlabs/requests/<digest>.json   a dialogue reply: its JSON, audio and turn timings
    masters/elevenlabs/index.jsonl              one row a reply: the digest and the request it answers
    masters/elevenlabs/ledger.jsonl             one row a request sent: when, what for, what it cost

The digest is of the request itself: the call and everything in its body that is sent (voice id, text, model,
seed, output format, and the context around the line). So asking for the same thing again finds the reply
here, and changing any of it is a new request, billed, whose reply sits beside the old one. The context is the
one part that is not the line's own: `kept_as` finds the reply to a line whatever was around it when it was
asked for, which is how a line stays as it was rendered when only its neighbours change (the user,
2026-12-04). Nothing here is ever deleted or overwritten by the tools. The folder is git-ignored and exists on one machine until it is
copied: back it up.
"""

import hashlib
import json
import os
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "masters" / "elevenlabs"
SUFFIX = {"speech": ".pcm", "dialogue": ".json"}
LINE = ("voice_id", "text", "model", "output_format", "seed")   # a speech request's own part; the rest is context
# What is heard: the seed is made from the name a line is shown under, so a line whose shown name changes (the
# decoder learns Iroha is "???" in a scene) has another seed and the same voice saying the same words. Its take
# is kept and found by this (the user, 2026-12-04: rekey a line rather than render it again)
HEARD = ("voice_id", "text", "model", "output_format")


def sent(body):
    """A request's body as it goes out: an empty or absent field is not sent, so it is not part of what was
    asked."""
    return {k: v for k, v in body.items() if v not in (None, "")}


def line_key(call, body, fields=LINE):
    """What a speech request asks for apart from the context it is asked in."""
    return (call, *(sent(body).get(k) for k in fields))


def digest(call, body):
    return hashlib.sha256(json.dumps([call, sent(body)], sort_keys=True).encode("utf-8")).hexdigest()[:20]


class Masters:
    def __init__(self, root=ROOT, now=time.time):
        self.root, self.now = Path(root), now

    def path(self, call, body):
        return self.root / "requests" / (digest(call, body) + SUFFIX[call])

    def has(self, call, body):
        return self.path(call, body).exists()

    def kept_as(self, call, body):
        """The body a kept reply to this line was asked with: this one when its reply is kept, else the
        first kept (in the index's order) that differs only in its context, else the first that differs in
        its seed as well (the same voice saying the same text: HEARD); None when the line has no reply."""
        if self.has(call, body):
            return body
        for fields in (LINE, HEARD):
            for other in self.by_line().get(line_key(call, body, fields), []):
                if self.has(call, other):
                    return other
        return None

    def by_line(self):
        """{line_key: [the bodies indexed for it]}, read from the index once."""
        if not hasattr(self, "_by_line"):
            self._by_line = {}
            path = self.root / "index.jsonl"
            for row in (path.read_text(encoding="utf-8").splitlines() if path.exists() else []):
                if row:
                    entry = json.loads(row)
                    for fields in (LINE, HEARD):
                        self._by_line.setdefault(line_key(entry["call"], entry["body"], fields), []).append(entry["body"])
        return self._by_line

    def load(self, call, body):
        """The kept reply: audio bytes for speech, the decoded JSON for a dialogue."""
        data = self.path(call, body).read_bytes()
        return data if call == "speech" else json.loads(data.decode("utf-8"))

    def store(self, call, body, reply, headers=None, note=None):
        """Keep a reply just paid for: written whole or not at all, never over one already kept; then its
        index row, and its ledger row. `note` is what the request was for (way, lines, characters)."""
        path = self.path(call, body)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = reply if call == "speech" else json.dumps(reply).encode("utf-8")
        if not path.exists():
            part = path.with_name(path.name + ".part")
            part.write_bytes(data)
            os.replace(part, path)
        self.index(call, body)
        lower = {k.lower(): v for k, v in (headers or {}).items()}
        billed = {name: lower[name] for name in ("request-id", "character-cost", "x-character-count") if name in lower}
        self.append("ledger.jsonl", {"time": round(self.now()), "digest": digest(call, body),
                                     "model": body.get("model"), **(note or {}), **billed})

    def index(self, call, body):
        """Record what a kept reply answers (once): the digest alone cannot be read back."""
        key = digest(call, body)
        if key not in self.indexed():
            self.append("index.jsonl", {"digest": key, "call": call, "body": sent(body)})
            self._indexed.add(key)
            for fields in (LINE, HEARD):
                self.by_line().setdefault(line_key(call, body, fields), []).append(sent(body))

    def indexed(self):
        if not hasattr(self, "_indexed"):
            path = self.root / "index.jsonl"
            self._indexed = ({json.loads(row)["digest"] for row in path.read_text(encoding="utf-8").splitlines() if row}
                             if path.exists() else set())
        return self._indexed

    def append(self, name, row):
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / name).open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
