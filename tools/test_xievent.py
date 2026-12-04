"""Tests for the event bytecode disassembler, on synthetic bytecode so no
client install is needed. Run with:

    python3 -I -m unittest discover -s tools -p 'test_*.py'
"""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import xievent  # noqa: E402
from xievent import DecodeError, decode, disassemble, walk_reachable  # noqa: E402

END, EXIT, GOTO, CALL, RET, SAY, WAIT = b"\x00", b"\x21", b"\x01", b"\x1a", b"\x1b", b"\x1d", b"\x23"


def u16(v):
    return v.to_bytes(2, "little")


def IF(cond, else_to):
    return b"\x02" + u16(0x8000) + u16(0x8001) + bytes([cond]) + u16(else_to)


class SizeTable(unittest.TestCase):
    def test_json_matches_rules(self):
        table = json.loads(xievent.OPCODES_JSON.read_text())["opcodes"]
        multi = {int(k, 16) for k, v in table.items() if len(v["sizes"]) > 1}
        ruled = set(xievent.VARIABLE) | set(xievent.ALWAYS)
        self.assertEqual(multi - ruled, set(), "multi-size opcodes without a rule")
        for op in xievent.VARIABLE:
            self.assertIn(f"0x{op:02X}", table, "VARIABLE rule for an opcode XiEvents has no page for")
        self.assertEqual({int(k, 16) for k, v in table.items() if not v["sizes"]}, {0xCA, 0xCB})

    def test_fixed_sizes(self):
        self.assertEqual(decode(SAY + u16(0x8003)).size, 3)
        self.assertEqual(decode(b"\x2b" + b"\xf0\xff\xff\x7f" + u16(0x8000)).size, 7)
        self.assertEqual(decode(b"\x49" + b"\xf0\xff\xff\x7f" + u16(0x8000)).size, 7)
        self.assertEqual(decode(b"\xb0" + bytes(11)).size, 12)
        self.assertEqual(decode(b"\xc4" + bytes(11)).size, 12, "0xC4 is 12 despite the page saying 11")
        self.assertEqual(decode(b"\x5b" + bytes(16)).size, 15)

    def test_sub_case_sizes(self):
        self.assertEqual(decode(b"\x1f\x00" + bytes(6)).size, 8)
        self.assertEqual(decode(b"\x1f\x01").size, 2)
        self.assertEqual(decode(b"\xb4\x13" + bytes(18)).size, 20)
        self.assertEqual(decode(b"\xb4\x14" + bytes(10)).size, 12)
        self.assertEqual(decode(b"\x60\x07").size, 2, "DEFAULT covers unlisted sub-cases")

    def test_errors(self):
        with self.assertRaises(DecodeError) as cm:
            decode(b"\xff")
        self.assertIn("unknown opcode", str(cm.exception))
        with self.assertRaises(DecodeError) as cm:
            decode(b"\xca")
        self.assertIn("deprecated", str(cm.exception))
        with self.assertRaises(DecodeError) as cm:
            decode(b"\x5c\xb0\x00\x00")
        self.assertIn("sub-case 0xb0", str(cm.exception))
        with self.assertRaises(DecodeError) as cm:
            decode(SAY + b"\x00", 0)
        self.assertIn("overruns", str(cm.exception))
        with self.assertRaises(DecodeError):
            decode(b"\x9d\x0e" + bytes(8))  # size decided at run time


class Flow(unittest.TestCase):
    def test_if_else_is_absolute(self):
        ins = decode(b"\x10\x10" + IF(0, 0x4B02), 2)
        self.assertEqual(ins.flow(), [("next", None), ("jump", 0x4B02)])

    def test_terminators_and_jumps(self):
        self.assertEqual(decode(END).flow(), [("end", None)])
        self.assertEqual(decode(EXIT).flow(), [("end", None)])
        self.assertEqual(decode(RET).flow(), [("return", None)])
        self.assertEqual(decode(GOTO + u16(0x20)).flow(), [("jump", 0x20)])
        self.assertEqual(decode(CALL + u16(0x20)).flow(), [("call", 0x20), ("next", None)])
        self.assertEqual(decode(b"\x3e" + bytes(4) + u16(0x30)).flow(), [("next", None), ("jump", 0x30)])
        self.assertEqual(decode(b"\x44" + bytes(2) + u16(0x30)).flow(), [("next", None), ("jump", 0x30)])
        table = decode(b"\x9d\x0a" + u16(0x100) + bytes(6)).flow()
        self.assertIn(("table", 0x100), table)
        self.assertIn(("jumptable", 0x100), decode(b"\x9d\x07" + u16(0x100) + bytes(2)).flow())


