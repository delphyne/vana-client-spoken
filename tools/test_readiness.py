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
        # Esteban is on a pool voice MOSS has a clip of; Marilionne's and Iroha's own voices have no clip
        needs = {"Iroha": ("Iroha", False), "Esteban": ("hume_m_adult-0", True), "Marilionne": ("Marilionne", False)}
        rows = readiness.table(ENTRIES, lines, requests, lambda r: r["kept"], blocked, {(248, 14)}, needs.get)
        self.assertEqual(rows[0], {"name": "1-1 Start", "scenes": 2, "unread": 0, "lines": 2, "no_speaker": 0,
                                   "no_voice": [], "voices": {"Iroha": {"speakers": [], "missing": ["moss"]}},
                                   "kept": 1, "characters": 30})
        self.assertEqual(rows[1]["voices"], {"hume_m_adult-0": {"speakers": ["Esteban"], "missing": ["elevenlabs"]},
                                             "Marilionne": {"speakers": [], "missing": ["elevenlabs", "moss"]}})
        self.assertEqual((rows[1]["lines"], rows[1]["no_voice"], rows[1]["characters"], rows[1]["no_speaker"]),
                         (2, ["Esteban", "Marilionne"], 90, 1))
        self.assertEqual((rows[2]["lines"], rows[2]["unread"]), (0, 1))
        self.assertFalse(any(readiness.ready(r) for r in rows))
        self.assertTrue(readiness.ready(dict(rows[0], kept=2)))
        out = []
        readiness.report("missions/rov", rows, ["1_09_The_Lions_Roar"], out.append)
        self.assertIn("audio (make render)", out[2])
        self.assertIn("1 lines with no speaker; no voice: Marilionne [elevenlabs, moss], "
                      "hume_m_adult-0 (Esteban) [elevenlabs]", out[3],
                      "a pool voice by its name with who needs it, and each with the backends that lack it")
        self.assertIn("1 scenes not read; nothing voiced in its scenes", out[4])
        self.assertIn("0 of 3 ready; 2 voices with no ElevenLabs voice", out[5])
        self.assertEqual(out[6], "voices to make for elevenlabs: 2: Marilionne, hume_m_adult-0 (Esteban)")
        self.assertEqual(out[7], "voices to make for moss: 2: Iroha, Marilionne",
                         "a voice ElevenLabs has and MOSS lacks is in MOSS's list, not in a mission's row")
        self.assertEqual(out[8], "scripts with no scene at all: 1_09_The_Lions_Roar")

    def test_a_chapters_scripts_with_no_scene_are_its_own(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "scripts/missions/rov"
            folder.mkdir(parents=True)
            for name in ("1_01", "1_09_The_Lions_Roar", "2_15_Uncertain_Destinations", "helpers"):
                (folder / f"{name}.lua").write_text("")
            self.assertEqual(readiness.scripts_without_scenes(tmp, "missions/rov", ENTRIES),
                             ["1_09_The_Lions_Roar", "2_15_Uncertain_Destinations"])
            self.assertEqual(readiness.scripts_without_scenes(tmp, "missions/rov:1", ENTRIES), ["1_09_The_Lions_Roar"])
            self.assertEqual(readiness.scripts_without_scenes(tmp, "missions/rov:2", []), ["2_15_Uncertain_Destinations"])

    def test_a_speaker_is_on_their_pool_voice_and_moss_has_a_clip_or_not(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            voices = Path(tmp) / "voices.json"
            voices.write_text(json.dumps({"moss": {"Kamui": "elvaan_m_elder-0", "Cait Sith": "cait-sith",
                                                   "Volto Oscuro": "iroha", "": "narrator-0"}}))
            for clip in ("cait-sith", "iroha", "narrator-0"):
                (Path(tmp) / f"{clip}.wav").write_bytes(b"")
            pool = {"Kamui": "elvaan_m_elder-0"}.get
            needs = readiness.voice_needs(pool, voices, tmp)
            self.assertEqual(needs("Kamui"), ("elvaan_m_elder-0", False))
            self.assertEqual(needs("Cait Sith"), ("Cait Sith", True), "MOSS's own name for the voice")
            self.assertEqual(needs("Volto Oscuro"), ("Volto Oscuro", True), "the voice she shares")
            self.assertEqual(needs("narrator-0"), ("narrator-0", True))
            self.assertEqual(needs("Zeid"), ("Zeid", False))


if __name__ == "__main__":
    unittest.main()
