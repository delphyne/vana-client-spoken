"""elevenlabs_render.py without a network: that a line's request is the one already paid for, which context a
line shared by scenes takes, the voice lock, what stops a run, and the pack builder's side."""

import struct
import json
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
import elevenlabs_render as er  # noqa: E402

LINES = [
    {"speaker": "Balamor", "text": "Oho! Look who we have here!"},
    {"speaker": "Balamor", "text": "Hm? Her?"},
    {"speaker": "Iroha", "text": "M-master... <Gurgle>..."},
    {"speaker": "", "text": "The wind howls."},
]
VOICES = {"Balamor": "vb", "Iroha": "vi", "narrator-0": "vn"}


def item(n, role="line"):
    return {"role": role, "line": n if role == "line" else None, "of": n, "speaker": LINES[n]["speaker"],
            "text": LINES[n]["text"]}


ANSWER = {"role": "response", "line": None, "of": None, "speaker": "", "text": "What happened?"}
SCENE = [[item(0), item(1)], [item(1, "rewind"), ANSWER, item(2)], [item(3)]]
PCM = struct.pack("<h", 7) * 4800


class FakeClient:
    def __init__(self, fail_at=None):
        self.calls, self.fail_at = [], fail_at

    def speech(self, **body):
        if self.fail_at == len(self.calls):
            raise el.ApiError(401, "quota_exceeded")
        self.calls.append(body)
        return {"request-id": f"r{len(self.calls)}", "character-cost": "4"}, PCM


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.masters = em.Masters(self.dir / "masters", now=lambda: 9)


class RequestTest(Base):
    def test_a_lines_request_is_the_comparisons_context_request(self):
        compared = ec.plan(LINES, VOICES, scripts=SCENE)["context"]
        ours = er.requests_for(LINES, SCENE, VOICES)
        self.assertEqual([em.digest("speech", r["body"]) for r in ours],
                         [em.digest("speech", r["body"]) for r in compared], "so what that paid for is found")
        self.assertEqual(ours[2]["body"], {
            "voice_id": "vi", "text": "M-master... [gurgles]...", "model": "eleven_v4", "output_format": "pcm_48000",
            "seed": er.seed_of("Iroha", "M-master... <Gurgle>..."),
            "previous_text": "Hm? Her? What happened?", "next_text": ""})
        self.assertEqual(ours[3]["body"]["voice_id"], "vn", "a line nobody says is the narrator's")

    def test_what_makes_a_request_new(self):
        base = em.digest("speech", er.requests_for(LINES, SCENE, VOICES)[1]["body"])
        for change in ({"model": "eleven_v4_turbo"}, {"context_chars": 10}, {"player_word": "friend"}):
            other = er.requests_for(LINES, SCENE, VOICES, **change)
            same = em.digest("speech", other[1]["body"]) == base
            self.assertEqual(same, change == {"player_word": "friend"}, change)   # no line here names the player
        self.assertNotEqual(em.digest("speech", er.requests_for(LINES, SCENE, dict(VOICES, Balamor="new"))[1]["body"]), base)

    def test_a_line_in_two_scenes_takes_the_context_already_paid_for(self):
        first, second = [[item(1), item(3)]], [[item(0), item(1)]]
        self.assertEqual(er.requests_for(LINES, first + second, VOICES)[1]["body"]["next_text"], "The wind howls.",
                         "nothing kept: its first scene's")
        paid = er.requests_for(LINES, second, VOICES)[1]
        self.masters.store("speech", paid["body"], PCM)
        chosen = er.requests_for(LINES, first + second, VOICES, self.masters)[1]
        self.assertEqual(chosen["body"], paid["body"], "the scene it was rendered in, though another now comes first")

    def test_a_kept_line_is_not_sent_again_when_only_its_neighbours_change(self):
        before = [[item(0), item(2)]]                      # line 1 has no voice yet: it is not in the script
        paid = er.requests_for(LINES, before, VOICES)
        for r in (paid[0], paid[2]):
            self.masters.store("speech", r["body"], PCM)
        after = er.requests_for(LINES, [[item(0), item(1), item(2)]], VOICES, self.masters)
        self.assertEqual(after[0]["body"], paid[0]["body"], "asked for as it was, though a line now follows it")
        self.assertEqual(after[0]["body"]["next_text"], paid[0]["body"]["next_text"])
        self.assertTrue(after[0]["body"]["next_text"].startswith("M-master"), "Iroha's line, not the new one between")
        self.assertEqual(after[0].get("context"), "as kept")
        self.assertEqual(after[2]["body"], paid[2]["body"])
        self.assertFalse(self.masters.has("speech", after[1]["body"]), "the new line is the one to send")
        self.assertEqual(after[1]["body"]["previous_text"], "Oho! Look who we have here!", "with the context of now")
        self.assertNotIn("context", after[1])
        table, todo = er.coverage(after, self.masters)
        self.assertEqual([r["items"][0]["line"] for r in todo], [1, 3], "and the narrator's, never rendered")
        shown = [dict(LINES[0], speaker="???"), *LINES[1:]]     # the decoder learns the name the game shows
        renamed = er.requests_for(shown, [[item(0), item(1), item(2)]], dict(VOICES, **{"???": "vb"}), self.masters)
        self.assertNotEqual(er.seed_of("???", LINES[0]["text"]), paid[0]["body"]["seed"])
        self.assertEqual(renamed[0]["body"], paid[0]["body"], "the same voice and words: the take it has, seed and all")
        revoiced = er.requests_for(LINES, [[item(0), item(1), item(2)]], dict(VOICES, Balamor="new"), self.masters)
        self.assertFalse(self.masters.has("speech", revoiced[0]["body"]), "a change to the line itself is a new request")

    def test_a_line_no_script_holds_is_said_alone(self):
        requests = er.requests_for(LINES, [[item(0)]], VOICES)
        self.assertEqual((requests[2]["lines"], requests[2]["body"]["previous_text"]), ([2], ""))


