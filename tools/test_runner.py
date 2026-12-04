"""runner.py: a scene's menu paths walked, which slots are known, and the runner's lines over the decoder's rows."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import runner  # noqa: E402


def message(text_id, speaker, text):
    return {"kind": "message", "id": text_id, "op": 43, "speaker": speaker, "speaker_id": 5 if speaker else None,
            "text": text}


def menu(menu_id, *options):
    return {"kind": "choice", "id": menu_id, "question": "?", "options": [[n, o] for n, o in enumerate(options)],
            "cursor": 0}


END = {"kind": "end", "finished": True, "frames": 9}


class FakeScene:
    """A mayor: a first menu, whose second answer opens another; `asked` is every run made."""

    def __init__(self):
        self.asked = []

    def __call__(self, zone, event, params, choices, female):
        self.asked.append((params, tuple(choices), female))
        out = [message(1, "Naillina", "Welcome, Zzplayer."), menu(10, "History", "Town", "Bye")]
        first = choices[0] if choices else 2             # unscripted: the last option
        if first == 0:
            out.append(message(2, "Naillina", "Selbina is\nold."))
        elif first == 1:
            out.append(menu(11, "Shops", "Guilds"))
            second = choices[1] if len(choices) > 1 else 1
            out.append(message(3 + second, "Naillina", ["Shops.", "Guilds."][second]))
        if params and params[0] == 1:
            out.append(message(9, None, "her" if female else "his"))
        return out + [END]


class Walk(unittest.TestCase):
    def test_every_answer_to_every_menu_is_tried(self):
        scene = FakeScene()
        said, _, finished, runs = runner.Runner(run=scene, cache=None).walk(248, 14, (), False)
        self.assertEqual(said, {1: [("Naillina", "Welcome, <player>.")], 2: [("Naillina", "Selbina is old.")],
                                3: [("Naillina", "Shops.")], 4: [("Naillina", "Guilds.")]},
                         "the player's name is the token and a line is one line")
        self.assertTrue(finished)
        self.assertIn(((), (1, 0), False), scene.asked, "the menu behind the second answer")
        self.assertLess(runs, 20)

    def test_a_menu_that_only_comes_round_again_ends_the_path(self):
        def loop(zone, event, params, choices, female):
            return [menu(10, "Again", "Again")] * 12 + [END]
        said, _, _, runs = runner.Runner(run=loop, cache=None).walk(1, 1, (), False)
        self.assertEqual(said, {})
        self.assertLess(runs, runner.RUNS)

    def test_a_scene_is_run_for_each_start_and_each_sex(self):
        scene = FakeScene()
        res = runner.Runner(run=scene, cache=None).said(248, 14, [(), (1,)])
        self.assertEqual(res["lines"]["9"], [["", "his"], ["", "her"]])
        self.assertEqual({(p, f) for p, _, f in scene.asked}, {((), False), ((), True), ((1,), False), ((1,), True)})
        self.assertTrue(res["finished"])

    def test_a_run_that_does_not_finish_says_so(self):
        def hangs(zone, event, params, choices, female):
            return [message(1, "Lion", "Wait."), {"kind": "end", "finished": False, "frames": None}]
        res = runner.Runner(run=hangs, cache=None).said(1, 1, [])
        self.assertEqual((res["finished"], res["lines"]), (False, {"1": [["Lion", "Wait."]]}))


class Slots(unittest.TestCase):
    ITEM = b"procure some \x01\x05\x25\x82\x81\x80\x80 from"     # the plural of the item in number 1

    def test_what_a_lines_slots_are_filled_from(self):
        self.assertEqual(runner.needs(b"Plain words.\x7f\x31"), set())
        self.assertEqual(runner.needs(self.ITEM), {1})
        self.assertEqual(runner.needs(b"You have \x0a\x02 of them."), {2}, "a number")
        self.assertEqual(runner.needs(b"\x7f\x85[his/her] \x7f\x80\x01name"), set(), "the sexes and capitals ask nothing")
        self.assertEqual(runner.needs(b"\x01\x05\x21\x82\x81\x80\x80"), set(), "an item named in the text itself")
        self.assertIsNone(runner.needs(b"\x01\x05\x26\x82\x81\x80\x80"), "from a work value")
        self.assertIsNone(runner.needs(b"cast \x10\x01"), "a spell's name")
        self.assertIsNone(runner.needs(b"\x7f\x8f\x01"), "a code this does not read")

    def test_an_event_that_gives_a_parameter_a_constant(self):
        code = bytes([0x03, 0x03, 0x10, 0x00, 0x80,     # the second parameter takes immediate 0
                      0x03, 0x00, 0x00, 0x09, 0x10,     # a local takes the eighth: not a constant into a parameter
                      0x21])
        block = {"actor": 1, "events": {50: 0}, "tags": [0], "imm": [9083], "code": code}
        self.assertEqual(runner.sets_itself([block], 50), {1})
        self.assertEqual(runner.sets_itself([block], 51), set(), "the event has no entry in the block")

    def test_what_the_scripts_always_send(self):
        self.assertEqual(runner.sent([(0, 5, 0, 0, 0, 0, 0, 1), (0, 6)]), {1})
        self.assertEqual(runner.sent([()]), set())


class FakeClient:
    def __init__(self, strings, names, blocks=()):
        self.strings, self.names, self.blocks = strings, names, list(blocks)

    def event_blocks(self, zone):
        return iter(self.blocks)

    def dialog_bytes(self, zone):
        return self.strings

    def npcs(self, zone):
        return self.names


def row(text_id, speaker, variants, live_only=(), kind="say", speaker_id=5):
    return {"zone": 9, "event": 1, "kind": kind, "speaker": speaker, "speaker_id": speaker_id, "text_id": text_id,
            "offset": text_id, "block_actor": 1, "variants": list(variants), "live_only": list(live_only)}


class AsShown(unittest.TestCase):
    def shown(self, rows, said, strings, params=None, blocks=()):
        fake = runner.Runner(cache=None, run=lambda *a: [message(i, s, t) for i, s, t in said] + [END])
        client = FakeClient(strings, {5: "Siren"}, blocks)
        return runner.as_shown(rows, fake, client, {(9, 1): params} if params else None)

    def test_a_line_takes_the_name_and_the_texts_the_game_shows(self):
        strings = [b"Pitiful humans.", b"\x7f\x85[He/She] forgot \x7f\x85[him/her].", b"Never said."]
        rows = [row(0, "Siren", ["Pitiful humans."]),
                row(1, "Siren", ["He forgot him.", "He forgot her.", "She forgot him.", "She forgot her."]),
                row(2, "Siren", ["Never said."])]
        said = [(0, "???", "Pitiful humans."), (1, "Siren", "He forgot him."), (1, "Siren", "She forgot her.")]
        out, counts = self.shown(rows, said, strings)
        self.assertEqual([(r["speaker"], r["variants"], r.get("renamed_from")) for r in out[:2]],
                         [("???", ["Pitiful humans."], "Siren"), ("Siren", ["He forgot him.", "She forgot her."], None)],
                         "the name when it was said; only the sexes the game says together")
        self.assertEqual((out[2]["variants"], out[2]["unreached"]), (["Never said."], True), "the decoder's row stands")
        self.assertEqual((counts["shown"], counts["unreached"], counts["renamed"]), (2, 1, 1))

    def test_a_slot_is_filled_only_when_its_value_is_known(self):
        strings = [Slots.ITEM]
        rows = [row(0, "Ekokoko", [], ["item"])]
        said = [(0, "Ekokoko", "procure some mandragora dewdrops from")]
        out, counts = self.shown(rows, said, strings)
        self.assertEqual((out[0]["variants"], out[0]["live_only"]), ([], ["item"]), "the server's to say: left alone")
        sets = {"actor": 1, "events": {1: 0}, "tags": [0], "imm": [9083],
                "code": bytes([0x03, 0x03, 0x10, 0x00, 0x80, 0x21])}
        out, counts = self.shown(rows, said, strings, blocks=[sets])
        self.assertEqual((out[0]["variants"], out[0]["live_only"]),
                         (["procure some mandragora dewdrops from"], []), "the event sets it itself")
        self.assertEqual(counts["filled"], 1)
        out, _ = self.shown(rows, said, strings, params=[(0, 9083)])
        self.assertEqual(out[0]["variants"], ["procure some mandragora dewdrops from"], "the scripts send it")

    def test_a_line_whose_item_the_server_chooses_is_kept_under_its_template(self):
        def said(kinds, template="procure some <item> from", text="procure some . from"):
            m = message(0, "Ekokoko", text)
            m.update(template=template, fills=[{"kind": k, "text": "."} for k in kinds])
            return m
        rows = [row(0, "Ekokoko", [], ["item"])]

        def shown(m, strings=(Slots.ITEM,)):
            fake = runner.Runner(cache=None, run=lambda *a: [m, END])
            return runner.as_shown(rows, fake, FakeClient(list(strings), {5: "Ekokoko"}))
        out, counts = shown(said(["item"]))
        self.assertEqual((out[0]["variants"], out[0]["live_only"], out[0]["stand_in"]),
                         (["procure some <item> from"], [], True))
        self.assertEqual((counts["stand_in"], counts["filled"]), (1, 0))
        out, _ = shown(said(["item", "number"], "bring <number> <item>"), [b"bring \x0a\x02 \x01\x05\x25\x82\x81\x80\x80"])
        self.assertEqual(out[0]["live_only"], ["item"], "a number has no stand-in: the decoder's row stands")
        out, _ = shown(said(["player"], "Hello, <player>."))
        self.assertEqual(out[0]["live_only"], ["item"], "nothing a stand-in is for")

    def test_a_choice_by_number_keeps_the_ways_the_runs_did_not_try(self):
        strings = [b"Seek the \x0c\x07[crystal/crystals]."]
        rows = [row(0, "", ["Seek the crystal.", "Seek the crystals."], kind="narration", speaker_id=None)]
        out, _ = self.shown(rows, [(0, None, "Seek the crystal.")], strings)
        self.assertEqual(out[0]["variants"], ["Seek the crystal.", "Seek the crystals."])

    def test_menus_and_rows_of_a_shared_file_are_left_alone(self):
        rows = [row(0, "", ["Yes. No."], kind="menu"), dict(row(0, "Siren", ["x"]), event=2, file=1000)]
        out, counts = self.shown(rows, [(0, "???", "y")], [b"x"])
        self.assertEqual(out, rows)
        self.assertEqual(counts["scenes"], 1)


if __name__ == "__main__":
    unittest.main()