class Linear(unittest.TestCase):
    def test_walks_segment(self):
        code = SAY + u16(0x8000) + WAIT + END
        self.assertEqual([i.op for i in disassemble(code)], [0x1D, 0x23, 0x00])
        self.assertEqual([i.op for i in disassemble(code, 3, 5)], [0x23, 0x00])

    def test_reads_tables_as_code_and_fails(self):
        code = RET + u16(0x8041) + u16(0x8042)   # 41 80 42 80: 0x41 is a fixed 1-byte op, 0x80 needs 5
        with self.assertRaises(DecodeError):
            disassemble(code)


class Reachable(unittest.TestCase):
    def test_skips_table_after_return(self):
        # 9D 0A reads a table at 0x0f; the RET keeps the walk out of it.
        head = b"\x9d\x0a" + u16(0x0F) + bytes(6) + CALL + u16(0x0E)
        code = head + RET + RET + u16(0x8041) + u16(0x8042)
        self.assertEqual(len(code), 0x13)
        r = walk_reachable(code, 0)
        self.assertEqual(sorted(r.instrs), [0x0, 0xA, 0xD, 0xE])
        self.assertEqual(r.tables, {0x0F})

    def test_follows_both_if_arms_and_calls(self):
        sub = SAY + u16(0x8002) + RET                       # at 0x16
        code = (IF(0, 0x0F) + SAY + u16(0x8000) + WAIT + GOTO + u16(0x12)   # 0x00..0x0E: then arm
                + SAY + u16(0x8001)                                         # 0x0F: else arm
                + CALL + u16(0x16) + END + sub)                             # 0x12 onwards
        self.assertEqual(code.index(sub), 0x16)
        r = walk_reachable(code, 0)
        said = [i.u16(1) for i in r.listing() if i.op == 0x1D]
        self.assertEqual(said, [0x8000, 0x8001, 0x8002])

    def test_end_of_block_counts_as_end(self):
        self.assertEqual(len(walk_reachable(b"\x4d", 0).instrs), 1)          # falls off the end
        self.assertEqual(len(walk_reachable(GOTO + u16(3), 0).instrs), 1)    # jumps to len(code)
        with self.assertRaises(DecodeError) as cm:
            walk_reachable(GOTO + u16(0x200), 0)
        self.assertIn("past end", str(cm.exception))

    def test_overlap_is_an_error(self):
        # The SAY is decoded first, then the GOTO jumps into its operand.
        code = SAY + u16(0x8000) + GOTO + u16(1)
        with self.assertRaises(DecodeError) as cm:
            walk_reachable(code, 0)
        self.assertIn("inside instruction", str(cm.exception))
        self.assertIn("reached via", str(cm.exception))

    def test_exit_stops_the_walk(self):
        code = EXIT + b"\xff"
        self.assertEqual(len(walk_reachable(code, 0).instrs), 1)


def actor(v):
    return v.to_bytes(4, "little")


