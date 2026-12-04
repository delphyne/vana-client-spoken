#!/usr/bin/env python3
"""Which of an event's start parameters change what is said, read from the event's bytecode.

    .venv/bin/python -I tools/event_options.py 108:3 126:63 ...     one line a parameter, then JSON options
    .venv/bin/python -I tools/event_options.py --json 108:3
    .venv/bin/python -I tools/event_options.py --file scenes.txt --map > event-options.json
                    the scenes named in a file (ZONE:EVENT a line), as {"zone:event": {"params": [{param (from
                    0), values: [{value, says}]}]}} for those with a parameter that matters: what vana-client-mod-dev-utils' `make catalogue` asks for, so that its cutscene
                    browser can ask which option to play

A server starts an event with up to eight numbers. The script copies them out of Z2..Z9 (work variables 0x1002
to 0x1009; parameter 1 is Z2) and tests them with IF. Where the two sides of such a test lead to different
lines, the parameter is an option of the scene: something a cutscene browser has to ask about, and something a
script reader has to know to say which lines a player hears. LandSandBoat's scripts say what value they pass
(`{[7] = isLionGhost}`) but not what it does; this says what it does.

For each test of a parameter (directly, or of a local it was copied to) against a number: the lines first
reached when it holds and when it does not. A parameter's values are the numbers that make its tests come out
differently, plus one that none of the tests names ("otherwise") where that is a different outcome again. The options are every combination of the parameters' values, each
with the lines that tell it apart, up to LIMIT combinations.

An IF's kind of test is the low four bits of its sixth byte: the retail client's handler (FUN_100afd10 in
FFXiMain.dll) switches on `byte & 0xf` and reads nothing else of it, so 0x80, which about a quarter of the game's
tests carry, is 0 (equal) and 0x81 is 1 (not equal). With A the operand at byte 1 and B the one at byte 3, the
test holds (the event goes on to the next instruction instead of jumping) when, as that function decompiles:

    0  A == B        2  A > B         4  A >= B        6, 9  A & B is not 0       8   A and B are not both 0
    1  A != B        3  A < B         5  A <= B        7     A != B               10  B has a bit A lacks

and every kind is followed here, the sizes as signed numbers as the client compares them. A test is kept as what
it asks of the parameter (KINDS below): the parameter may be either operand, so `5 > parameter` is kept as
"less than 5". A parameter's values are then one for each different way its tests can come out: the numbers
tested for equality, the two sides of each size (4 and 5 for "less than 5"), 0 and the bits for a test of bits.
Not followed: kind 10 with the parameter as B, and kind 8 against a number that is not 0 (it always holds).

What it does not see: a parameter used in arithmetic or as a table index before it is tested, a test against
another variable, and anything the server sends in mid-event (an update's answer lands in the same variables;
LandSandBoat mostly sends none, so what the event was started with stands).
"""

import argparse
import itertools
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import xidat  # noqa: E402
import xievent  # noqa: E402

PARAM_BASE, PARAMS = 0x1002, 8
IF, MOV, CALL, RETURN = 0x02, 0x03, 0x1A, 0x1B
EQUAL, NOT_EQUAL = 0, 1
KIND = 0x0F                # the bits of an IF's sixth byte that say what it tests (FUN_100afd10: `& 0xf`)
# What a test asks of the parameter, as a test's "kind" says it ("==" when a test has none): how it is written,
# whether a value passes, and the values that show both ways it can come out.
KINDS = {
    "==": (lambda v, n: v == n, lambda n: [n]),
    ">": (lambda v, n: v > n, lambda n: [n, n + 1]),
    "<": (lambda v, n: v < n, lambda n: [n - 1, n]),
    ">=": (lambda v, n: v >= n, lambda n: [n - 1, n]),
    "<=": (lambda v, n: v <= n, lambda n: [n, n + 1]),
    "has a bit of": (lambda v, n: v & n != 0, lambda n: [0, n]),
    "lacks a bit of": (lambda v, n: n & ~v != 0, lambda n: [0, n]),
}
# (kind, the parameter is operand A) -> (what is asked of the parameter, whether the test holds when that is so)
ASKS = {(0, True): ("==", True), (0, False): ("==", True), (1, True): ("==", False), (1, False): ("==", False),
        (7, True): ("==", False), (7, False): ("==", False),
        (2, True): (">", True), (2, False): ("<", True), (3, True): ("<", True), (3, False): (">", True),
        (4, True): (">=", True), (4, False): ("<=", True), (5, True): ("<=", True), (5, False): (">=", True),
        (6, True): ("has a bit of", True), (6, False): ("has a bit of", True),
        (9, True): ("has a bit of", True), (9, False): ("has a bit of", True),
        (10, True): ("lacks a bit of", True)}


