#!/usr/bin/env python3
"""A scene as the scripts a player can actually hear, for speech engines that read a line by what is around it.

A scene's lines are every branch's: after a menu each answer has its own lines, and one line may have several
wordings chosen by an earlier answer. Read straight through, that is a script nobody ever hears. `scripts`
splits it where the event's code forks:

    the lines up to the fork                                   one script, which stops there
    for each way on: the last line before the fork again (a "rewind", so the branch is read as following it),
        the player's answer when the fork is a menu (a "response"), then that way's lines up to where the
        ways rejoin                                            one script each
    the lines from where they rejoin                           a new script

A script is a list of items {"role": "line" | "rewind" | "response", "line": the line's number or None,
"speaker", "text"}. Only "line" items are new audio to keep; the other two are there to be read, and whatever
audio an engine makes of them is spare.

The forks come from the event's bytecode (xievent): the graph of which message can follow which, and for each
fork the message every way reaches again (its immediate post-dominator). A menu's ways are matched to its
answers by the `IF result == n` each way passes, n counting the answers from 0 (seen in Ceizak 261:34, where
the three answers compare with 0, 1 and 2).
"""

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import xidat  # noqa: E402
import xievent  # noqa: E402

START, END = "start", "end"
MENU_RESULT = 0x1000        # the variable a menu's answer is tested in
IF, CALL, RETURN = 0x02, 0x1A, 0x1B
STACK_LIMIT = 16


def menu_answers(raw):
    """A menu's answers from its text: "Question?<07><0b>First<07>Second" -> ["First", "Second"]."""
    parts = re.sub(r"\x7f.", "", raw or "").split("\x07")[1:]
    return [re.sub(r"[\x00-\x1f]", "", p).strip() for p in parts]


def message_graph(block, cs):
    """Which message can follow which in one block's event: {node: [(next node, answer)]}, the nodes being
    START, END and the offsets of message instructions. `answer` is the number a menu's result was found
    equal to on the way there, or None."""
    code, imm = block["code"], block["imm"]
    graph = {}

    def following(first, origin):
        found, seen, work = {}, set(), [(first, (), None)]
        while work:
            pos, stack, answer = work.pop()
            if (pos, stack, answer) in seen:
                continue
            seen.add((pos, stack, answer))
            if pos >= len(code):
                found.setdefault(END, answer)
                continue
            ins = xievent.decode(code, pos)
            if ins.op in xievent.MESSAGE_OPS and pos != origin:
                found.setdefault(pos, answer)
                continue
            if ins.op == CALL and len(stack) < STACK_LIMIT:
                work.append((ins.u16(1), stack + (ins.end,), answer))
                continue
            if ins.op == RETURN and stack:
                work.append((stack[-1], stack[:-1], answer))
                continue
            for kind, arg in ins.flow():
                if kind == "next":
                    taken = answer
                    if ins.op == IF and answer is None and ins.u16(1) == MENU_RESULT and ins.data[5] == 0:
                        taken = xidat.resolve_ref(imm, ins.data[3], ins.data[4])
                    work.append((ins.end, stack, taken))
                elif kind in ("jump", "call"):
                    work.append((arg, stack, answer))
                elif kind in ("end", "return"):
                    found.setdefault(END, answer)
        return sorted(found.items(), key=lambda kv: (kv[0] == END, kv[0] if kv[0] != END else 0))

    todo = [START]
    while todo:
        node = todo.pop()
        if node in graph or node == END:
            continue
        graph[node] = following(block["events"][cs] if node == START else node, None if node == START else node)
        todo += [n for n, _ in graph[node]]
    return graph


def rejoin(graph):
    """For each node, the node every way on from it reaches again (END when none does sooner)."""
    nodes = list(graph) + [END]
    after = {n: set(nodes) for n in nodes}      # post-dominators, itself included
    after[END] = {END}
    changed = True
    while changed:
        changed = False
        for n in graph:
            nexts = [s for s, _ in graph[n]] or [END]
            new = {n} | set.intersection(*(after[s] for s in nexts))
            if new != after[n]:
                after[n], changed = new, True
    out = {}
    for n in graph:
        later = after[n] - {n}
        # the nearest: the one all the others also come after
        out[n] = next((c for c in later if after[c] == later), END)
    return out


def scripts(rows, lines, blocks, cs, zone=None):
    """The scene's scripts (see the module's text). `rows` are the decoder's for the scene, `lines` the voiced
    lines made of them (each with `sources` naming its text ids), `blocks` the zone's event blocks. `lines`
    may be a whole pack's: only those with a source in this scene (`zone`, when given, and event `cs`) are
    scripted, and a line's number is its place in `lines`."""
    by_text, here = {}, set()
    for n, line in enumerate(lines):
        for source in line.get("sources", ()):
            if source.get("event") == cs and (zone is None or source.get("zone") == zone):
                here.add(n)
                if n not in by_text.setdefault(source.get("text_id"), []):
                    by_text[source.get("text_id")].append(n)
    row_at = {(r["block_actor"], r["offset"]): r for r in rows
              if r.get("event", cs) == cs and (zone is None or r.get("zone", zone) == zone)}
    out, placed = [], set()

    def item(n, role="line"):
        return {"role": role, "line": n if role == "line" else None, "of": n,
                "speaker": lines[n]["speaker"], "text": lines[n]["text"]}

    def add(script, n):
        script.append(item(n, "line" if n not in placed else "rewind"))
        placed.add(n)

    def last_spoken(script):
        return next((i for i in reversed(script) if i["role"] != "response"), None)

    for block in blocks:
        if cs not in block["events"] or not any(a == block["actor"] for a, _ in row_at):
            continue
        graph = message_graph(block, cs)
        merge = rejoin(graph)
        walked = set()

        def branch_head(script):
            before = last_spoken(script)
            return [dict(before, role="rewind", line=None)] if before else []

        def walk(node, stop, script):
            """Follow the graph from `node` until `stop`, filling `script`; returns the script still open."""
            while node not in (stop, END) and node not in walked:
                walked.add(node)
                row = row_at.get((block["actor"], node)) if node != START else None
                mine = by_text.get(row["text_id"], []) if row else []
                if len(mine) == 1:
                    add(script, mine[0])
                elif len(mine) > 1:               # one line, several wordings: each is a branch of its own
                    head = branch_head(script)
                    for n in mine:
                        out.append(head + [item(n, "line" if n not in placed else "rewind")])
                        placed.add(n)
                    script = []
                    out.append(script)
                nexts = graph.get(node, [])
                if len(nexts) <= 1:
                    node = nexts[0][0] if nexts else END
                    continue
                answers = menu_answers(row["text"]) if row and row["kind"] == "menu" else []
                head, join = branch_head(script), merge[node]
                for nxt, answer in nexts:
                    if nxt == join:
                        continue                  # this way says nothing before the ways rejoin
                    branch = list(head)
                    if isinstance(answer, int) and 0 <= answer < len(answers):
                        branch.append({"role": "response", "line": None, "of": None, "speaker": "",
                                       "text": answers[answer]})
                    out.append(branch)
                    walk(nxt, join, branch)
                script = []
                out.append(script)
                node = join
            return script

        first = []
        out.append(first)
        walk(START, END, first)
    for n in sorted(here):                        # a line the graph did not place still gets said, alone
        if n not in placed:
            out.append([item(n)])
    return [s for s in out if any(i["role"] == "line" for i in s)]


def scene_scripts(client, zone, event, rows, lines):
    return scripts(rows, lines, list(client.event_blocks(zone)), event, zone)