class Speakers(unittest.TestCase):
    NAMES = {0x1000001: "Iroha", 0x1000002: "Tenzen"}
    STRS = ["zero", "one", "two", "three"]

    def block(self, code, imm=(0, 1, 2, 3), actor=0x1000001):
        return {"actor": actor, "events": {7: 0}, "imm": tuple(imm), "code": code}

    def said(self, code, **kw):
        return [(r["speaker"], r["text"]) for r in xievent.lines(self.block(code, **kw), 7, self.NAMES, self.STRS)]

    def test_block_entity_and_named_actor(self):
        code = SAY + u16(0x8000) + b"\x2b" + actor(0x1000002) + u16(0x8001) + END
        self.assertEqual(self.said(code), [("Iroha", "zero"), ("Tenzen", "one")])

    def test_player_and_event_entity_constants(self):
        code = b"\x2b" + actor(0x7FFFFFF0) + u16(0x8000) + b"\x2b" + actor(0x7FFFFFF8) + u16(0x8001) + END
        self.assertEqual(self.said(code), [("<player>", "zero"), ("Iroha", "one")])

    def test_7a_retargets_then_resets(self):
        code = (b"\x7a\x02" + actor(0x1000002) + SAY + u16(0x8000)
                + b"\x7a\x03" + SAY + u16(0x8001) + END)
        self.assertEqual(self.said(code), [("Tenzen", "zero"), ("Iroha", "one")])

    def test_entity_is_path_state(self):
        # IF: fall through retargets to Tenzen, else arm keeps Iroha; both reach the SAY.
        code = IF(0, 0x0E) + b"\x7a\x02" + actor(0x1000002) + SAY + u16(0x8000) + END
        self.assertEqual(len(code), 0x12)
        rows = xievent.lines(self.block(code), 7, self.NAMES, self.STRS)
        self.assertEqual(sorted(r["speaker"] for r in rows), ["Iroha", "Tenzen"])

    def test_unknown_actor_and_variable_message(self):
        code = b"\x2b" + actor(0x1000099) + u16(0x8002) + SAY + u16(0x0005) + END
        rows = xievent.lines(self.block(code), 7, self.NAMES, self.STRS)
        self.assertEqual(rows[0]["speaker"], "<0x1000099>")
        self.assertEqual((rows[1]["text_id"], rows[1]["var"], rows[1]["text"]), (None, 5, None))

    def test_speakers_of_counts_spoken_lines_only(self):
        code = (b"\x2b" + actor(0x1000002) + u16(0x8000) + SAY + u16(0x8001) + b"\x2b" + actor(0x1000002) + u16(0x8002)
                + b"\x2b" + actor(0x7FFFFFF0) + u16(0x8003) + b"\x48" + u16(0x8000) + END)
        rows = xievent.lines(self.block(code), 7, self.NAMES, self.STRS)
        self.assertEqual(xievent.speakers_of(rows), {"Tenzen": 2, "Iroha": 1})

    def test_narration_and_menu(self):
        code = b"\x48" + u16(0x8000) + b"\x49" + actor(0x1000002) + u16(0x8001) + b"\x24" + u16(0x8002) + bytes(4) + END
        rows = xievent.lines(self.block(code), 7, self.NAMES, self.STRS)
        self.assertEqual([(r["kind"], r["speaker"], r["text"]) for r in rows],
                         [("narration", "", "zero"), ("narration", "", "one"), ("menu", "", "two")])


def STRING(name, var=0, sub=0):
    return b"\xb4" + bytes([sub]) + u16(var) + name.encode("cp932").ljust(16, b"\0")


def RENAME(var=0):
    return b"\xb5\x00" + u16(var)


class SharedFiles(unittest.TestCase):
    """A scene the server starts with another table is read from the shared
    file that table names (Aht Urhgan Whitegate's mission scenes, file 1000),
    with the zone's own names."""

    class Client:
        def __init__(self):
            self.read = []

        def npcs(self, zone):
            return {0x1032001: "Tenzen"}

        def dialog_bytes(self, zone):
            self.read.append(zone)
            return ["own zero", "own one"] if zone == 50 else ["shared zero", "shared one"]

        def event_blocks(self, zone):
            said = u16(0x8001) if zone == 50 else u16(0x8000)
            events = {7: 0, 8: 0} if zone == 50 else {7: 0, 9: 0}
            return [{"actor": 0x1032001, "events": events, "imm": (0, 1), "code": SAY + said + END}]

    def rows(self, targets, tables=None):
        self.client = self.Client()
        return list(xievent.event_lines(self.client, targets, tables))

    def test_a_scene_no_table_is_named_for_is_the_zones_own(self):
        rows = self.rows([(50, 7)])
        self.assertEqual([(r["speaker"], r["text"]) for r in rows], [("Tenzen", "own one")])
        self.assertNotIn("file", rows[0])
        self.assertEqual(xievent.file_of(rows[0]), 50)

    def test_a_scene_started_with_a_table_is_read_from_its_shared_file(self):
        rows = self.rows([(50, 7), (50, 9), (50, 8)], {(50, 7): {0}, (50, 9): {0}})
        self.assertEqual([(r["event"], r["zone"], r["speaker"], r["text"], xievent.file_of(r)) for r in rows], [
            (7, 50, "Tenzen", "shared zero", 1000), (9, 50, "Tenzen", "shared zero", 1000),
            (8, 50, "Tenzen", "own one", 50)], "the number both files hold is the shared file's; the zone and names stay")
        self.assertEqual(self.client.read, [1000, 50], "each file is read once")

    def test_a_scene_started_both_ways_is_read_from_both(self):
        rows = self.rows([(50, 7)], {(50, 7): {0, None}})
        self.assertEqual([(r["text"], r.get("file")) for r in rows], [("own one", None), ("shared zero", 1000)])

    def test_a_table_that_is_the_zone_is_the_zone(self):
        self.assertEqual(xievent.xidat.file_zone(50, None), 50)
        self.assertEqual(xievent.xidat.file_zone(50, 50), 50)
        self.assertEqual(xievent.xidat.file_zone(50, 0), 1000)
        self.assertEqual(xievent.xidat.file_zone(230, 12), 1012)