def signed(n):
    """An immediate as the client compares it: a signed 32-bit number."""
    return n - (1 << 32) if n >= 1 << 31 else n


def passes(test, value):
    """Whether a value the server sends (unsigned) passes a test, compared as the client does (signed)."""
    return KINDS[test.get("kind", "==")][0](signed(value), signed(test["value"]))
LIMIT = 8


def clean(text):
    return re.sub(r"\s+", " ", re.sub(r"\x7f.|[\x00-\x06\x08-\x1f]", " ", (text or "").replace("\x07", " / "))).strip()


def param_of(ref, alias):
    """The parameter (0 to 7) a variable reference stands for, or None."""
    if PARAM_BASE <= ref < PARAM_BASE + PARAMS:
        return ref - PARAM_BASE
    return alias.get(ref)


def reachable(block, cs):
    """Every instruction the event can reach, by offset."""
    code, seen, work = block["code"], {}, [(block["events"][cs], ())]
    done = set()
    while work:
        pos, stack = work.pop()
        if (pos, stack) in done or pos >= len(code):
            continue
        done.add((pos, stack))
        ins = xievent.decode(code, pos)
        seen[pos] = ins
        if ins.op == CALL and len(stack) < 8:
            work.append((ins.u16(1), stack + (ins.end,)))
        elif ins.op == RETURN and stack:
            work.append((stack[-1], stack[:-1]))
        else:
            for kind, arg in ins.flow():
                if kind == "next":
                    work.append((ins.end, stack))
                elif kind in ("jump", "call"):
                    work.append((arg, stack))
    return seen


def first_lines(block, start, texts, limit=2):
    """The first messages reached from `start` (offsets), in the order of the code."""
    code, found, seen, work = block["code"], [], set(), [start]
    while work:
        pos = work.pop()
        if pos in seen or pos >= len(code):
            continue
        seen.add(pos)
        ins = xievent.decode(code, pos)
        if ins.op in xievent.MESSAGE_OPS and texts.get(pos):
            found.append(pos)
            continue
        if ins.op == RETURN:
            continue
        for kind, arg in ins.flow():
            if kind == "next":
                work.append(ins.end)
            elif kind in ("jump", "call"):
                work.append(arg)
    return sorted(found)[:limit]


def tests(block, cs, texts):
    """[{"param", "kind", "value", "holds": [text], "else": [text]}] for each IF on a parameter whose sides
    differ: `holds` is what is said when the parameter is `kind` the value ("==", "<", "has a bit of": KINDS),
    `else` when it is not. A test of equality has no "kind"."""
    imm = block["imm"]
    instrs = reachable(block, cs)
    alias = {}
    for ins in instrs.values():                 # a local a parameter is copied to stands for it
        if ins.op == MOV and PARAM_BASE <= ins.u16(3) < PARAM_BASE + PARAMS and ins.u16(1) < 0x800:
            alias[ins.u16(1)] = ins.u16(3) - PARAM_BASE
    out = []
    for pos in sorted(instrs):
        ins = instrs[pos]
        if ins.op != IF:
            continue
        kind = ins.data[5] & KIND
        a, b = ins.u16(1), ins.u16(3)
        first = True
        param, value = param_of(a, alias), xidat.resolve_ref(imm, ins.data[3], ins.data[4])
        if param is None:
            first = False
            param, value = param_of(b, alias), xidat.resolve_ref(imm, ins.data[1], ins.data[2])
        if param is None or value is None:
            continue
        if kind == 8 and value == 0:               # "not both 0" against 0: the parameter is not 0
            asks, when = "==", False
        elif (kind, first) in ASKS:
            asks, when = ASKS[kind, first]
        else:
            continue
        yes, no = first_lines(block, ins.end, texts), first_lines(block, ins.u16(6), texts)
        if not when:
            yes, no = no, yes
        if yes != no:
            # a number tested for equality stays as the server would send it (4294967295 for -1); a size is
            # kept signed, as the client compares it
            row = {"param": param, "value": value} if asks == "==" else \
                {"param": param, "kind": asks, "value": signed(value)}
            out.append({**row, "holds": [texts[p] for p in yes if p not in no],
                        "else": [texts[p] for p in no if p not in yes]})
    return out


