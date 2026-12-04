#!/usr/bin/env python3
"""The game's storylines as missions and quests, each with its scenes: which (zone, event) belongs to what.

    .venv/bin/python -I tools/storylines.py [--lsb path] [missions/rov]     list a storyline's entries and scenes

The DATs hold a scene's lines but not which mission it is part of. That comes from LandSandBoat's scripts, read
by vana-client-mod-dev-utils' tools/catalogue.py (the cutscene browser's catalogue is made by the same code), with
that repo's scene-overrides.json laid over them: scenes the scripts lack, ways of which a player sees one, the
order scenes play in, scenes the scripts list under the wrong mission. There is one reader of the scripts and one
record of what we know beyond them, and it is theirs: this module only asks.

A source is `missions/<folder>` or `quests/<area>` as LandSandBoat's folders name them (`quests/misc` for the
quests not in an area's folder), or one of our own from the overrides (`quests/voidwatch`). A chapter of one is
the source, a colon and the chapter: `missions/rov:1` is the entries of missions/rov whose names start "1-"
(1-1 to 1-18). Every tool that takes a source takes a chapter, which is how a storyline is rendered, checked and
packed a chapter at a time.

Needs the peer repo beside this one and a LandSandBoat clone with `data/enums` (the one `make cutscenes` keeps in
~/.cache/vana-cutscenes/lsb has it; a scripts-only checkout does not).
"""

import argparse
import importlib.util
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PEER = HERE.parent.parent / "vana-client-mod-dev-utils"
MISC = "misc"
CHAPTER = re.compile(r"(\d+)-")           # an entry's chapter is the number its name starts with: "1-5 The Beginning"
OVERRIDES_ENV = "SPOKEN_SCENE_OVERRIDES"   # another overrides file than the peer repo's (the tests: none)
_built = {}


