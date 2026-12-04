"""storylines.py: the peer repo's scanner and overrides, as the pipeline's storylines."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import storylines  # noqa: E402

SCRIPT = "mission.sections = { { [xi.zone.%s] = { ['Npc'] = mission:progressEvent(%d) } } }\n"


@unittest.skipUnless((storylines.PEER / "tools/catalogue.py").exists(), "vana-client-mod-dev-utils is not beside this repo")
class StorylinesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.lsb = Path(self.tmp.name) / "lsb"
        (self.lsb / "data/enums").mkdir(parents=True)
        (self.lsb / "data/enums/zone.yaml").write_text(
            "meta:\n  lua:\n    table: xi.zone\n\nvalues:\n  southern_san_doria: 230\n  bastok_markets: 235\n  norg: 252\n")
        (self.lsb / "scripts/zones").mkdir(parents=True)
        (self.lsb / "scripts/missions/toau").mkdir(parents=True)
        (self.lsb / "scripts/missions/toau/01_Shared.lua").write_text(
            "mission.sections = { { [xi.zone.NORG] = { ['Npc'] = mission:progressEvent(9, { text_table = 0 }),\n"
            "  ['Other'] = mission:progressEvent(10) } } }\n")
        (self.lsb / "scripts/missions/toau/02_Both.lua").write_text(SCRIPT % ("NORG", 9))
        for path, zone, event in (("missions/rov/1_02_Resonance.lua", "NORG", 7),
                                  ("missions/rov/1_07_The_Path.lua", "NORG", 263),
                                  ("quests/jeuno/A_Quest.lua", "SOUTHERN_SAN_DORIA", 8), ("quests/Loose.lua", "NORG", 4)):
            p = self.lsb / "scripts" / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(SCRIPT % (zone, event))
        self.overrides = Path(self.tmp.name) / "scene-overrides.json"
        self.overrides.write_text(json.dumps({"storylines": {
            "missions/rov": [{"name": "1-1 The Start", "scenes": [
                {"event": 30044, "zones": [230, 235], "copies": [{"event": 30045, "zones": [235]}]}]}],
            "quests/voidwatch": [{"name": "Norg", "scenes": [{"zone": 252, "event": 262},
                                                             {"zone": 252, "event": 263, "rehome": True}]}]}}))

    def build(self):
        return storylines.build(self.lsb, overrides=self.overrides)

    def test_sources_are_the_scripts_storylines_and_our_own(self):
        self.assertEqual(list(self.build()),
                         ["missions/toau", "missions/rov", "quests/jeuno", "quests/misc", "quests/voidwatch"])

    def test_a_scene_started_from_another_file_says_which(self):
        # LandSandBoat's text_table: the client reads such an event from a shared file, not the zone's own
        first, second = storylines.entries(self.lsb, "missions/toau", overrides=self.overrides)
        self.assertEqual(first["tables"], {(252, 9): {0}}, "only the scenes some start of which names a table")
        self.assertEqual(second["tables"], {})
        self.assertEqual(storylines.tables(self.lsb, "missions/toau", overrides=self.overrides), {(252, 9): {0}})
        self.assertEqual(storylines.tables(self.lsb, "missions/rov", overrides=self.overrides), {})

    def test_a_storylines_entries_in_story_order_with_every_place_a_scene_is_heard(self):
        rov = storylines.entries(self.lsb, "missions/rov", overrides=self.overrides)
        self.assertEqual([(e["name"], e["scenes"]) for e in rov], [
            ("1-1 The Start", [(230, 30044), (235, 30044), (235, 30045)]),
            ("1-2 Resonance", [(252, 7)])],
            "each zone and each copy; the rehomed scene's mission is gone with it")
        self.assertEqual(storylines.scenes(self.lsb, "quests/voidwatch", overrides=self.overrides), [(252, 262), (252, 263)])
        self.assertEqual(storylines.scenes(self.lsb, "quests/misc", overrides=self.overrides), [(252, 4)])

    def test_a_chapter_is_the_entries_its_number_starts(self):
        (self.lsb / "scripts/missions/rov/2_01_Spirits_Awoken.lua").write_text(SCRIPT % ("NORG", 11))
        kw = {"overrides": self.overrides}
        self.assertEqual(storylines.split("missions/rov:1"), ("missions/rov", "1"))
        self.assertEqual(storylines.split("missions/rov"), ("missions/rov", None))
        self.assertEqual(storylines.chapters(self.lsb, "missions/rov", **kw), ["1", "2"])
        self.assertEqual([e["name"] for e in storylines.entries(self.lsb, "missions/rov:1", **kw)],
                         ["1-1 The Start", "1-2 Resonance"])
        self.assertEqual(storylines.scenes(self.lsb, "missions/rov:2", **kw), [(252, 11)])
        self.assertEqual(len(storylines.entries(self.lsb, "missions/rov", **kw)), 3, "the whole storyline is as it was")
        self.assertEqual(storylines.tables(self.lsb, "missions/toau", **kw), {(252, 9): {0}})
        with self.assertRaisesRegex(FileNotFoundError, "no chapter '3': its chapters are 1, 2"):
            storylines.entries(self.lsb, "missions/rov:3", **kw)
        with self.assertRaisesRegex(FileNotFoundError, "not a storyline"):
            storylines.entries(self.lsb, "missions/nowhere:1", **kw)
        self.assertEqual(storylines.chapter_of({"name": "2-1-0 Budding Prospects"}), "2", "Adoulin's three numbers")
        self.assertIsNone(storylines.chapter_of({"name": "A Quest"}))

    def test_what_is_not_a_storyline_and_what_is_not_a_whole_clone(self):
        with self.assertRaisesRegex(FileNotFoundError, "not a storyline"):
            storylines.entries(self.lsb, "missions/nowhere", overrides=self.overrides)
        with self.assertRaisesRegex(FileNotFoundError, "data/enums/zone.yaml"):
            storylines.build(Path(self.tmp.name) / "scripts-only")


if __name__ == "__main__":
    unittest.main()
