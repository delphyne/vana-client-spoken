#!/usr/bin/env python3
"""Keep two speakers of one scene off the same pool voice.

    make cast-scenes            # report, write helper/cast_scenes.json, regenerate voices.json
    make cast-scenes SOURCE=missions      # only the scenes of data/corpus/missions
    python3 -I tools/cast_scenes.py [--source missions] [--source quests/jeuno] [--dry-run]

A pool voice is shared: cast.py spreads a casting group's speakers over
its pool by their place in a list, and the census's minor NPCs by a hash of
the name, neither of which knows who talks to whom. This reads the scenes
out of the extracted corpus (data/corpus/, make corpus; a scene is one
event of one zone), finds the scenes where two pooled speakers of one
group share a voice, and moves as few speakers as it can to another voice
of the same pool until no more scenes can be cleared. The speakers it
moved go to helper/cast_scenes.json (speaker -> pool voice), which cast.py
reads; the rest stay where they were.

--source (SOURCE=) keeps to part of the corpus: a folder of data/corpus
(missions, quests) or one source in it (missions/rov), any number of them.
Scenes outside it are not looked at, so two speakers who only meet there
may share a voice; cast_scenes.json is written whole from what was read.

helper/cast_voices.yaml (speaker: pool voice, by hand) keeps a speaker on
one voice: they are never moved, and the others are cast around them. An
entry that cannot hold (a voice of their own, another group, a voice the
pool lacks) is reported and ignored, as cast.py ignores it.

What it cannot clear it reports: a pool of one voice has nowhere to move
anyone, and a scene with more speakers of a group than the pool has voices
must double up. The report's distribution is the case for a bigger pool,
and under it is what would leave no scene sharing: per group, each pool
size from the one it has with the fewest characters who would then need a
voice of their own (remedies: an exhaustive search, not a guess; where it
is cut short the line says so), and which line leaves the fewest voices
to make. What exists already counts: a voice in the ElevenLabs lock is not
one to make, and a speaker with lines already rendered (the masters) stays
on the voice they were rendered on, as if cast_voices.yaml held them; a
voice of their own for one of them is the last choice, and the characters
it would send again are shown.

--source (SOURCE=) keeps to part of the corpus: a folder of data/corpus
(missions, quests) or one source in it (missions/rov), any number of them.
Scenes outside it are not looked at, so two speakers who only meet there
may share a voice; cast_scenes.json is written whole from what was read.

helper/cast_voices.yaml (speaker: pool voice, by hand) keeps a speaker on
one voice: they are never moved, and the others are cast around them. An
entry that cannot hold (a voice of their own, another group, a voice the
pool lacks) is reported and ignored, as cast.py ignores it.

What it cannot clear it reports: a pool of one voice has nowhere to move
anyone, and a scene with more speakers of a group than the pool has voices
must double up. The report's distribution is the case for a bigger pool,
and under it is what would leave no scene sharing: per group, each pool
size from the one it has, with the characters who would then still need a
voice of their own (remedies; the tool tries each and recasts to check).
"""

import argparse
import collections
import json
import sys
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "helper"))
import cast  # noqa: E402
import casting  # noqa: E402
import designs as designs_module  # noqa: E402

CORPUS = REPO / "data" / "corpus"
CENSUS = REPO / "helper" / "census.json"
VOICED = ("dialogue",)   # narration has no speaker to collide
SKIP = {"narrator"}      # the ??? voices: one storyteller by design
CLEARABLE = 1000


def corpus_files(corpus_dir=CORPUS, sources=()):
    """The extracted files of `sources` (a folder of the corpus or one
    source in it: missions, missions/rov), or all of them."""
    corpus_dir = Path(corpus_dir)
    if not sources:
        return sorted(corpus_dir.rglob("*.jsonl"))
    files = set()
    for source in sources:
        folder, one = corpus_dir / source, corpus_dir / f"{source}.jsonl"
        found = sorted(folder.rglob("*.jsonl")) if folder.is_dir() else [one] if one.is_file() else []
        if not found:
            raise SystemExit(f"no extracted corpus for {source!r} under {corpus_dir}; run make corpus")
        files.update(found)
    return sorted(files)


