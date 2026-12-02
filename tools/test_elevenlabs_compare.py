"""elevenlabs_compare.py without a network: the plan of each way, the cut of a dialogue, and a run against a
stand-in client that counts what it is asked."""

import base64
import json
import struct
import sys
import tempfile
import unittest
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import elevenlabs as el  # noqa: E402
import elevenlabs_compare as ec  # noqa: E402
import elevenlabs_masters as em  # noqa: E402

LINES = [
    {"speaker": "Balamor", "text": "Oho! Look who we have here!"},
    {"speaker": "Balamor", "text": "Hm? Her?"},
    {"speaker": "Iroha", "text": "M-master... <Gurgle>..."},
    {"speaker": "Balamor", "text": "Oh, <player>, don't stop now! <Thniff>"},
]
VOICES = {"Balamor": "vb", "Iroha": "vi", "narrator-0": "vn"}


def item(n, role="line"):
    return {"role": role, "line": n if role == "line" else None, "of": n, "speaker": LINES[n]["speaker"],
            "text": LINES[n]["text"]}


# the scene as it forks: a menu after the second line, one answer leading to Iroha's line, then all rejoin
ANSWER = {"role": "response", "line": None, "of": None, "speaker": "", "text": "Iroha, I...I love you!"}
SCRIPTS = [[item(0), item(1)], [item(1, "rewind"), ANSWER, item(2)], [item(3)]]
RATE = 48000


def pcm(seconds, value=1):
    return struct.pack("<h", value) * int(seconds * RATE)


class FakeClient:
    def __init__(self, fail_dialogue=False):
        self.calls, self.fail_dialogue = [], fail_dialogue

    def speech(self, **body):
        self.calls.append(("speech", body))
        return {"request-id": f"r{len(self.calls)}", "character-cost": str(len(body["text"]))}, pcm(0.5)

    def dialogue(self, **body):
        self.calls.append(("dialogue", body))
        if self.fail_dialogue:
            raise el.ApiError(400, "this model does not do dialogue")
        n = len(body["inputs"])
        segments = [{"dialogue_input_index": i, "start_time_seconds": float(i), "end_time_seconds": i + 0.9}
                    for i in range(n)]
        return {}, {"audio_base64": base64.b64encode(pcm(n)).decode("ascii"), "voice_segments": segments}


class TextTest(unittest.TestCase):
    def test_what_is_sent_for_a_line(self):
        self.assertEqual(ec.spoken("M-master... <Gurgle>..."), "M-master... [gurgles]...")
        self.assertEqual(ec.spoken("Oh, <player>, don't stop now! <Thniff>"), "Oh, adventurer, don't stop now!",
                         "a direction with no tag is dropped")

        class Lexicon:
            def apply(self, text, phonemes):
                return text.replace("Iroha", "[[iˈɾoha]]")
        self.assertEqual(ec.spoken("Iroha waits.", Lexicon()), "/iˈɾoha/ waits.")

    def test_context_is_script_not_speech(self):
        self.assertEqual(ec.plain("M-master... <Gurgle>... <player>!"), "M-master...... adventurer!")


