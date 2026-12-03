"""Tests for tools/cast_scenes.py: python3 -I -m unittest discover -s tools -p 'test_*.py'"""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import cast_scenes  # noqa: E402
import casting  # noqa: E402

GROUP = "hume_m_adult"
POOL = [f"{GROUP}-0", f"{GROUP}-1"]


def designs(pools, own=()):
    return SimpleNamespace(pools=pools, voice_for_speaker=lambda name: name.lower() if name in own else None)


class Scenes(unittest.TestCase):
    def test_scenes_come_from_voiced_lines_under_whoever_speaks_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = [{"speaker": "Ann", "class": "dialogue", "sources": [{"zone": 1, "event": 2}, {"zone": 3, "event": 2}]},
                    {"speaker": "???", "as": "Bob", "class": "dialogue", "sources": [{"zone": 1, "event": 2}]},
                    {"speaker": "Cy", "class": "silent", "sources": [{"zone": 1, "event": 2}]},
                    {"speaker": "", "class": "narration", "sources": [{"zone": 1, "event": 2}]}]
            (Path(tmp) / "missions").mkdir()
            (Path(tmp) / "missions" / "x.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            self.assertEqual(dict(cast_scenes.scenes_of(tmp)), {(1, 2): {"Ann", "Bob"}, (3, 2): {"Ann"}})

    def test_a_source_is_a_folder_of_the_corpus_or_one_file_in_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            for i, name in enumerate(("missions/rov", "missions/cop", "quests/jeuno")):
                path = Path(tmp) / f"{name}.jsonl"
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps({"speaker": name, "class": "dialogue", "sources": [{"zone": i, "event": 1}]}) + "\n")
            scenes = lambda *sources: sorted(cast_scenes.scenes_of(tmp, sources))  # noqa: E731
            self.assertEqual(scenes(), [(0, 1), (1, 1), (2, 1)])
            self.assertEqual(scenes("missions"), [(0, 1), (1, 1)])
            self.assertEqual(scenes("missions/rov", "quests"), [(0, 1), (2, 1)])
            self.assertEqual(scenes("missions", "missions/cop"), [(0, 1), (1, 1)], "a file named twice is read once")
            with self.assertRaisesRegex(SystemExit, "no extracted corpus for 'nosuch'"):
                scenes("nosuch")

    def solve(self, scenes, pools=None, own=(), moves=None, base=None, fixed=None):
        census = {n: {"race": 1} for s in scenes.values() for n in s}
        return cast_scenes.solve(scenes, designs(pools or {GROUP: POOL}, own), moves or {}, census, base or {}, fixed)

    def test_a_fixed_speaker_stays_and_the_other_moves(self):
        base = {"Ann": POOL[0], "Bob": POOL[0]}
        for held in ("Ann", "Bob"):
            pins, before, after = self.solve({(1, 1): {"Ann", "Bob"}}, base=base, fixed={held: (GROUP, 0)})
            other = "Bob" if held == "Ann" else "Ann"
            self.assertEqual((pins, len(before), after), ({other: (GROUP, 1)}, 1, []), held)

    def test_a_fixed_voice_is_where_the_speaker_starts(self):
        base = {"Ann": POOL[0], "Bob": POOL[1]}
        pins, before, after = self.solve({(1, 1): {"Ann", "Bob"}}, base=base, fixed={"Ann": (GROUP, 1)})
        self.assertEqual((pins, len(before), after), ({"Bob": (GROUP, 0)}, 1, []), "Ann is not written: the file has her")
        pins, _, after = self.solve({(1, 1): {"Ann", "Bob"}}, base=base, fixed={"Ann": (GROUP, 1), "Bob": (GROUP, 1)})
        self.assertEqual((pins, len(after)), ({}, 1), "two held on one voice are left to share it")

    def test_a_fixed_voice_that_cannot_hold_is_ignored_and_named(self):
        base = {"Ann": POOL[0], "Bob": POOL[1]}
        fixed = {"Ann": (GROUP, 5), "Bob": ("small", 0), "Own": (GROUP, 0), "Cy": (GROUP, 1), "Di": (GROUP, 0)}
        pins, before, _ = self.solve({(1, 1): {"Ann", "Bob"}}, base=base, fixed=fixed)
        self.assertEqual((pins, before), ({}, []))
        d = designs({GROUP: POOL, "small": ["small-0"]}, own={"Own"})
        census = {n: {"race": 1} for n in ("Ann", "Bob", "Own", "Cy")}
        self.assertEqual(cast_scenes.unheld(fixed, d, {}, census),
                         [("Ann", f"{GROUP}-5", "is in a pool of 2"), ("Bob", "small-0", f"is in group {GROUP}"),
                          ("Di", f"{GROUP}-0", "is in no group with a pool"), ("Own", f"{GROUP}-0", "has a voice of their own")])

    def test_two_in_a_scene_are_split_and_nobody_else_moves(self):
        names = ["Ann", "Bob", "Cy", "Di"]
        base = {n: POOL[0] for n in names}
        pins, before, after = self.solve({(1, 1): {"Ann", "Bob"}, (1, 2): {"Cy"}, (1, 3): {"Di", "Own"}}, own={"Own"}, base=base)
        self.assertEqual(len(before), 1)
        self.assertEqual(after, [])
        self.assertEqual(len(pins), 1, "one of the pair moves; the rest stay")
        self.assertEqual(list(pins.values()), [(GROUP, 1)])
        self.assertLess(set(pins), {"Ann", "Bob"})

    def test_a_scene_the_pool_can_cover_wins_over_one_it_cannot(self):
        base = {n: POOL[0] for n in "ABCDE"}
        scenes = {(1, 1): {"A", "B"}, (1, 2): {"A", "C", "D"}, (1, 3): {"B", "C", "E"}}
        pins, before, after = self.solve(scenes, base=base)
        self.assertEqual(len(before), 3)
        self.assertEqual([s for s, _, _ in after], [(1, 2), (1, 3)], "three on two voices must double up")
        final = {n: pins.get(n, (GROUP, 0))[1] for n in "AB"}
        self.assertNotEqual(final["A"], final["B"])

    def test_a_pool_of_one_and_other_groups_are_left(self):
        pins, before, after = self.solve({(1, 1): {"Ann", "Bob"}}, pools={GROUP: POOL[:1]}, base={})
        self.assertEqual((pins, len(before), len(after)), ({}, 1, 1))
        pins, before, after = self.solve({(1, 1): {"Ann", "Bob"}}, pools={GROUP: POOL, "small": ["small-0"]},
                                         moves={"Bob": "small"}, base={"Ann": POOL[0], "Bob": "small-0"})
        self.assertEqual((pins, before), ({}, []), "different groups never share a pool voice")
        pins, before, _ = self.solve({(1, 1): {"Ann", "Bob"}}, moves={"Bob": "silent"}, base={"Ann": POOL[0]})
        self.assertEqual((pins, before), ({}, []))

    def test_the_census_hash_is_the_start_for_the_unlisted(self):
        a, b = "Ann", "Bob"
        pins, before, after = self.solve({(1, 1): {a, b}})
        same = casting.pick(POOL, a) == casting.pick(POOL, b)
        self.assertEqual((len(before), len(pins), after), (int(same), int(same), []))

    def test_remedies_are_the_fewest_own_voices_for_each_pool_size(self):
        base = {n: POOL[0] for n in "ABCDE"}
        scenes = {(1, 1): {"A", "B", "C", "D"}, (1, 2): {"A", "E"}, (1, 3): {"A", "B", "E"}}
        d = designs({GROUP: POOL})
        census = {n: {"race": 1} for n in "ABCDE"}
        after = cast_scenes.solve(scenes, d, {}, census, base)[2]
        said = {"A": 1, "B": 9, "C": 5, "D": 2, "E": 7}
        options = cast_scenes.remedies(scenes, d, {}, census, base, {}, after, said)[GROUP]
        self.assertEqual([(o["size"], o["make"], o["own"], o["resend"], o["proven"]) for o in options],
                         [(2, 2, [("B", 9, 0), ("C", 5, 0)], 0, True), (3, 3, [("B", 9, 0)], 0, True), (4, 4, [], 0, True)],
                         "of equally few, whoever says the most gets the voice of their own")
        for o in options:   # each is checked by recasting with it
            changed = cast_scenes.with_changes(d, GROUP, o["size"], {c for c, _, _ in o["own"]})
            self.assertEqual(cast_scenes.solve(scenes, changed, {}, census, base)[2], [], o)
        self.assertEqual(cast_scenes.cheapest(options)["size"], 4, "four voices to make each way: the bigger pool")
        lines = []
        cast_scenes.advise({GROUP: options}, d, lines.append)
        self.assertIn("pool of 2 (as now) 4 to make    2 own: B (9), C (5)", lines[3])
        self.assertTrue(lines[5].startswith("  * ") and "pool of 4 (+2)     4 to make    no own voices" in lines[5], lines[5])
        self.assertTrue(lines[6].startswith("the * lines: 4 voices to make in all"), lines[6])
        cast_scenes.advise({}, d, lines.append)
        self.assertEqual(len(lines), 7, "nothing is said when nothing is left")

    def test_what_exists_and_what_is_rendered_count(self):
        base = {n: POOL[0] for n in "ABCDE"}
        scenes = {(1, 1): {"A", "B", "C", "D"}, (1, 2): {"A", "E"}, (1, 3): {"A", "B", "E"}}
        d, census = designs({GROUP: POOL}), {n: {"race": 1} for n in "ABCDE"}
        said = {"A": 1, "B": 9, "C": 5, "D": 2, "E": 7}
        after = cast_scenes.solve(scenes, d, {}, census, base)[2]
        remedies = lambda **more: cast_scenes.remedies(scenes, d, {}, census, base, {}, after, said, **more)[GROUP]  # noqa: E731
        made = remedies(made={POOL[0], POOL[1], f"{GROUP}-2"})
        self.assertEqual([o["make"] for o in made], [0, 0, 1], "a pool voice ElevenLabs has is not one to make")
        self.assertEqual([o["make"] + len(o["own"]) for o in made], [2, 1, 1])
        has_own = remedies(made={"B"})
        self.assertEqual([(o["size"], o["own"]) for o in has_own], [(2, [("C", 5, 0)]), (3, [])],
                         "someone with a voice there already is off the pool")
        spared = remedies(kept={"B": (3, 120), "C": (1, 40)})
        self.assertEqual([(o["own"], o["resend"]) for o in spared][:2], [([("D", 2, 0), ("A", 1, 0)], 0), ([("D", 2, 0)], 0)],
                         "a voice of their own for someone rendered sends their lines again: others go first")
        kept = remedies(kept={"A": (1, 500), "B": (3, 120), "C": (1, 40), "D": (1, 300)})
        self.assertEqual([(o["own"], o["resend"]) for o in kept],
                         [([("C", 5, 40), ("B", 9, 120)], 160), ([("C", 5, 40)], 40), ([], 0)],
                         "and where one of them must, those with the least rendered")
        self.assertEqual(cast_scenes.cheapest(kept)["size"], 4, "four to make each way; nothing sent again")
        lines = []
        cast_scenes.advise({GROUP: kept}, d, lines.append)
        self.assertIn("4 to make, 160 characters to send again 2 own: C (5, 40 rendered), B (9, 120 rendered)", lines[3])
        self.assertTrue(lines[6].startswith("the * lines: 4 voices to make in all (a number"), lines[6])

    def test_rendered_lines_are_found_by_voice_and_text(self):
        import elevenlabs_render as er
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            rows = [{"speaker": "Ann", "class": "dialogue", "text": "Hello there.", "sources": [{"zone": 1, "event": 2}]},
                    {"speaker": "Ann", "class": "dialogue", "text": "Hello there.", "sources": [{"zone": 1, "event": 3}]},
                    {"speaker": "Ann", "class": "dialogue", "text": "Not sent.", "sources": [{"zone": 1, "event": 2}]},
                    {"speaker": "Bob", "class": "dialogue", "text": "Hello there.", "sources": [{"zone": 1, "event": 2}]},
                    {"speaker": "???", "as": "Cy", "class": "dialogue", "text": "Me too.", "sources": [{"zone": 1, "event": 2}]}]
            (tmp / "quests").mkdir()
            (tmp / "quests" / "x.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            voices = er.Voices({POOL[0]: "v0", POOL[1]: "v1", "Cy": "vc"}, {"Ann": POOL[0], "Bob": POOL[1]}.get)
            lexicon = SimpleNamespace(apply=lambda text, phonemes=False: text)
            said = lambda text: er.spoken(text, lexicon)  # noqa: E731
            self.assertEqual(cast_scenes.rendered(tmp, masters=tmp / "none", lexicon=lexicon, voice_ids=voices), {})
            index = [{"call": "speech", "body": {"voice_id": "v0", "text": said("Hello there.")}},
                     {"call": "speech", "body": {"voice_id": "vc", "text": said("Me too.")}},
                     {"call": "dialogue", "body": {"inputs": []}}]
            (tmp / "index.jsonl").write_text("".join(json.dumps(r) + "\n" for r in index))
            self.assertEqual(cast_scenes.rendered(tmp, masters=tmp, lexicon=lexicon, voice_ids=voices),
                             {"Ann": (1, len(said("Hello there."))), "Cy": (1, len(said("Me too.")))},
                             "a line counts once, under the voice it was rendered on; Bob's voice never said it")

    def test_a_held_speaker_stays_held_in_a_remedy(self):
        base = {n: POOL[0] for n in "ABC"}
        scenes = {(1, 1): {"A", "B"}, (1, 2): {"B", "C"}, (1, 3): {"A", "C"}}   # a triangle: two voices cannot
        d, census = designs({GROUP: POOL}), {n: {"race": 1} for n in "ABC"}
        fixed = {"A": (GROUP, 0), "B": (GROUP, 0)}
        after = cast_scenes.solve(scenes, d, {}, census, base, fixed)[2]
        options = cast_scenes.remedies(scenes, d, {}, census, base, fixed, after, {"A": 1, "B": 2, "C": 3})
        self.assertEqual([(o["size"], o["own"]) for o in options[GROUP]], [(2, [("B", 2, 0)])],
                         "A and B are held on one voice, so one of them needs their own, and no bigger pool does better")

    def test_the_search_finds_what_the_quick_pass_misses(self):
        # a ring of six on one voice: the quick pass moves the worst-placed first and can strand a pair
        ring = "ABCDEF"
        scenes = {(1, i): {ring[i], ring[(i + 1) % 6]} for i in range(6)}
        for base in ({n: POOL[0] for n in ring}, {n: POOL[i % 3 == 0] for i, n in enumerate(ring)}):
            pins, before, after = self.solve(scenes, base=base)
            self.assertEqual(after, [], base)

    def test_assign(self):
        tri = [("A", "B"), ("B", "C"), ("A", "C")]
        self.assertEqual(cast_scenes.assign("ABC", tri, 2), (None, set(), True), "no way without taking someone out")
        voices, removed, proven = cast_scenes.assign("ABC", tri, 2, removable={"A": 1, "B": 5, "C": 1})
        self.assertEqual((removed, proven, len(set(voices.values()))), ({"B"}, True, 2))
        voices, removed, _ = cast_scenes.assign("ABC", tri, 3, held={"A": 2}, start={"A": 2, "B": 2, "C": 0})
        self.assertEqual((voices["A"], voices["C"], removed), (2, 0, set()), "the held stay, and the fewest move")
        self.assertEqual(cast_scenes.assign("ABC", tri, 2, removable={}, budget=1)[2], False, "cut short is said")
        self.assertEqual(cast_scenes.parts("ABCD", {"A": {"B"}, "B": {"A"}}), [["A", "B"], ["C"], ["D"]])

    def test_report(self):
        lines = []
        cast_scenes.report([1, 2], [((1, 2), GROUP, {0: ["A", "B"], 1: ["C"]})], designs({GROUP: POOL}), lines.append)
        self.assertEqual(lines[0], "scenes where two speakers share a pool voice: 2 before, 1 after")
        self.assertIn("pool 2", lines[2])
        self.assertIn("3: 1", lines[2])


if __name__ == "__main__":
    unittest.main()