def scenes_of(corpus_dir=CORPUS, sources=()):
    """(zone, event) -> the speakers voiced in it, from every extracted
    source or from `sources` alone. A line cast_as.yaml gives to someone
    counts as theirs."""
    scenes = collections.defaultdict(set)
    for path in corpus_files(corpus_dir, sources):
        with open(path, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                who = row.get("as") or row.get("speaker")
                if row.get("class") not in VOICED or not who:
                    continue
                for src in row.get("sources", ()):
                    scenes[(src.get("zone"), src.get("event"))].add(who)
    return scenes


def lines_of(corpus_dir=CORPUS, sources=()):
    """speaker -> how many voiced lines they have in the corpus read."""
    said = collections.Counter()
    for path in corpus_files(corpus_dir, sources):
        with open(path, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                who = row.get("as") or row.get("speaker")
                if row.get("class") in VOICED and who:
                    said[who] += 1
    return said


def pooled(names, designs, moves, census):
    """speaker -> (character, group) for the speakers on a pool voice. A
    character is cast.py's first name for someone listed under several,
    since those share a voice whatever happens."""
    listed, first = {}, {}
    for group, characters in cast.CAST.items():
        for entry in characters:
            entry = [entry] if isinstance(entry, str) else entry
            for name in entry:
                listed[name], first[name] = group, entry[0]
    out = {}
    for name in names:
        group = moves.get(name) or listed.get(name)
        if name in moves:
            who = name   # a moved name stands alone in its new group
        else:
            who = first.get(name, name)
        if group is None:
            group = casting.RACE_GROUPS.get((census.get(name) or {}).get("race"))
        if group is None or group == cast.SILENT or group in SKIP or group not in designs.pools:
            continue
        if designs.voice_for_speaker(name):
            continue   # a voice of their own
        out[name] = (who, group)
    return out


def colour(nodes, weight, start, k):
    """Move as few of `nodes` as possible off their `start` voice (0..k-1)
    so that the summed `weight` of pairs sharing a voice is least: the
    worst-placed first, each to its best voice, staying put on a tie."""
    now = dict(start)

    def cost(n, c):
        return sum(w for m, w in weight[n].items() if now[m] == c)

    for _ in range(50):
        changed = False
        for n in sorted(nodes, key=lambda n: (-cost(n, now[n]), n)):
            here = cost(n, now[n])
            if not here:
                continue
            best = min(range(k), key=lambda c: (cost(n, c), c != start[n], c))
            if cost(n, best) < here:
                now[n], changed = best, True
        if not changed:
            break
    return now


def unheld(fixed, designs, moves, census):
    """Why each entry of cast_voices.yaml that cannot hold does not:
    [(speaker, voice, reason)]."""
    info = pooled(fixed, designs, moves, census)
    out = []
    for name, (group, index) in sorted(fixed.items()):
        if designs.voice_for_speaker(name):
            why = "has a voice of their own"
        elif name not in info:
            why = "is in no group with a pool"
        elif info[name][1] != group:
            why = f"is in group {info[name][1]}"
        elif index >= len(designs.pools[group]):
            why = f"is in a pool of {len(designs.pools[group])}"
        else:
            continue
        out.append((name, f"{group}-{index}", why))
    return out


BUDGET = 60000   # steps of the search per connected part of a group, before it settles for the best found


def parts(nodes, adj):
    """The connected parts of a graph, each sorted, in order."""
    seen, out = set(), []
    for n in sorted(nodes):
        if n in seen:
            continue
        part, todo = [], [n]
        seen.add(n)
        while todo:
            m = todo.pop()
            part.append(m)
            for o in adj.get(m, ()):
                if o not in seen:
                    seen.add(o)
                    todo.append(o)
        out.append(sorted(part))
    return out


def assign(nodes, cliques, k, held=None, start=None, removable=None, budget=BUDGET):
    """The cheapest way to give each of `nodes` one of `k` voices so that no
    two of a clique (a scene's speakers) share one. `held` nodes keep their
    voice. With `removable` (node -> how much it says), a node may instead
    be taken out, given a voice of its own: the fewest are, and of equal
    counts those who say the most. Without it nobody is, and with `start`
    (node -> voice now) the fewest are moved. Returns (voices, removed,
    proven): voices is None when there is no way; proven is False when the
    budget ran out, and the answer is then the best found, not surely the
    least. Search: the most constrained node first, each voice then removal,
    cut off when it cannot beat the best."""
    held, start = held or {}, start or {}
    adj = collections.defaultdict(set)
    for clique in cliques:
        for a in clique:
            adj[a].update(c for c in clique if c != a)
    of = collections.defaultdict(list)
    for i, clique in enumerate(cliques):
        for n in clique:
            of[n].append(i)
    order = sorted(nodes)
    symmetric = not held and not start   # then voices are interchangeable: try only those in use and one new
    best = {"cost": None, "voices": None, "removed": None}
    left = {"steps": budget}
    voices, removed = {}, set()
    clash = set()   # held on one voice in one scene: each keeps it or is taken out, and not both can keep it
    for clique in cliques:
        on = collections.defaultdict(list)
        for n in clique:
            if n in held:
                on[held[n]].append(n)
        clash.update(n for same in on.values() if len(same) > 1 for n in same)
    if clash and removable is None:
        return None, set(), True
    for n in order:
        if n in held and n not in clash:
            voices[n] = held[n]

    def lower():
        """Removals still needed at least: how far over the pool scenes
        that share nobody are, the worst first."""
        over = sorted(((sum(1 for n in c if n not in removed) - k, c) for c in cliques), key=lambda x: -x[0])
        need, taken = 0, set()
        for excess, clique in over:
            if excess <= 0:
                break
            if taken.isdisjoint(clique):
                need += excess
                taken.update(clique)
        return need

    def open_voices(n):
        return [c for c in range(k) if all(voices.get(m) != c for m in adj[n])]

    def step(count, extra):
        if left["steps"] <= 0:
            return
        left["steps"] -= 1
        todo = [n for n in order if n not in voices and n not in removed]
        if not todo:
            if best["cost"] is None or (count, extra) < best["cost"]:
                best.update(cost=(count, extra), voices=dict(voices), removed=set(removed))
            return
        need = lower()
        if best["cost"] is not None:
            if count + need > best["cost"][0]:
                return
            if count + need == best["cost"][0]:   # no fewer, then: can who is left say more than the best's?
                most = sorted((removable.get(n, 0) for n in todo), reverse=True)[:need] if removable is not None else []
                if extra - sum(most) >= best["cost"][1]:
                    return
        elif removable is None and need:
            return
        n = min(todo, key=lambda n: (len(open_voices(n)), -len(adj[n]), n))
        choices = open_voices(n)
        if n in held:
            choices = [c for c in choices if c == held[n]]
        elif symmetric:
            used = max(voices.values(), default=-1)
            choices = [c for c in choices if c <= used + 1]
        elif n in start:
            choices.sort(key=lambda c: (c != start[n], c))
        for c in choices:
            voices[n] = c
            step(count, extra + (1 if n in start and c != start[n] else 0))
            del voices[n]
        if removable is not None and (best["cost"] is None or count + 1 <= best["cost"][0]):
            removed.add(n)
            step(count + 1, extra - removable.get(n, 0))
            removed.discard(n)

    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, len(order) * 4 + 1000))
    try:
        step(0, 0)
    finally:
        sys.setrecursionlimit(limit)
    if best["cost"] is None:
        return None, set(), left["steps"] > 0
    return best["voices"], best["removed"], left["steps"] > 0