class PlanTest(unittest.TestCase):
    def test_single_and_context_are_a_request_a_line(self):
        requests = ec.plan(LINES, VOICES)
        self.assertEqual([len(requests[w]) for w in ec.WAYS], [4, 4, 1])
        single, context = requests["single"][1], requests["context"][1]
        self.assertEqual(single["items"], [{"role": "line", "line": 1, "voice": "Balamor", "text": "Hm? Her?"}])
        self.assertEqual(single["body"], {"voice_id": "vb", "text": "Hm? Her?", "model": "eleven_v4",
                                          "output_format": "pcm_48000", "seed": ec.seed_of("Balamor", "Hm? Her?")})
        self.assertEqual(context["body"]["previous_text"], "Oho! Look who we have here!")
        self.assertEqual(context["body"]["next_text"], "M-master...... Oh, adventurer, don't stop now!")
        self.assertEqual(dict(context["body"], previous_text=None, next_text=None),
                         dict(single["body"], previous_text=None, next_text=None), "the same but for the context")
        self.assertEqual(requests["context"][0]["body"]["previous_text"], "")

    def test_context_of_the_speaker_alone_stops_where_another_speaks(self):
        requests = ec.plan(LINES, VOICES, same=True)["context"]
        self.assertEqual((requests[1]["body"]["previous_text"], requests[1]["body"]["next_text"]),
                         ("Oho! Look who we have here!", ""))
        self.assertEqual((requests[2]["body"]["previous_text"], requests[2]["body"]["next_text"]), ("", ""))

    def test_context_takes_whole_lines_nearest_first_within_the_limit(self):
        script = ec.whole_script(LINES)[0]
        self.assertEqual(ec.context_of(script, 3, -1, 30, False, LINES), "Hm? Her? M-master......")
        self.assertEqual(ec.context_of(script, 3, -1, 5, False, LINES), "")

    def test_a_branch_is_read_by_its_own_script(self):
        requests = ec.plan(LINES, VOICES, scripts=SCRIPTS)
        self.assertEqual([r["lines"] for r in requests["context"]], [[0], [1], [2], [3]])
        context = [(r["body"]["previous_text"], r["body"]["next_text"]) for r in requests["context"]]
        self.assertEqual(context, [("", "Hm? Her?"), ("Oho! Look who we have here!", ""),
                                   ("Hm? Her? Iroha, I...I love you!", ""), ("", "")],
                         "the script stops at the fork; the branch has the line before it and the answer")
        dialogue = requests["dialogue"]
        self.assertEqual([r["lines"] for r in dialogue], [[0, 1], [2], [3]])
        self.assertEqual(dialogue[1]["body"]["inputs"], [
            {"text": "Hm? Her?", "voice_id": "vb"}, {"text": "Iroha, I...I love you!", "voice_id": "vn"},
            {"text": "M-master... [gurgles]...", "voice_id": "vi"}])
        self.assertEqual([(i["role"], i["line"], i["voice"]) for i in dialogue[1]["items"]],
                         [("rewind", None, "Balamor"), ("response", None, "narrator-0"), ("line", 2, "Iroha")])
        self.assertEqual(dialogue[1]["characters"], 8 + 22 + 24)
        self.assertEqual(ec.missing(requests, {"Balamor": "vb", "Iroha": "vi"}), ["narrator-0"])
        self.assertEqual(ec.missing(requests, {"Balamor": "vb", "Iroha": "vi"}, ("single", "context")), [],
                         "only a dialogue speaks the answer")

    def test_the_speakers_own_context_does_not_take_the_answer(self):
        requests = ec.plan(LINES, VOICES, scripts=SCRIPTS, same=True)["context"]
        self.assertEqual(requests[2]["body"]["previous_text"], "")

    def test_a_dialogue_is_the_scene_in_turns_split_at_the_limit(self):
        whole = ec.plan(LINES, VOICES, dialogue_model="eleven_v3")["dialogue"]
        self.assertEqual(whole[0]["lines"], [0, 1, 2, 3])
        self.assertEqual(whole[0]["body"]["inputs"][2], {"text": "M-master... [gurgles]...", "voice_id": "vi"})
        self.assertEqual(whole[0]["body"]["model"], "eleven_v3")
        self.assertEqual(whole[0]["characters"], sum(r["characters"] for r in ec.plan(LINES, VOICES)["single"]))
        split = ec.plan(LINES, VOICES, dialogue_chars=40)["dialogue"]
        self.assertEqual([r["lines"] for r in split], [[0, 1], [2], [3]])

    def test_a_dialogue_names_no_more_voices_than_allowed(self):
        lines = [{"speaker": f"S{i}", "text": "Hi."} for i in range(5)]
        self.assertEqual(ec.chunks(ec.whole_script(lines)[0], ["Hi."] * 5, lines, voices=2), [[0, 1], [2, 3], [4]])

    def test_a_speaker_with_no_voice_is_named(self):
        lines = LINES + [{"speaker": "", "text": "The wind howls."}, {"speaker": "???", "text": "Hm.", "as": "Tenzen"}]
        self.assertEqual(ec.missing(ec.plan(lines, {"Balamor": "vb", "Iroha": "vi"}), {"Balamor": "vb"}),
                         ["Iroha", "Tenzen", "narrator-0"])
        self.assertEqual(ec.missing(ec.plan(LINES, VOICES), VOICES), [])

    def test_the_plan_as_read(self):
        out = []
        total = ec.describe(LINES, ec.plan(LINES, {"Balamor": "vb"}), {"Balamor": "vb"}, log=out.append)
        self.assertEqual(out[0], "4 lines")
        self.assertIn("NO VOICE in the collection", out[2])
        self.assertIn("context     4 requests, 90 characters spoken, plus ", out[4])
        self.assertEqual(total, 270)