class FileTables(unittest.TestCase):
    """A shared file has no row in zone_dats.json: it is found by file id
    through the install's VTABLE / FTABLE."""

    def setUp(self):
        import struct
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        top = xievent.xidat.SHARED_STRINGS_NA + 2
        vtable, ftable = bytearray(top), bytearray(2 * top)
        vtable2, ftable2 = bytearray(top), bytearray(2 * top)
        vtable[xievent.xidat.SHARED_EVENTS] = 1                                    # ROM/186/95.DAT
        struct.pack_into("<H", ftable, 2 * xievent.xidat.SHARED_EVENTS, (186 << 7) | 95)
        vtable2[xievent.xidat.SHARED_STRINGS_NA] = 2                               # ROM2/3/4.DAT, from the second table
        struct.pack_into("<H", ftable2, 2 * xievent.xidat.SHARED_STRINGS_NA, (3 << 7) | 4)
        (root / "ROM2").mkdir()
        for name, data in (("VTABLE.DAT", vtable), ("FTABLE.DAT", ftable),
                           ("ROM2/VTABLE2.DAT", vtable2), ("ROM2/FTABLE2.DAT", ftable2)):
            (root / name).write_bytes(bytes(data))
        (root / "ROM/186").mkdir(parents=True)
        (root / "ROM/186/95.DAT").write_bytes(b"")
        self.client = xievent.xidat.Client(root)

    def test_a_file_id_is_its_roms_folder_and_file(self):
        self.assertEqual(self.client.file_path(xievent.xidat.SHARED_EVENTS), "ROM/186/95.DAT")
        self.assertEqual(self.client.file_path(xievent.xidat.SHARED_STRINGS_NA), "ROM2/3/4.DAT")
        self.assertIsNone(self.client.file_path(5), "no table has it")
        self.assertIsNone(self.client.file_path(10 ** 6), "past the tables' end")

    def test_a_shared_files_events_and_dialogue(self):
        self.assertEqual(self.client.zone_file(1000, "events").name, "95.DAT")
        with self.assertRaisesRegex(FileNotFoundError, "missing from the client"):
            self.client.zone_file(1000, "strings_na")
        with self.assertRaisesRegex(FileNotFoundError, "shared event file 1001 has no events"):
            self.client.zone_file(1001, "events")
        with self.assertRaisesRegex(FileNotFoundError, "has no entities"):
            self.client.zone_file(1000, "entities")