class LockTest(Base):
    def test_a_new_voice_is_added_and_a_changed_one_is_not_taken_unasked(self):
        locked = {"Balamor": "vb", "Iroha": "vi", "Tenzen": "vt"}
        account = {"Balamor": "vb2", "Iroha": "vi", "Arciela": "va"}
        voices, added, changed, gone = er.relock(locked, account)
        self.assertEqual((added, changed, gone), (["Arciela"], ["Balamor"], ["Tenzen"]))
        self.assertEqual(voices, {"Balamor": "vb", "Iroha": "vi", "Tenzen": "vt", "Arciela": "va"})
        self.assertEqual(er.relock(locked, account, True)[0]["Balamor"], "vb2")

    def test_a_speaker_without_a_voice_of_their_name_takes_their_pool_voice(self):
        pools = {"Iroha": "iroha", "Wyatt": "hume_m_adult-0", "Amar": "hume_m_adult-1", "Balamor": "hume_m_adult-0"}.get
        voices = er.Voices({"Balamor": "vb", "hume_m_adult-0": "vh0"}, pools)
        self.assertEqual([voices.get(n) for n in ("Balamor", "Wyatt", "Amar", "Iroha", "Nobody", "")],
                         ["vb", "vh0", None, None, None, None], "a voice named as the speaker wins; a pool voice must be locked")
        self.assertEqual((voices.key("Wyatt"), voices.key("Balamor"), voices.key("Amar")), ("hume_m_adult-0", "Balamor", None))
        lines = [{"speaker": n, "text": "Hello."} for n in ("Balamor", "Wyatt", "Amar")]
        requests = er.requests_for(lines, er.whole_script(lines), voices)
        self.assertEqual([r["body"]["voice_id"] for r in requests], ["vb", "vh0", None])
        self.assertEqual([r["items"][0].get("pool") for r in requests], [None, "hume_m_adult-0", "hume_m_adult-1"])
        table, _ = er.coverage(requests, self.masters)
        self.assertEqual(er.stops(table, 0), ["no voice in the ffxi collection named Amar or hume_m_adult-1 (their pool voice)"])
        out = []
        er.report(table, out.append)
        self.assertTrue(out[2].endswith("vh0  (hume_m_adult-0)"), out[2])

    def test_a_speaker_who_shares_a_characters_voice_takes_it(self):
        class Designs:
            speakers = {"Cait Sith": "cait-sith", "Cait Sith Naoi": "cait-sith", "Iroha": "iroha"}

            def voice_for_speaker(self, name):
                return self.speakers.get(name)
        shares = er.shares_of(Designs())
        self.assertEqual((shares("Cait Sith Naoi"), shares("Cait Sith"), shares("Iroha"), shares("Gottna")),
                         ("Cait Sith", None, None, None))
        voices = er.Voices({"Cait Sith": "vc", "hume_m_adult-0": "vp"}, lambda name: "hume_m_adult-0", shares)
        self.assertEqual((voices.get("Cait Sith Naoi"), voices.key("Cait Sith Naoi")), ("vc", "Cait Sith"))
        self.assertEqual(voices.key("Gottna"), "hume_m_adult-0")
        named = er.Voices({"Cait Sith": "vc", "Cait Sith Naoi": "vn"}, None, shares)
        self.assertEqual(named.get("Cait Sith Naoi"), "vn", "a voice of their own name comes first")

    def test_the_pool_voice_is_the_casts_then_the_census(self):
        (self.dir / "voices.json").write_text(json.dumps({"moss": {"default": "hume_m_adult-0", "Wyatt": "hume_m_adult-1",
                                                                    "Zeid": "zeid", "Cait Sith": "cait-sith"}}))
        (self.dir / "census.json").write_text("{}")
        pools = er.pool_of(self.dir / "voices.json", self.dir / "census.json")
        self.assertEqual((pools("Wyatt"), pools("Nobody"), pools("default")), ("hume_m_adult-1", None, None))
        self.assertEqual((pools("Zeid"), pools("Cait Sith")), (None, None), "a design of their own is no pool voice")
        er.cast_lock({})   # the committed cast and census load

    def test_the_lock_is_a_file(self):
        path = self.dir / "lock.json"
        self.assertEqual(er.load_lock(path), {})
        er.write_lock({"Iroha": "vi", "Balamor": "vb"}, path)
        self.assertEqual(er.load_lock(path), {"Balamor": "vb", "Iroha": "vi"})
        self.assertIn('"collection": "ffxi"', path.read_text())


