"""Tests for the Python text cleaner. It cleans as vana-client does for a mod
(dat/font.rs: decode_sjis, then plain); the first block began as a mirror of
the Windower addon's text.clean cases and keeps its name."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ffxitext  # noqa: E402
from ffxitext import clean, expand, player_token, variants  # noqa: E402

PROMPT = b"\x7f\x31"
AUTO_PROMPT = b"\x7f\x34\x01"


class CleanMirrorsLua(unittest.TestCase):
    def test_speaker_and_prompt(self):
        self.assertEqual(clean(b"Iroha : Welcome, traveler." + PROMPT), ("Iroha", "Welcome, traveler.", True))

    def test_narration(self):
        self.assertEqual(clean(b"Some narration here."), ("", "Some narration here.", False))

    def test_colour_codes(self):
        self.assertEqual(clean(b"Iroha : Bring \x1e\x03the key\x1e\x01 now.")[1], "Bring the key now.")

    def test_line_break(self):
        self.assertEqual(clean(b"Iroha : First line.\x07Second line.")[1], "First line. Second line.")

    def test_elements(self):
        # the element symbols are gaiji, which the client leaves out of a mod's text
        self.assertEqual(clean(b"Iroha : \xef\x1f and \xef\x24 crystals")[1], "and crystals")

    def test_music_note(self):
        # the game's own note (0x81ED) is no Shift-JIS character and goes; the standard one (0x81F4) stays
        self.assertEqual(clean(b"Hegouard : Make merry this night!\x81\xed" + PROMPT)[1], "Make merry this night!")
        self.assertEqual(clean(b"Balamor : hope to die!\x81\xf4" + PROMPT)[1], "hope to die!\u266a")

    def test_ideographic_space_and_star(self):
        self.assertEqual(clean(b"Iroha : \x81\x40indented\x81\x99")[1], "indented\u2606")

    def test_auto_prompt_stripped_not_prompted(self):
        self.assertEqual(clean(b"Iroha : So..." + AUTO_PROMPT + b"\x07So what?")[1:], ("So... So what?", False))


class PlayerTokenMirrorsLua(unittest.TestCase):
    def tok(self, speaker, line):
        return "|".join(player_token(speaker, line, "Tester"))

    def test_name_becomes_the_token(self):
        self.assertEqual(self.tok("Iroha", "Welcome, Tester."), "Iroha|Welcome, <player>.")

    def test_possessive_keeps_its_s(self):
        self.assertEqual(self.tok("Iroha", "Tester's legend."), "Iroha|<player>'s legend.")

    def test_every_occurrence(self):
        self.assertEqual(self.tok("Iroha", "Tester, Tester!"), "Iroha|<player>, <player>!")

    def test_whole_words_only(self):
        self.assertEqual(self.tok("Iroha", "Testers and Tester."), "Iroha|Testers and <player>.")
        self.assertEqual(self.tok("Iroha", "Attesters."), "Iroha|Attesters.")

    def test_player_as_speaker(self):
        self.assertEqual(self.tok("Tester", "Yes."), "<player>|Yes.")

    def test_no_name_no_change(self):
        self.assertEqual(player_token("Iroha", "Tester.", None)[1], "Tester.")
        self.assertEqual(ffxitext.PLAYER, "<player>")


class CleanDetails(unittest.TestCase):
    def test_speaker_prefix_must_be_short(self):
        long = b"x" * 40 + b" : y"
        self.assertEqual(clean(long)[0], "")

    def test_dat_entries_skip_speaker_rule(self):
        self.assertEqual(clean(b"Time : 5", with_speaker=False), ("", "Time : 5", False))

    def test_quotes_and_accent(self):
        # the game's curly quotes are kept curly; its e-acute is a pair Shift-JIS lacks, which the client drops
        self.assertEqual(clean(b"\x87\xb2Emptiness\x87\xb3 caf\x88\x69", with_speaker=False)[1],
                         "\u201cEmptiness\u201d caf")

    def test_game_apostrophe_and_german_marks(self):
        self.assertEqual(clean(b"Vana\x85\x52diel \x85\x44so\x85\x53", with_speaker=False)[1],
                         "Vana\u2019diel \u201eso\u201c")

    def test_full_width_forms_are_ascii(self):
        self.assertEqual(clean(b"pre\x81\x60sent\x81\x49", with_speaker=False)[1], "pre~sent!")

    def test_colour_codes_go_whatever_their_second_byte(self):
        self.assertEqual(clean(b"a \x1e\x02red\x1e\x01 word \x1f\x81x", with_speaker=False)[1], "a red word x")

    def test_str_input(self):
        self.assertEqual(clean("Iroha : Hi")[0:2], ("Iroha", "Hi"))


class Expand(unittest.TestCase):
    def test_plain_line_is_one_variant(self):
        self.assertEqual(expand(b"Who dares approach?" + PROMPT).variants, [b"Who dares approach?" + PROMPT])

    def test_choice_and_gender(self):
        e = expand(b"guide \x7f\x85[him/her] \x0c\x00[now/ later].")
        self.assertEqual(e.variants, [b"guide him now.", b"guide him  later.", b"guide her now.", b"guide her  later."])
        self.assertEqual(e.live_only, [])

    def test_plural_selector_and_player(self):
        self.assertEqual(expand(b"\x08, \x7f\x92\x01[it has/they have] gone").variants,
                         [b"<player>, it has gone", b"<player>, they have gone"])

    def test_live_only(self):
        self.assertEqual(expand(b"\n\x00 minutes").live_only, ["number"])
        self.assertEqual(expand(b"benefits of \x01\x05%\x82\x81\x80\x80 and").live_only, ["item"])
        self.assertEqual(expand(b"\x7f\x80\x01 odd").live_only, ["7f80"])
        self.assertEqual(expand(b"\n\x00").variants, [])

    def test_cap(self):
        many = b"[" + b"/".join(b"%d" % k for k in range(40)) + b"]"
        self.assertIn("too many variants", expand(b"\x0c\x00" + many).live_only)

    def test_variants_are_cleaned_and_deduped(self):
        v = variants(b"And \x7f\x85[his/her] legend.\x7f1")
        self.assertEqual(v, ["And his legend.", "And her legend."])
        self.assertEqual(variants(b"\x0c\x00[a/a]"), ["a"])
        self.assertEqual(ffxitext.PLAYER, "<player>")


if __name__ == "__main__":
    unittest.main()