class Renames(unittest.TestCase):
    """0xB4 puts a literal in a string variable, 0xB5 names the block's
    entity with it: how Seekers of Adoulin's blank actors get their names."""
    NAMES = {0x1000001: "", 0x1000002: "", 0x1000003: "???"}
    STRS = ["zero", "one", "two", "three"]

    def block(self, code, actor=0x1000001, events=None):
        return {"actor": actor, "events": events or {7: 0}, "imm": (0, 1, 2, 3), "code": code}

    def rows(self, blocks, cs=7):
        return list(xievent.renamed_lines(blocks, cs, self.NAMES, self.STRS))

    def test_sizes(self):
        self.assertEqual(decode(STRING("Iroha")).size, 20)
        self.assertEqual(decode(RENAME()).size, 4)

    def test_a_block_names_its_own_entity(self):
        # as Ceizak event 34: each actor's block renames it, another block holds the lines
        iroha = self.block(STRING("Iroha") + RENAME() + END)
        balamor = self.block(STRING("Balamor") + RENAME() + END, actor=0x1000002)
        scene = self.block(b"\x2b" + actor(0x1000001) + u16(0x8000) + b"\x2b" + actor(0x1000002) + u16(0x8001) + END,
                           actor=0x1000003)
        rows = self.rows([scene, iroha, balamor])
        self.assertEqual([(r["speaker"], r["text"]) for r in rows], [("Iroha", "zero"), ("Balamor", "one")])
        self.assertEqual([r["renamed_from"] for r in rows], ["", ""])

    def test_own_line_after_the_rename(self):
        rows = self.rows([self.block(STRING("Iroha") + RENAME() + SAY + u16(0x8000) + END)])
        self.assertEqual(rows[0]["speaker"], "Iroha")

    def test_a_block_without_the_event_takes_no_part(self):
        other = self.block(STRING("Iroha") + RENAME() + END, events={8: 0})
        scene = self.block(b"\x2b" + actor(0x1000001) + u16(0x8000) + END, actor=0x1000003)
        rows = self.rows([scene, other])
        self.assertEqual(rows[0]["speaker"], "")
        self.assertNotIn("renamed_from", rows[0])

    def test_the_first_entry_and_the_wildcard_run_too(self):
        # the first entry runs before the event's own; 0xFFFE stands for any event
        first = STRING("Iroha") + RENAME() + END
        code = first + SAY + u16(0x8000) + END
        rows = self.rows([self.block(code, events={1: 0, 7: len(first)})])
        self.assertEqual(rows[0]["speaker"], "Iroha")
        wild = self.block(STRING("Balamor") + RENAME() + END, actor=0x1000002, events={0xFFFE: 0})
        scene = self.block(b"\x2b" + actor(0x1000002) + u16(0x8000) + END, actor=0x1000003)
        self.assertEqual(self.rows([scene, wild])[0]["speaker"], "Balamor")

    def test_at_signs_are_spaces_in_sub_0x13(self):
        rows = self.rows([self.block(STRING("Old@Man", sub=0x13) + RENAME() + SAY + u16(0x8000) + END)])
        self.assertEqual(rows[0]["speaker"], "Old Man")

    def test_the_name_is_the_variable_renamed_with(self):
        code = STRING("Iroha", var=1) + STRING("Tenzen", var=2) + RENAME(var=2) + SAY + u16(0x8000) + END
        self.assertEqual(self.rows([self.block(code)])[0]["speaker"], "Tenzen")

    def test_two_names_are_left_in_doubt(self):
        # IF: one arm names the entity Iroha, the other Tenzen
        code = IF(0, 0x1F) + STRING("Iroha") + b"\x01" + u16(0x33) + STRING("Tenzen") + RENAME() + SAY + u16(0x8000) + END
        self.assertEqual(code.index(STRING("Tenzen")), 0x1F)
        self.assertEqual(code.index(RENAME()), 0x33)
        rows = self.rows([self.block(code)])
        self.assertEqual((rows[0]["speaker"], rows[0]["rename_doubt"]), ("", ["Iroha", "Tenzen"]))

    def test_a_name_from_an_event_string_slot_is_not_in_the_dats(self):
        code = b"\xb4\x01" + u16(0) + u16(0x8000) + RENAME() + SAY + u16(0x8000) + END
        rows = self.rows([self.block(code)])
        self.assertEqual((rows[0]["speaker"], rows[0]["rename_doubt"]), ("", ["?"]))

    def test_an_empty_name_is_no_rename(self):
        rows = self.rows([self.block(STRING("") + RENAME() + SAY + u16(0x8000) + END, actor=0x1000003)])
        self.assertEqual(rows[0]["speaker"], "???")
        self.assertNotIn("renamed_from", rows[0])

    def test_a_block_that_cannot_be_walked_costs_only_itself(self):
        bad = self.block(b"\xca" + END, actor=0x1000002)        # 0xCA has no handler in the client
        good = self.block(STRING("Iroha") + RENAME() + SAY + u16(0x8000) + END)
        with self.assertRaises(DecodeError):
            self.rows([bad, good])
        undecoded = []
        rows = list(xievent.renamed_lines([bad, good], 7, self.NAMES, self.STRS, 16, undecoded))
        self.assertEqual(([r["speaker"] for r in rows], undecoded), (["Iroha"], [(16, 7)]))

    def test_a_thread_started_on_another_actor_renames_it(self):
        # Windurst Waters' event 30035: the scene's block starts entry 1 of Iroha's block, which names her "???"
        hidden, named = STRING("???") + RENAME() + END, STRING("Iroha") + RENAME() + END
        iroha = dict(self.block(END + hidden + named, actor=0x1000002, events={0xFFFF: 1 + len(hidden)}),
                     tags=[0, 1, 1 + len(hidden)])
        names = {0x1000001: "", 0x1000002: "Iroha"}
        say = b"\x2b" + actor(0x1000002) + u16(0x8000)

        def start(entry, op=0x29):
            return bytes([op, 0x10]) + actor(0x1000002) + bytes([entry])
        self.assertEqual(decode(start(1)).size, 7)

        def rows(code):
            scene = dict(self.block(code), tags=[0])
            return [(r["speaker"], r.get("renamed_from"), r.get("rename_doubt"))
                    for r in xievent.renamed_lines([scene, iroha], 7, names, self.STRS)]
        self.assertEqual(rows(start(1) + say + END), [("???", "Iroha", None)], "the list's name is who really speaks")
        self.assertEqual(rows(start(1, 0x27) + say + END), [("???", "Iroha", None)], "0x27 starts one too")
        self.assertEqual(rows(start(2) + say + END), [("Iroha", None, None)], "named as the list names her: no rename")
        self.assertEqual(rows(start(1) + say + start(2) + say + END), [("???", "Iroha", None), ("Iroha", None, None)],
                         "each line takes the name given last before it")
        self.assertEqual(rows(say + start(1) + say + start(2) + END), [("Iroha", None, None), ("???", "Iroha", None)],
                         "before the first she is as the list has her")
        self.assertEqual(rows(start(9) + say + END), [("Iroha", None, None)], "an entry the block does not have")
        # another block starts the thread: where it falls among these lines cannot be told
        other = dict(self.block(start(1) + END, actor=0x1000003), tags=[0])
        scene = dict(self.block(say + END), tags=[0])
        got = list(xievent.renamed_lines([scene, other, iroha], 7, names, self.STRS))
        self.assertEqual((got[0]["speaker"], got[0]["rename_doubt"]), ("Iroha", ["???"]))

    def test_a_cast_named_as_the_scene_starts_and_cleared_as_it_ends(self):
        # Seekers of Adoulin: the actor's own block names it, and the scene's block starts a thread that clears it
        clear = STRING("") + RENAME() + END
        own = STRING("Morimar") + RENAME() + END
        morimar = dict(self.block(own + clear, actor=0x1000002), tags=[0, len(own)])
        say = b"\x2b" + actor(0x1000002) + u16(0x8000)
        scene = dict(self.block(say + bytes([0x29, 0x10]) + actor(0x1000002) + b"\x01" + say + END), tags=[0])
        rows = list(xievent.renamed_lines([scene, morimar], 7, {0x1000001: "", 0x1000002: ""}, self.STRS))
        self.assertEqual([(r["speaker"], r.get("renamed_from")) for r in rows], [("Morimar", ""), ("", None)])
        self.assertEqual(xievent.event_renames([scene, morimar], 7), ({0x1000002: "Morimar"}, {}))

    def test_renames_follow_a_retarget(self):
        code = b"\x7a\x02" + actor(0x1000002) + STRING("Tenzen") + RENAME() + END
        self.assertEqual(xievent.renames(self.block(code), 7), {0x1000002: {"Tenzen"}})

    def test_disasm_shows_them(self):
        self.assertEqual(xievent.mnemonic(decode(STRING("Iroha"))), "STRING var=0x0000 'Iroha'")
        self.assertEqual(xievent.mnemonic(decode(RENAME(3))), "RENAME var=0x0003")


if __name__ == "__main__":
    unittest.main()