class CutTest(unittest.TestCase):
    def test_each_turn_runs_to_the_next_ones_start(self):
        audio = pcm(1, 1) + pcm(1, 2) + pcm(0.5, 3)
        segments = [{"dialogue_input_index": 1, "start_time_seconds": 1.0, "end_time_seconds": 1.5},
                    {"dialogue_input_index": 0, "start_time_seconds": 0.2, "end_time_seconds": 0.8},
                    {"dialogue_input_index": 1, "start_time_seconds": 1.6, "end_time_seconds": 1.9},
                    {"dialogue_input_index": 2, "start_time_seconds": 2.0, "end_time_seconds": 2.4}]
        self.assertEqual(ec.cut(audio, RATE, segments, 3), [pcm(1, 1), pcm(1, 2), pcm(0.5, 3)])

    def test_a_turn_the_reply_does_not_place_is_empty(self):
        segments = [{"dialogue_input_index": 0, "start_time_seconds": 0.0}, {"dialogue_input_index": 9}]
        self.assertEqual(ec.cut(pcm(1), RATE, segments, 2), [pcm(1), b""])

    def test_only_raw_pcm_can_be_cut(self):
        self.assertEqual(ec.pcm_rate("pcm_44100"), 44100)
        with self.assertRaises(ValueError):
            ec.pcm_rate("mp3_44100_128")


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name) / "compare"
        self.masters = em.Masters(Path(self.tmp.name) / "masters", now=lambda: 5)

    def test_every_line_gets_a_clip_each_way_and_a_second_run_sends_nothing(self):
        client, log = FakeClient(), []
        requests = ec.plan(LINES, VOICES)
        results, extras = ec.run(client, LINES, requests, self.out, log=log.append, masters=self.masters)
        self.assertEqual((results, extras), ({"single": None, "context": None, "dialogue": None}, []))
        self.assertEqual([c[0] for c in client.calls], ["speech"] * 8 + ["dialogue"])
        for way in ec.WAYS:
            self.assertEqual(sorted(p.name for p in (self.out / way).iterdir()),
                             ["001-Balamor.wav", "002-Balamor.wav", "003-Iroha.wav", "004-Balamor.wav"])
        with wave.open(str(self.out / "dialogue" / "003-Iroha.wav")) as w:
            self.assertEqual((w.getframerate(), w.getnchannels(), w.getnframes()), (RATE, 1, RATE))
        ledger = [json.loads(row) for row in (self.masters.root / "ledger.jsonl").read_text().splitlines()]
        self.assertEqual(len(ledger), 9)
        self.assertEqual(ledger[1], {"time": 5, "digest": em.digest("speech", requests["single"][1]["body"]),
                                     "model": "eleven_v4", "way": "single", "lines": [2], "characters": 8,
                                     "request-id": "r2", "character-cost": "8"})
        index = [json.loads(row) for row in (self.masters.root / "index.jsonl").read_text().splitlines()]
        self.assertEqual(index[1], {"digest": ledger[1]["digest"], "call": "speech", "body": {
            "voice_id": "vb", "text": "Hm? Her?", "model": "eleven_v4", "output_format": "pcm_48000",
            "seed": ec.seed_of("Balamor", "Hm? Her?")}}, "what a kept reply answers can be read back")
        self.assertFalse((self.out / "requests").exists(), "nothing paid for lives in the output folder")
        self.assertEqual(ledger[-1]["lines"], [1, 2, 3, 4])
        again = FakeClient()
        ec.run(again, LINES, requests, self.out, log=log.append, masters=self.masters)
        self.assertEqual(again.calls, [], "what was paid for is kept")
        self.assertEqual(len((self.masters.root / "ledger.jsonl").read_text().splitlines()), 9)
        self.assertIn("single: 4 requests, 0 sent now, the rest already kept", log)

    def test_only_a_request_that_differs_is_sent_again(self):
        quiet = lambda _: None  # noqa: E731
        ec.run(FakeClient(), LINES, ec.plan(LINES, VOICES, same=True), self.out, ways=("context",), log=quiet, masters=self.masters)
        client = FakeClient()
        ec.run(client, LINES, ec.plan(LINES, VOICES, same=True), self.out, ways=("single", "context"), log=quiet, masters=self.masters)
        self.assertEqual([c[1]["text"] for c in client.calls],
                         ["Oho! Look who we have here!", "Hm? Her?"],
                         "a line with no context of its speaker's own is, alone, the request already kept")
        other = FakeClient()
        ec.run(other, LINES, ec.plan(LINES, VOICES, model="eleven_v4_turbo"), self.out, ways=("single",), log=quiet, masters=self.masters)
        self.assertEqual(len(other.calls), 4, "another model is another request")

    def test_one_way_failing_leaves_the_others(self):
        log = []
        results, _ = ec.run(FakeClient(fail_dialogue=True), LINES, ec.plan(LINES, VOICES), self.out, log=log.append, masters=self.masters)
        self.assertIsNone(results["single"])
        self.assertIsInstance(results["dialogue"], el.ApiError)
        self.assertIn("dialogue: stopped after 0 requests sent: ElevenLabs answered 400: "
                      "this model does not do dialogue", log)
        self.assertFalse((self.out / "dialogue").exists())

    def test_the_spare_turns_of_a_dialogue_are_kept_and_listed(self):
        requests = ec.plan(LINES, VOICES, scripts=SCRIPTS)
        _, extras = ec.run(FakeClient(), LINES, requests, self.out, ways=("dialogue",), log=lambda _: None, masters=self.masters)
        self.assertEqual(extras, [
            {"file": "dialogue/extra/02-01-rewind-Balamor.wav", "role": "rewind", "voice": "Balamor",
             "text": "Hm? Her?"},
            {"file": "dialogue/extra/02-02-response-narrator-0.wav", "role": "response", "voice": "narrator-0",
             "text": "Iroha, I...I love you!"}])
        for extra in extras:
            self.assertTrue((self.out / extra["file"]).exists())
        self.assertEqual(sorted(p.name for p in (self.out / "dialogue").glob("*.wav")),
                         ["001-Balamor.wav", "002-Balamor.wav", "003-Iroha.wav", "004-Balamor.wav"],
                         "the line said again is not the line's clip")
        text = ec.page("t", LINES, ("dialogue",), extras=extras)
        self.assertIn('<td>the player&#x27;s answer</td><td class="who">narrator-0</td><td>Iroha, I...I love you!</td>'
                      '<td><audio controls preload="none" src="dialogue/extra/02-02-response-narrator-0.wav">', text)

    def test_the_page_plays_each_way_beside_the_line(self):
        text = ec.page("Three ways: 261:34", LINES, ("single", "dialogue"), "a <note>")
        self.assertIn('<td class="who">Iroha</td><td>M-master... &lt;Gurgle&gt;...</td>'
                      '<td><audio controls preload="none" data-way="single" src="single/003-Iroha.wav"></audio></td>'
                      '<td><audio controls preload="none" data-way="dialogue" src="dialogue/003-Iroha.wav">', text)
        self.assertNotIn('data-way="context"', text)
        self.assertIn("a &lt;note&gt;", text)
        self.assertIn("""<button onclick="scene('dialogue')">dialogue</button>""", text)


if __name__ == "__main__":
    unittest.main()
