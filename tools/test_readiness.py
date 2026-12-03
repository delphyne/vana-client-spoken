"""readiness.py: lines to their mission, and what each mission still lacks."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import readiness  # noqa: E402

ENTRIES = [{"name": "1-1 Start", "file": "missions/rov/1_01.lua", "scenes": [(230, 30035), (235, 30035)]},
           {"name": "1-2 Resonance", "file": "missions/rov/1_02.lua", "scenes": [(248, 176), (249, 368)]},
           {"name": "1-3 Nothing Said", "file": "missions/rov/1_03.lua", "scenes": [(248, 14)]}]


def line(speaker, zone, event):
    return {"speaker": speaker, "text": "x", "sources": [{"zone": zone, "event": event, "text_id": 1}]}


def request(voice, voice_id, characters, kept):
    return {"items": [{"voice": voice}], "body": {"voice_id": voice_id}, "characters": characters, "kept": kept}


class ReadinessTest(unittest.TestCase):
    def test_a_line_is_its_first_missions(self):
        owner = readiness.owners(ENTRIES)
        both = [{"zone": 249, "event": 368}, {"zone": 235, "event": 30035}]
        self.assertEqual(readiness.owner_of(both, owner), 0)
        self.assertIsNone(readiness.owner_of([{"zone": 1, "event": 1}], owner))

    def test_what_each_mission_lacks(self):
        lines = [line("Iroha", 230, 30035), line("Iroha", 235, 30035), line("Esteban", 248, 176), line("Marilionne", 249, 368)]
        requests = [request("Iroha", "vi", 20, True), request("Iroha", "vi", 30, False),
                    request("Esteban", None, 40, False), request("Marilionne", None, 50, False)]
        blocked = [{"sources": [{"zone": 249, "event": 368}]}]
        rows = readiness.table(ENTRIES, lines, requests, lambda r: r["kept"], blocked, {(248, 14)})
        self.assertEqual(rows[0], {"name": "1-1 Start", "scenes": 2, "unread": 0, "lines": 2, "no_speaker": 0,
                                   "no_voice": [], "kept": 1, "characters": 30})
        self.assertEqual((rows[1]["lines"], rows[1]["no_voice"], rows[1]["characters"], rows[1]["no_speaker"]),
                         (2, ["Esteban", "Marilionne"], 90, 1))
        self.assertEqual((rows[2]["lines"], rows[2]["unread"]), (0, 1))
        self.assertFalse(any(readiness.ready(r) for r in rows))
        self.assertTrue(readiness.ready(dict(rows[0], kept=2)))
        out = []
        readiness.report("missions/rov", rows, ["1_09_The_Lions_Roar"], out.append)
        self.assertIn("audio (make render)", out[2])
        self.assertIn("1 lines with no speaker; no voice: Esteban, Marilionne", out[3])
        self.assertIn("1 scenes not read; nothing voiced in its scenes", out[4])
        self.assertIn("0 of 3 ready; 2 speakers with no voice", out[5])
        self.assertEqual(out[6], "scripts with no scene at all: 1_09_The_Lions_Roar")


if __name__ == "__main__":
    unittest.main()