def scanner(peer=PEER):
    """The peer repo's tools/catalogue.py, as a module."""
    path = Path(peer) / "tools" / "catalogue.py"
    if not path.exists():
        raise FileNotFoundError(f"{path} is missing: the storylines are read by vana-client-mod-dev-utils, which "
                                "belongs beside this repo (the workspace's `make repos` clones it)")
    spec = importlib.util.spec_from_file_location("spoken_catalogue_scanner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def source_of(line):
    """A catalogue storyline's id as a source: rov -> missions/rov, quests-jeuno -> quests/jeuno, quests -> quests/misc."""
    sid = line["id"]
    if line["kind"] == "mission":
        return f"missions/{sid}"
    return f"quests/{sid[len('quests-'):]}" if sid.startswith("quests-") else f"quests/{MISC}"


def build(lsb, peer=PEER, overrides=None):
    """{source: [{"name", "file", "scenes": [(zone, event)], "tables": {(zone, event): {table}}}]} in story
    order. A scene's places are each zone it plays in and each copy of it; an `either` gives every way's.
    `tables` holds only the scenes some start of which names another file than the zone's own (the scripts'
    `text_table`): the tables of every start, None among them when one names none. Built once for a clone and
    an overrides file in a process."""
    lsb = Path(lsb)
    overrides = Path(overrides or os.environ.get(OVERRIDES_ENV) or Path(peer) / "scene-overrides.json")
    key = (str(lsb), str(peer), str(overrides))
    if key in _built:
        return _built[key]
    if not (lsb / "data" / "enums" / "zone.yaml").exists():
        raise FileNotFoundError(f"{lsb} has no data/enums/zone.yaml: the scripts' reader needs a whole LandSandBoat "
                                "clone (make cutscenes keeps one in ~/.cache/vana-cutscenes/lsb; pass it as LSB=)")
    cat = scanner(peer)
    catalogue, _ = cat.build(str(lsb), cat.load_overrides(str(overrides)))
    out = {}
    for line in catalogue["storylines"]:
        entries = []
        for e in line["entries"]:
            scenes, tables, params = [], {}, {}
            for top in e["scenes"]:
                for s in cat.plain_scenes(top):
                    scenes += [p for p in cat.places(s) if p not in scenes]
                    started = {v.get("text_table") for v in s.get("variants") or []}
                    if started - {None}:
                        for p in cat.places(s):
                            tables.setdefault(p, set()).update(started)
                    for v in s.get("variants") or []:
                        row = tuple(n if isinstance(n, int) else 0 for n in v.get("params") or [])
                        for p in cat.places(s):
                            if row not in params.setdefault(p, []):
                                params[p].append(row)
            entries.append({"name": e["name"], "file": e["file"], "scenes": scenes, "tables": tables,
                            "params": params})
        out[source_of(line)] = entries
    _built[key] = out
    return out


def sources(lsb, **kw):
    return list(build(lsb, **kw))


def split(source):
    """(storyline, chapter) of a source: `missions/rov:1` is ("missions/rov", "1"), and a whole storyline's
    chapter is None."""
    whole, colon, chapter = source.partition(":")
    return whole, (chapter if colon else None)


def chapter_of(entry):
    """The chapter an entry's name puts it in ("1-5 The Beginning" and "2-1-0 Budding Prospects": 1 and 2), or
    None for a name that starts with no number."""
    found = CHAPTER.match(entry["name"])
    return found.group(1) if found else None


def chapters(lsb, source, **kw):
    """The chapters of a storyline, in story order."""
    out = []
    for e in entries(lsb, split(source)[0], **kw):
        if chapter_of(e) is not None and chapter_of(e) not in out:
            out.append(chapter_of(e))
    return out


def entries(lsb, source, **kw):
    """A source's entries in story order; a chapter's (`missions/rov:1`) are those of its storyline in it."""
    whole, chapter = split(source)
    built = build(lsb, **kw)
    if whole not in built:
        raise FileNotFoundError(f"{whole!r} is not a storyline of the scripts in {lsb} or of scene-overrides.json")
    if chapter is None:
        return built[whole]
    part = [e for e in built[whole] if chapter_of(e) == chapter]
    if not part:
        raise FileNotFoundError(f"{whole} has no chapter {chapter!r}: its chapters are "
                                + (", ".join(chapters(lsb, whole, **kw)) or "none, its entries are not numbered"))
    return part


def scenes(lsb, source, **kw):
    """Every (zone, event) of a source, in story order, each once."""
    out = []
    for e in entries(lsb, source, **kw):
        out += [s for s in e["scenes"] if s not in out]
    return out


def tables(lsb, source, **kw):
    """{(zone, event): {table}} for the scenes of a source started from another file than their zone's own;
    what xievent.scene_rows takes. A scene two entries start differently has both ways."""
    out = {}
    for e in entries(lsb, source, **kw):
        for place, started in e["tables"].items():
            out.setdefault(place, set()).update(started)
    return out


def params(lsb, source, **kw):
    """{(zone, event): [the numbers a script starts the scene with, a tuple a way]} for a source: what the
    server sends, as far as LandSandBoat's scripts say it with plain numbers (a value a script computes is 0)."""
    out = {}
    for e in entries(lsb, source, **kw):
        for place, rows in (e.get("params") or {}).items():
            for row in rows:
                if row not in out.setdefault(place, []):
                    out[place].append(row)
    return out


def main(argv=None):
    import xievent
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", nargs="?")
    ap.add_argument("--lsb", default=str(xievent.LSB_DEFAULT))
    args = ap.parse_args(argv)
    try:
        if not args.source:
            for source, rows in build(args.lsb).items():
                print(f"{source:28} {len(rows):4} entries, {sum(len(e['scenes']) for e in rows):5} scenes")
            return 0
        for e in entries(args.lsb, args.source):
            print(f"{e['name']}: " + " ".join(
                f"{z}:{ev}" + "".join(f" (table {t})" for t in sorted(e["tables"].get((z, ev), set()) - {None}))
                for z, ev in e["scenes"]))
    except FileNotFoundError as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
    sys.exit(main())
