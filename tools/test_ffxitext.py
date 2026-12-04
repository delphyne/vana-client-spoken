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

    def test_a_long_wait_takes_its_two_number_bytes_with_it(self):
        raw = b"The crystal resonates deep within your soul!\x7f\x38\xc8\x00"   # a wait of 200
        self.assertEqual(clean(raw, with_speaker=False)[1:], ("The crystal resonates deep within your soul!", False))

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
        # the game's curly quotes are kept curly; its e-acute is a pair Shift-JIS lacks, a letter of the font's
        self.assertEqual(clean(b"\x87\xb2Emptiness\x87\xb3 caf\x88\x69", with_speaker=False)[1],
                         "\u201cEmptiness\u201d caf\u00e9")

    def test_latin_rows(self):
        # the same cases as vana-client's dat::font::tests::latin_pairs_plain
        c = lambda raw: clean(raw, with_speaker=False)[1]
        self.assertEqual(c(b"Voil\x88\x60 fa\x88\x67ade M\x88\x64rchen bless\x88\x68d jalape\x88\x71os"),
                         "Voil\u00e0 fa\u00e7ade M\u00e4rchen bless\u00e8d jalape\u00f1os")
        self.assertEqual((c(b"x\x88\x40"), c(b"x\x88\x7e"), c(b"x\x88\x80")), ("x\u00c0", "x\u00fe", "x\u00ff"))
        self.assertEqual(c(b"Besch\x85\xdbtzen F\x85\xc3uste G\x85\xd5ttlich Gro\x85\xbeschwert \x85\xbbber"),
                         "Besch\u00fctzen F\u00e4uste G\u00f6ttlich Gro\u00dfschwert \u00dcber")
        self.assertEqual(c(b"voil\x85\xbf t\x85\xc9te fr\x85\xc7re re\x85\xc6u o\x85\xd8 \x85\xa6a \x85\xa8t\x85\xc8"),
                         "voil\u00e0 t\u00eate fr\u00e8re re\u00e7u o\u00f9 \u00c7a \u00c9t\u00e9")
        self.assertEqual((c(b"x\x85\x9f"), c(b"x\x85\xde")), ("x\u00c0", "x\u00ff"))
        self.assertEqual(c(b"\x85\x6b\x85\x60oui\x85\x60\x85\x7b"), "\u00ab\u00a0oui\u00a0\u00bb")
        self.assertEqual(c(b"\x85\x5cil \x85\x4cil n\x85\x70 1 \x85\x56 2 \x85\x57 3\x85\x45 \x85\x80"),
                         "\u0153il \u0152il n\u00b0 1 \u2013 2 \u2014 3\u2026 \u00bf")
        for raw in (b"\x85\x41", b"\x85\x4d", b"\x85\x4f", b"\x85\x50", b"\x85\x5d", b"\x85\x81", b"\x85\x9e",
                    b"\x85\xdf", b"\x88\x81"):
            self.assertEqual(c(b"a" + raw + b"b"), "ab", raw)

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