class SliceTest(Base):
    def test_coverage_counts_what_is_kept_and_what_is_left(self):
        requests = er.requests_for(LINES, SCENE, VOICES)
        self.masters.store("speech", requests[0]["body"], PCM)
        table, todo = er.coverage(requests, self.masters)
        self.assertEqual(table["Balamor"], {"lines": 2, "kept": 1, "characters": 8, "voice_id": "vb"})
        self.assertEqual([r["lines"] for r in todo], [[1], [2], [3]])
        self.assertEqual(er.coverage(requests, self.masters, ["Iroha"])[1], [requests[2]])
        out = []
        self.assertEqual(er.report(table, out.append), 8 + 24 + 15)
        self.assertEqual(out[-1], "4 lines: 1 kept, 3 to send, 47 characters")

    def test_what_stops_a_run_before_it_spends(self):
        table, _ = er.coverage(er.requests_for(LINES, SCENE, {"Balamor": "vb"}), self.masters)
        self.assertEqual(er.stops(table, 100, budget=50, allowance=20), [
            "no voice in the ffxi collection named Iroha", "no voice in the ffxi collection named narrator-0",
            "100 characters is over the budget of 50", "100 characters is over the 20 the account has left this month"])
        ready, _ = er.coverage(er.requests_for(LINES, SCENE, VOICES), self.masters)
        self.assertEqual(er.stops(ready, 100, budget=100, allowance=100), [])

    def test_a_pooled_speaker_sent_is_held_on_their_pool_voice(self):
        item = lambda voice, pool=None: {"items": [{"voice": voice, **({"pool": pool} if pool else {})}]}  # noqa: E731
        with tempfile.TemporaryDirectory() as tmp:
            fixed = Path(tmp) / "cast_voices.yaml"
            sent = [item("Aldo"), item("Wyatt", "hume_m_adult-1"), item("Wyatt", "hume_m_adult-1"), item("", "narrator-0")]
            self.assertEqual(er.hold_sent(sent, fixed), ["Wyatt"])
            self.assertEqual(fixed.read_text(), '"Wyatt": hume_m_adult-1\n')
            self.assertEqual(er.hold_sent(sent, fixed), [])

    def test_each_reply_is_kept_as_it_arrives(self):
        requests = er.requests_for(LINES, SCENE, VOICES)
        sent, error = er.send(FakeClient(fail_at=2), requests, self.masters, log=lambda _: None)
        self.assertEqual((sent, str(error)), (2, "ElevenLabs answered 401: quota_exceeded"))
        table, todo = er.coverage(requests, self.masters)
        self.assertEqual((sum(r["kept"] for r in table.values()), len(todo)), (2, 2), "the two paid for are not lost")
        client = FakeClient()
        self.assertEqual(er.send(client, todo, self.masters, log=lambda _: None), (2, None))
        self.assertEqual(er.coverage(requests, self.masters)[1], [])


class KeptTest(Base):
    def test_the_pack_builder_is_given_audio_from_what_is_kept(self):
        kept = er.Kept(LINES, SCENE, self.masters, self.dir / "cache", VOICES)
        self.assertEqual(len(kept.missing()), 4)
        er.send(FakeClient(), kept.requests, self.masters, log=lambda _: None)
        self.assertEqual(kept.missing(), [])
        self.assertEqual(kept.spoken_for(LINES[2]), "M-master... [gurgles]...")
        row = {"speaker": "Iroha", "text": LINES[2]["text"]}
        wav = kept.wav_for(row)
        self.assertEqual(wav.parent, self.dir / "cache" / "elevenlabs")
        wav.parent.mkdir(parents=True)
        kept.synthesise("unused", "Iroha", wav)
        with wave.open(str(wav)) as w:
            self.assertEqual((w.getframerate(), w.getnframes(), w.readframes(1)), (48000, 4800, struct.pack("<h", 7)))
        self.assertEqual(kept.engine_record()["voices"], {"Balamor": "vb", "Iroha": "vi", "narrator-0": "vn"})
        self.assertEqual(kept.voice_for(""), "narrator-0")

    def test_a_voice_not_locked_is_missing_whatever_is_kept(self):
        self.assertEqual(len(er.Kept(LINES, SCENE, self.masters, self.dir, {"Balamor": "vb"}).missing()), 4)


if __name__ == "__main__":
    unittest.main()