def solve(scenes, designs, moves, census, base, fixed=None):
    """The pins and what is left. `base` is voices.json's moss section built
    with no pins. `fixed` (cast_voices.yaml) is speaker -> (group, index):
    a character with a name in it starts on that voice and is never moved.
    Returns (pins, before, after): pins is speaker -> (group, index);
    before and after list (scene, group, {voice index: characters}) for
    every scene where a voice is shared."""
    fixed = fixed or {}
    names = set().union(*scenes.values()) if scenes else set()
    info = pooled(names, designs, moves, census)
    start, members, held = {}, collections.defaultdict(set), {}
    for name, (who, group) in sorted(info.items()):
        pool = designs.pools[group]
        voice = base.get(name) or casting.pick(pool, name)
        if voice not in pool:
            continue
        start.setdefault((group, who), pool.index(voice))
        members[(group, who)].add(name)
        if name in fixed and fixed[name][0] == group and fixed[name][1] < len(pool):
            held.setdefault((group, who), fixed[name][1])
    was = dict(start)   # where cast.py puts each with no pin of either kind
    start.update(held)
    weight = collections.defaultdict(lambda: collections.defaultdict(int))
    cast_of = {}   # scene -> group -> characters
    for scene, speakers in scenes.items():
        by_group = collections.defaultdict(set)
        for name in speakers:
            if name in info and (info[name][1], info[name][0]) in start:
                by_group[info[name][1]].add((info[name][1], info[name][0]))
        cast_of[scene] = by_group
        for group, chars in by_group.items():
            # a scene the pool can cover outweighs any number that must double up whatever is done
            w = CLEARABLE if len(chars) <= len(designs.pools[group]) else 1
            for a in chars:
                for b in chars:
                    if a != b:
                        weight[a][b] += w
    final = dict(start)
    for group in sorted({g for g, _ in start}):
        nodes = [n for n in start if n[0] == group]
        free = [n for n in nodes if n not in held]
        k = len(designs.pools[group])
        final.update(colour(free, weight, {n: start[n] for n in nodes}, k))
        cliques = [sorted(by[group]) for by in cast_of.values() if len(by.get(group, ())) > 1]
        if not any(len({final[n] for n in c}) < len(c) for c in cliques) or any(len(c) > k for c in cliques):
            continue   # nothing shared, or a scene no casting can cover: the quick pass's answer stands
        adj = collections.defaultdict(set)
        for c in cliques:
            for a in c:
                adj[a].update(c)
        for part in parts(adj, adj):   # the quick pass got stuck where a clean casting may exist: search for it
            mine = [c for c in cliques if c[0] in set(part)]
            if not any(len({final[n] for n in c}) < len(c) for c in mine):
                continue
            found, _, _ = assign(part, mine, k, {n: held[n] for n in part if n in held}, {n: start[n] for n in part})
            if found:
                final.update(found)

    def shared(voices):
        out = []
        for scene, by_group in sorted(cast_of.items(), key=str):
            for group, chars in sorted(by_group.items()):
                on = collections.defaultdict(list)
                for c in sorted(chars):
                    on[voices[c]].append(c[1])
                if any(len(v) > 1 for v in on.values()):
                    out.append((scene, group, dict(on)))
        return out

    # a held character's other names follow them here; the held name itself is cast_voices.yaml's
    pins = {name: (node[0], final[node]) for node in start if final[node] != was[node]
            for name in members[node] if name not in fixed}
    return pins, shared(start), shared(final)


