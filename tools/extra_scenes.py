#!/usr/bin/env python3
"""Scenes LandSandBoat's scripts do not name: which storyline they belong to, kept by hand.

The DATs hold a scene's lines but not which mission or quest it is part of; that comes from LandSandBoat's
scripts, and LandSandBoat has not scripted everything (its Rhapsodies ends at 2-25). What it lacks is listed in
extra-scenes.json, which lives in vana-client-mod-dev-utils because the cutscene browser's catalogue is made
from the same file (tools/catalogue.py there; the file's own "about" says how it is written). Here a source's
scenes are LandSandBoat's plus the file's.

The file is looked for at SPOKEN_EXTRA_SCENES, else in the peer repo beside this one. No file is no extra
scenes, with nothing said: the pipeline then covers what LandSandBoat names.
"""

import json
import os
from pathlib import Path

DEFAULT = Path(__file__).resolve().parent.parent.parent / "vana-client-mod-dev-utils" / "extra-scenes.json"
ENV = "SPOKEN_EXTRA_SCENES"


def path():
    return Path(os.environ.get(ENV) or DEFAULT)


def load(file=None):
    """{source: [{"name", "scenes": [(zone, event)]}]} in the file's order; source is missions/<folder> or
    quests/<area>. A scene that plays in several zones is one (zone, event) for each, and so is each of its
    `copies` (the same scene under another event id): the lines are the same, and a line's sources then name
    everywhere it is heard. {} when there is no file."""
    file = Path(file) if file else path()
    if not file.exists():
        return {}
    out = {}
    for source, entries in (json.loads(file.read_text(encoding="utf-8")).get("storylines") or {}).items():
        rows = out.setdefault(source, [])
        for entry in entries:
            scenes = []
            for s in entry.get("scenes") or []:
                for each in [s, *(s.get("copies") or [])]:      # a copy's lines are the scene's, heard there too
                    where = each.get("zones") if "zones" in each else [each.get("zone")]
                    if not where or not all(type(v) is int for v in (*where, each.get("event"))):
                        raise ValueError(f"{file}: {entry.get('name')!r}: a scene needs a zone (or zones) and an "
                                         f"event as numbers: {each!r}")
                    scenes += [(zone, each["event"]) for zone in where if (zone, each["event"]) not in scenes]
            rows.append({"name": entry.get("name") or "", "scenes": scenes})
    return out


def scenes(source, file=None):
    """The (zone, event) of every scene the file names for a source, in its order."""
    return [scene for entry in load(file).get(source, []) for scene in entry["scenes"]]
