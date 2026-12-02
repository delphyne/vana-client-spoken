"""extra_scenes.py: the hand-kept scenes file, and that a source's scenes include them."""

import json
import os
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import corpus  # noqa: E402
import extra_scenes  # noqa: E402
import xievent  # noqa: E402

FILE = {"about": ["..."], "storylines": {
    "missions/rov": [{"name": "3-4 The Crucible", "note": "x", "scenes": [
        {"zone": 261, "event": 34, "label": "Iroha and Balamor"}, {"zone": 230, "event": 7, "params": [1]}]}],
    "missions/soa": [{"name": "A scene in two zones, with a copy", "scenes": [
        {"event": 30044, "zones": [230, 235], "optional": True,
         "copies": [{"event": 30045, "zones": [235], "note": "the option prefilled"}]}]}],
    "missions/cop": [{"name": "Two towns", "scenes": [{"label": "either town", "either": [
        {"label": "Selbina", "scenes": [{"zone": 248, "event": 178}, {"zone": 248, "event": 181}]},
        {"label": "Mhaura", "scenes": [{"zone": 249, "event": 370}]}]}]}],
    "quests/voidwatch": [{"name": "Norg", "scenes": [{"zone": 252, "event": 262},
                                                     {"zone": 252, "event": 263, "rehome": True}]}],
    "quests/adoulin": [{"name": "A Quest", "scenes": []}]}}


class ExtraScenesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.file = self.dir / "extra-scenes.json"
        self.file.write_text(json.dumps(FILE))
        env = unittest.mock.patch.dict(os.environ, {extra_scenes.ENV: str(self.file)})
        env.start()
        self.addCleanup(env.stop)

    def test_the_files_scenes_by_source(self):
        self.assertEqual(extra_scenes.load()["missions/rov"], [{"name": "3-4 The Crucible", "scenes": [(261, 34), (230, 7)]}])
        self.assertEqual(extra_scenes.scenes("missions/rov"), [(261, 34), (230, 7)])
        self.assertEqual(extra_scenes.scenes("missions/soa"), [(230, 30044), (235, 30044), (235, 30045)],
                         "each zone it plays in, and its copy")
        self.assertEqual(extra_scenes.scenes("missions/cop"), [(248, 178), (248, 181), (249, 370)], "every way's scenes")
        self.assertEqual(extra_scenes.scenes("missions/toau"), [])

    def test_a_rehomed_scene_leaves_the_source_the_scripts_gave_it(self):
        self.assertEqual(extra_scenes.rehomed("missions/rov"), {(252, 263)})
        self.assertEqual(extra_scenes.rehomed("quests/voidwatch"), set(), "it is at home there")
        self.assertIn("quests/voidwatch", extra_scenes.sources())
        lsb = self.dir / "lsb"
        (lsb / "scripts/missions/rov").mkdir(parents=True)
        (lsb / "scripts/missions/rov/1_07.lua").write_text("[xi.zone.NORG] = { x = mission:progressEvent(263), y = mission:progressEvent(7) }")
        (lsb / "scripts/quests").mkdir(parents=True)
        with unittest.mock.patch.object(corpus.rov_events, "zone_ids", lambda _: {"NORG": 252}):
            self.assertEqual(corpus.targets(None, lsb, "missions/rov")[0], [(230, 7), (252, 7), (261, 34)],
                             "the scripts' 252:263 is not Rhapsodies'")
            self.assertEqual(xievent.rov_rows(lsb), [(230, 7), (252, 7), (261, 34)])
            self.assertEqual(corpus.targets(None, lsb, "quests/voidwatch"), ([(252, 262), (252, 263)], 0),
                             "a storyline of our own has no scripts")
            self.assertIn("quests/voidwatch", corpus.sources(lsb))

    def test_no_file_is_no_scenes(self):
        self.assertEqual(extra_scenes.load(self.dir / "absent.json"), {})

    def test_a_scene_without_numbers_is_an_error(self):
        self.file.write_text(json.dumps({"storylines": {"missions/rov": [{"name": "x", "scenes": [{"zone": "261"}]}]}}))
        with self.assertRaises(ValueError):
            extra_scenes.load()

    def test_a_sources_scenes_are_the_scripts_and_the_files(self):
        lsb = self.dir / "lsb"
        (lsb / "scripts/missions/rov").mkdir(parents=True)
        with unittest.mock.patch.object(corpus.rov_events, "zone_ids", lambda _: {}):
            found, scripts = corpus.targets(None, lsb, "missions/rov")
            self.assertEqual((found, scripts), ([(230, 7), (261, 34)], 0))
            self.assertEqual(xievent.rov_rows(lsb), [(230, 7), (261, 34)])

    def test_the_peers_file_names_the_test_scene(self):
        if not extra_scenes.DEFAULT.exists():
            self.skipTest("vana-client-mod-dev-utils is not beside this repo")
        found = extra_scenes.scenes("missions/rov", extra_scenes.DEFAULT)
        self.assertLess(found.index((230, 30044)), found.index((261, 34)), "the city scene, then Ceizak")
        self.assertIn((235, 30045), found)


if __name__ == "__main__":
    unittest.main()