def report(before, after, designs, out=print):
    out(f"scenes where two speakers share a pool voice: {len(before)} before, {len(after)} after")
    by_group = collections.Counter(group for _, group, _ in after)
    sizes = collections.defaultdict(collections.Counter)
    for _, group, on in after:
        sizes[group][sum(len(v) for v in on.values())] += 1
    if after:
        out("what is left, by group (pool size; scenes; speakers of the group in the scene: scenes):")
    for group, n in by_group.most_common():
        dist = ", ".join(f"{k}: {v}" for k, v in sorted(sizes[group].items()))
        out(f"  {group:<18} pool {len(designs.pools[group])}  {n:>4} scenes   {dist}")


RESEND = 10 ** 7   # one rendered character sent again outweighs any number of lines when choosing who gets a voice


def rendered(corpus_dir=CORPUS, lock=None, masters=None, lexicon=None, voice_ids=None):
    """speaker -> (lines, characters) of theirs that ElevenLabs has already
    been paid for on the voice they are on now: the corpus's lines whose
    request text the masters' index holds under that voice's id. Read from
    the whole corpus, whatever the casting is limited to. `voice_ids` is
    the lock with the pool voices behind it (elevenlabs_render.cast_lock)."""
    import elevenlabs_masters
    import elevenlabs_render as er
    index = Path(masters or elevenlabs_masters.ROOT) / "index.jsonl"
    if not index.exists():
        return {}
    kept = set()
    for row in index.read_text(encoding="utf-8").splitlines():
        row = json.loads(row) if row else {}
        if row.get("call") == "speech":
            kept.add((row["body"].get("voice_id"), row["body"].get("text")))
    if voice_ids is None:
        voice_ids = er.cast_lock(er.load_lock(lock or er.LOCK))
    if lexicon is None:
        import spoken_helper as sh
        lexicon = sh.Lexicon.load(REPO / "helper" / "lexicon.yaml", backend="elevenlabs")
    out, seen = {}, set()
    for path in corpus_files(corpus_dir):
        with open(path, encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                who = row.get("as") or row.get("speaker")
                if row.get("class") not in VOICED or not who or (who, row["text"]) in seen:
                    continue
                seen.add((who, row["text"]))
                text = er.spoken(row["text"], lexicon)
                if voice_ids.get(who) and (voice_ids.get(who), text) in kept:
                    lines, characters = out.get(who, (0, 0))
                    out[who] = (lines + 1, characters + len(text))
    return out


def with_changes(designs, group, size, own_names):
    """`designs` as it would be with `group`'s pool `size` voices long and
    `own_names` given voices of their own: what a remedy is checked against."""
    pool = list(designs.pools[group])
    pool += [f"{group}-{i}" for i in range(len(pool), size)]
    return SimpleNamespace(pools={**designs.pools, group: pool},
                           voice_for_speaker=lambda name: designs.voice_for_speaker(name) or (name if name in own_names else None))


def remedies(scenes, designs, moves, census, base, fixed, after, said=None, kept=None, made=()):
    """What would leave no scene sharing a voice, per group still sharing
    one: {group: [option]}, an option being {"size": the pool's, "make":
    how many of that pool's voices are still to be made, "own": [(character
    to give a voice of their own, their lines, characters of theirs already
    rendered)], "resend": those characters in all, "proven"}. From the pool
    as it is up to the size that needs nobody, a size listed only when it
    needs fewer own voices than the one before.

    The characters are the fewest that will do (assign, part by connected
    part); of equally few, those with the least already rendered (`kept`:
    speaker -> (lines, characters), which a voice of their own would send
    again), then those who say the most (`said`: speaker -> lines). `made`
    are the voices that exist (the ElevenLabs lock's names): a pool voice
    among them costs nothing, and a character among them has their voice
    already and is left out. proven is False where the search ran out of
    budget and fewer might do. A speaker `fixed` holds stays held unless
    given a voice of their own."""
    said, kept, fixed, made = said or {}, kept or {}, fixed or {}, set(made)
    info = pooled(set().union(*scenes.values()) if scenes else set(), designs, moves, census)
    out = {}
    for group in sorted({g for _, g, _ in after}):
        names = {n for n, (_, g) in info.items() if g == group and n not in made and info[n][0] not in made}
        who = {n: (group, info[n][0]) for n in names}   # a node, as solve names it
        cliques = sorted({tuple(sorted({who[n] for n in speakers & names})) for speakers in scenes.values()})
        cliques = [c for c in cliques if len(c) > 1]
        lines, resend = collections.Counter(), collections.Counter()
        for n in names:
            lines[who[n]] += said.get(n, 0)
            resend[who[n]] += kept.get(n, (0, 0))[1]
        worth = {c: lines[c] - RESEND * resend[c] for c in set(who.values())}
        adj = collections.defaultdict(set)
        for c in cliques:
            for x in c:
                adj[x].update(c)
        now = designs.pools[group]
        options, size, fewest = [], len(now), None
        most = max([len(c) for c in cliques] + [0])   # a pool past the fullest scene changes nothing
        while fewest != 0 and size <= max(most, len(now)):
            held = {who[n]: v[1] for n, v in sorted(fixed.items()) if n in names and v[0] == group and v[1] < size}
            own, proven = set(), True
            for part in parts(adj, adj):
                inside = set(part)
                _, gone, sure = assign(part, [c for c in cliques if c[0] in inside], size,
                                       {n: held[n] for n in part if n in held}, removable=worth)
                own |= gone
                proven = proven and sure
            if fewest is None or len(own) < fewest:
                pool = list(now) + [f"{group}-{i}" for i in range(len(now), size)]
                options.append({"size": size, "make": sum(1 for v in pool if v not in made), "proven": proven,
                                "own": [(c[1], lines[c], resend[c]) for c in sorted(own, key=lambda c: (-worth[c], c))],
                                "resend": sum(resend[c] for c in own)})
                fewest = len(own)
            size += 1
        out[group] = options
    return out


def cheapest(choices):
    """Of a group's options, the one with the fewest voices still to make
    (a pool voice and an own voice count one each; one that exists counts
    nothing); of equals, the least already rendered to send again, then the
    bigger pool, since a pool voice is a stock voice and serves everyone
    after."""
    return min(choices, key=lambda o: (o["make"] + len(o["own"]), o["resend"], -o["size"]))


def advise(options, designs, out=print):
    if not options:
        return
    out("to leave none: a bigger pool, voices of their own for some, or both. Each line of a group does it,")
    out("with the fewest own voices that pool size allows. Voices to make leaves out those ElevenLabs has;")
    out("* is the line with the fewest to make, then the least already rendered to send again:")
    total, again, unsure = 0, 0, False
    for group, choices in options.items():
        now = len(designs.pools[group])
        pick = cheapest(choices)
        total += pick["make"] + len(pick["own"])
        again += pick["resend"]
        for o in choices:
            pool = f"pool of {o['size']}" + (" (as now)" if o["size"] == now else f" (+{o['size'] - now})")
            names = ", ".join(f"{c} ({n}" + (f", {r:,} rendered" if r else "") + ")" for c, n, r in o["own"])
            cost = f"{o['make'] + len(o['own'])} to make" + (f", {o['resend']:,} characters to send again" if o["resend"] else "")
            people = (f"{len(o['own'])} own: {names}" if o["own"] else "no own voices") + ("" if o["proven"] else "  (fewer may do)")
            unsure = unsure or not o["proven"]
            out(f"  {'*' if o is pick else ' '} {group:<16} {pool:<18} {cost:<12} {people}")
    out(f"the * lines: {total} voices to make in all" + (f", {again:,} characters to send again" if again else "")
        + " (a number after a name is their lines)"
        + ("; where marked, the search was cut short and fewer may do" if unsure else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--corpus", default=str(CORPUS))
    ap.add_argument("--census", default=str(CENSUS))
    ap.add_argument("--out", default=str(cast.PINS))
    ap.add_argument("--fixed", default=str(cast.FIXED), help="speaker: pool voice, kept by hand; never moved")
    ap.add_argument("--lock", default=None, help="the ElevenLabs voice lock: the voices that exist")
    ap.add_argument("--masters", default=None, help="the kept ElevenLabs replies: the lines already rendered")
    ap.add_argument("--source", action="append", default=[], metavar="missions[/rov]",
                    help="only this part of the corpus (repeatable); all of it without")
    ap.add_argument("--dry-run", action="store_true", help="report only; write nothing")
    args = ap.parse_args(argv)
    designs = designs_module.load_default(groups=set(casting.POOLS))
    moves = cast.load_moves()
    census = json.loads(Path(args.census).read_text(encoding="utf-8")) if Path(args.census).exists() else {}
    scenes = scenes_of(args.corpus, args.source)
    if not scenes:
        raise SystemExit(f"no extracted corpus under {args.corpus}; run make corpus")
    fixed = cast.load_fixed(args.fixed)
    import elevenlabs_render as er
    lock = er.load_lock(args.lock or er.LOCK)
    on_now = er.pool_of()
    kept = rendered(args.corpus, masters=args.masters, voice_ids=er.Voices(lock, on_now))
    stay = {name: cast.pool_voice(on_now(name), name, cast.VOICES.name) for name in kept if on_now(name)}
    holds = {**stay, **fixed}   # a rendered speaker stays on the voice it was rendered on, unless the file says otherwise
    base = cast.build(designs, moves, pins={})["moss"]
    pins, before, after = solve(scenes, designs, moves, census, base, holds)
    if args.source:
        print(f"scenes of {', '.join(args.source)} only: {len(scenes)}")
    report(before, after, designs)
    print(f"{len(pins)} speakers moved to another voice of their pool")
    advise(remedies(scenes, designs, moves, census, base, holds, after, lines_of(args.corpus, args.source), kept, lock),
           designs)
    if stay:
        print(f"{len(stay)} speakers kept on their voice because lines of theirs are rendered on it "
              f"({sum(kept[n][1] for n in stay):,} characters)")
    for name in sorted(set(stay) & set(fixed)):
        if stay[name] != fixed[name]:
            print(f"  {Path(args.fixed).name} puts {name} on {'-'.join(map(str, fixed[name]))}: the {kept[name][0]} lines "
                  f"({kept[name][1]:,} characters) rendered on {'-'.join(map(str, stay[name]))} would be sent again")
    lost = unheld(fixed, designs, moves, census)
    if fixed:
        print(f"{len(fixed) - len(lost)} speakers kept on their voice by {Path(args.fixed).name}")
    for name, voice, why in lost:
        print(f"  {Path(args.fixed).name}: {name} is not kept on {voice}: {name} {why}")
    if args.dry_run:
        return 0
    held = cast.hold({name: stay[name] for name in stay if name not in fixed}, args.fixed)
    if held:
        print(f"{Path(args.fixed).name}: {len(held)} rendered speakers added, to stay where they are: {', '.join(held)}")
    cast.write_pins(pins, args.out)
    cast.VOICES.write_text(cast.render(), encoding="utf-8")
    print(f"wrote {Path(args.out).name} and {cast.VOICES.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