def values_of(found):
    """{param: [(value, says)]}: for each parameter, a value for each different way its tests can come out,
    with the first line that tells it. The values each test is about come first, in order, then the numbers
    beside them, the smallest number none of them is ("otherwise") and every tested bit at once; of two that
    every test treats alike, the first is kept. A value says
    the first line of a test it passes, or, passing none, of a test it fails."""
    by_param = {}
    for t in found:
        by_param.setdefault(t["param"], []).append(t)
    out = {}
    for p in sorted(by_param):
        ts = by_param[p]
        named = sorted({v for t in ts for v in KINDS[t.get("kind", "==")][1](t["value"]) if v >= 0})   # sendable
        other = next(n for n in itertools.count() if n not in named)
        # what several tests can only tell together: the numbers beside each (above a size and not the number
        # another test names), and every tested bit at once
        bits = 0
        for t in ts:
            if "bit" in t.get("kind", "=="):
                bits |= t["value"]
        beside = sorted({n for v in named for n in (v - 1, v + 1) if n >= 0} | {other, bits})
        seen, values = set(), []
        for v in named + [n for n in beside if n not in named]:
            outcome = tuple(passes(t, v) for t in ts)
            if outcome in seen:
                continue
            seen.add(outcome)
            if any(outcome):
                says = next((t["holds"][0] for t, ok in zip(ts, outcome) if ok and t["holds"]), "")
            else:
                says = next((t["else"][0] for t in ts if t["else"]), "")
            values.append((v, says))
        out[p] = values
    return out


def choices(found):
    """[{"param", "values": [{"value", "says"}]}] for each parameter that matters: a value for each way its
    tests can come out (values_of), each with the first line it leads to where a test tells."""
    return [{"param": p, "values": [{"value": v, "says": says} for v, says in values]}
            for p, values in values_of(found).items()]


def options(found, limit=LIMIT):
    """(params, options): the parameters that matter, and [{"params": [8 numbers trimmed], "label"}] for every
    combination of their values, or None when there are more than `limit`."""
    values = values_of(found)
    params = sorted(values)
    combos = list(itertools.product(*([(p, v, says) for v, says in values[p]] for p in params))) if params else []
    if not combos or len(combos) > limit:
        return params, None
    out = []
    for combo in combos:
        row = [0] * PARAMS
        for p, v, _ in combo:
            row[p] = v
        while row and row[-1] == 0:
            row.pop()
        label = "; ".join(f"parameter {p + 1} = {v}" + (f": \"{text[:44]}{'...' if len(text) > 44 else ''}\"" if text else "")
                          for p, v, text in combo)
        out.append({"params": row, "label": label})
    return params, out


def scene(client, zone, cs, cache=None):
    """{"zone", "event", "tests", "params", "options"} for one event, over every block that speaks in it."""
    cache = {} if cache is None else cache
    if zone not in cache:
        cache[zone] = (list(client.event_blocks(zone)), client.npcs(zone), client.dialog_bytes(zone))
    blocks, names, strs = cache[zone]
    rows = list(xievent.renamed_lines(blocks, cs, names, strs, zone, []))
    found = []
    for block in blocks:
        texts = {r["offset"]: clean(r["text"]) for r in rows if r["block_actor"] == block["actor"]}
        if cs in block["events"] and texts:
            found += tests(block, cs, texts)
    params, opts = options(found)
    return {"zone": zone, "event": cs, "tests": found, "params": params, "options": opts}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenes", nargs="*", metavar="ZONE:EVENT")
    ap.add_argument("--file", help="more scenes, ZONE:EVENT a line")
    ap.add_argument("--map", action="store_true", help='print {"zone:event": options} for the scenes that have options')
    ap.add_argument("--client", default=str(xidat.CLIENT_DEFAULT))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    client = xidat.Client(args.client)
    wanted = list(args.scenes)
    if args.file:
        wanted += [line.strip() for line in Path(args.file).read_text().splitlines() if line.strip()]
    out, cache, failed = [], {}, 0
    for s in wanted:
        try:
            out.append(scene(client, *(int(n) for n in s.split(":")), cache))
        except Exception as e:   # an event the decoder cannot walk, a zone with no file: one must not cost the rest
            failed += 1
            print(f"{s}: not read ({type(e).__name__}: {e})", file=sys.stderr)
    if args.map:
        found = {f"{s['zone']}:{s['event']}": {"params": choices(s["tests"])} for s in out if s["tests"]}
        print(json.dumps(found, ensure_ascii=False, indent=0, sort_keys=True))
        print(f"{len(found)} of {len(wanted)} scenes have options; {failed} not read", file=sys.stderr)
        return 0
    if args.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0
    for s in out:
        print(f"{s['zone']}:{s['event']}: " + ("no parameter changes what is said" if not s["params"] else
              "parameters " + ", ".join(str(p + 1) for p in s["params"])))
        for t in s["tests"]:
            print(f"  parameter {t['param'] + 1} {t.get('kind', '==')} {t['value']}: {t['holds'][:1] or '(nothing more)'}  otherwise: "
                  f"{t['else'][:1] or '(nothing more)'}")
        if s["params"] and s["options"] is None:
            print("  too many combinations to list as options")
    return 0


if __name__ == "__main__":
    sys.exit(main())
