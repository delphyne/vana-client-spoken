"""event_options.py: from the tests of a parameter to the options a browser offers."""

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "helper"))
import event_options as eo  # noqa: E402


class OptionsTest(unittest.TestCase):
    def test_a_parameter_is_itself_or_the_local_it_was_copied_to(self):
        self.assertEqual(eo.param_of(0x1002, {}), 0)
        self.assertEqual(eo.param_of(0x1009, {}), 7)
        self.assertEqual(eo.param_of(0x1001, {}), None, "the option the event sends back, not a parameter")
        self.assertEqual(eo.param_of(5, {5: 3}), 3)

    def test_an_ifs_kind_is_the_low_four_bits_of_its_byte(self):
        # Norg's event 277 tests its eighth parameter with 0x80, which the client reads as 0, equal (FUN_100afd10)
        def block(kind):
            code = bytes([0x03, 0x00, 0x00, 0x09, 0x10,                         # 0: a local takes Z9, parameter 8
                          0x02, 0x00, 0x00, 0x00, 0x80, kind, 0x15, 0x00,       # 5: IF it is immediate 0, else to 21
                          0x2B, 0x87, 0xC0, 0x0F, 0x01, 0x01, 0x80, 0x21,       # 13: a line, 20: the end
                          0x2B, 0x87, 0xC0, 0x0F, 0x01, 0x02, 0x80, 0x21])      # 21: another line, 28: the end
            return {"code": code, "imm": [1, 0, 0], "events": {277: 0}}
        texts = {13: "Seek the crystal.", 21: "Head back to your home nation."}
        for kind in (0x00, 0x80):
            self.assertEqual(eo.tests(block(kind), 277, texts), [
                {"param": 7, "value": 1, "holds": ["Seek the crystal."], "else": ["Head back to your home nation."]}])
        for kind in (0x01, 0x81):
            self.assertEqual(eo.tests(block(kind), 277, texts), [
                {"param": 7, "value": 1, "holds": ["Head back to your home nation."], "else": ["Seek the crystal."]}])

    def test_a_test_of_size_or_bits_is_kept_as_what_it_asks_of_the_parameter(self):
        # FUN_100afd10 with A the first operand and B the second: 2 A > B, 3 A < B, 4 A >= B, 5 A <= B,
        # 6 and 9 A & B, 7 A != B, 8 not both 0, 10 B has a bit A lacks
        def block(kind, swap=False, number=3):
            a, b = (0x00, 0x00), (0x00, 0x80)             # the local the parameter is in, and immediate 0
            if swap:
                a, b = b, a
            code = bytes([0x03, 0x00, 0x00, 0x09, 0x10, 0x02, *a, *b, kind, 0x15, 0x00,
                          0x2B, 0x87, 0xC0, 0x0F, 0x01, 0x01, 0x80, 0x21,
                          0x2B, 0x87, 0xC0, 0x0F, 0x01, 0x02, 0x80, 0x21])
            return {"code": code, "imm": [number, 0, 0], "events": {1: 0}}
        texts = {13: "next", 21: "jumped"}

        def asked(kind, **kw):
            found = eo.tests(block(kind, **kw), 1, texts)
            return [(t.get("kind", "=="), t["value"], t["holds"]) for t in found]
        self.assertEqual(asked(0x82), [(">", 3, ["next"])])
        self.assertEqual(asked(0x02, swap=True), [("<", 3, ["next"])], "3 > the parameter")
        self.assertEqual(asked(0x03), [("<", 3, ["next"])])
        self.assertEqual(asked(0x04), [(">=", 3, ["next"])])
        self.assertEqual(asked(0x05, swap=True), [(">=", 3, ["next"])], "3 <= the parameter")
        self.assertEqual(asked(0x06), [("has a bit of", 3, ["next"])])
        self.assertEqual(asked(0x09, swap=True), [("has a bit of", 3, ["next"])])
        self.assertEqual(asked(0x07), [("==", 3, ["jumped"])], "not equal, as kind 1")
        self.assertEqual(asked(0x08, number=0), [("==", 0, ["jumped"])], "not both 0, against 0: not 0")
        self.assertEqual(asked(0x08), [], "against another number it always holds")
        self.assertEqual(asked(0x0A), [("lacks a bit of", 3, ["next"])])
        self.assertEqual(asked(0x0A, swap=True), [], "not followed")
        self.assertEqual(asked(0x0B), [], "the client has no such kind")
        self.assertEqual(asked(0x02, number=0xFFFFFFFF), [(">", -1, ["next"])], "a signed number")
        self.assertEqual(asked(0x00, number=0xFFFFFFFE), [("==", 0xFFFFFFFE, ["next"])], "as the server sends it")
        minus = eo.tests(block(0x00, number=0xFFFFFFFE), 1, texts)
        self.assertEqual([v["value"] for v in eo.choices(minus)[0]["values"]], [0xFFFFFFFE, 0])

    def test_a_parameters_values_are_one_for_each_way_its_tests_come_out(self):
        size = [{"param": 7, "kind": ">=", "value": 3, "holds": ["Rank three."], "else": ["A beginner."]}]
        self.assertEqual(eo.choices(size), [{"param": 7, "values": [{"value": 2, "says": "A beginner."},
                                                                    {"value": 3, "says": "Rank three."}]}],
                         "the two sides of the size; 0 comes out as 2 does")
        self.assertEqual([o["params"] for o in eo.options(size)[1]], [[0, 0, 0, 0, 0, 0, 0, 2], [0, 0, 0, 0, 0, 0, 0, 3]])
        both = size + [{"param": 7, "value": 3, "holds": ["Exactly three."], "else": []}]
        self.assertEqual([v["value"] for v in eo.choices(both)[0]["values"]], [2, 3, 4], "below, on it and above")
        bits = [{"param": 0, "kind": "has a bit of", "value": 4, "holds": ["Seen it."], "else": ["New."]},
                {"param": 0, "kind": "lacks a bit of", "value": 1, "holds": ["No key."], "else": []}]
        self.assertEqual(eo.choices(bits), [{"param": 0, "values": [
            {"value": 0, "says": "No key."}, {"value": 1, "says": "New."}, {"value": 4, "says": "Seen it."},
            {"value": 5, "says": "Seen it."}]}], "neither bit, each alone, and both")
        below = [{"param": 1, "kind": "<", "value": 0, "holds": ["never"], "else": ["always"]}]
        self.assertEqual(eo.choices(below), [{"param": 1, "values": [{"value": 0, "says": "always"}]}],
                         "a parameter is not asked for a number below 0")

    def test_one_parameter_is_its_values_and_otherwise(self):
        found = [{"param": 0, "value": 1, "holds": ["He claims that not even the crystal is enough to illuminate it."],
                  "else": ["I must confess my trepidation."]}]
        params, opts = eo.options(found)
        self.assertEqual(params, [0])
        self.assertEqual(opts, [
            {"params": [1], "label": 'parameter 1 = 1: "He claims that not even the crystal is enoug..."'},
            {"params": [], "label": 'parameter 1 = 0: "I must confess my trepidation."'}])

    def test_two_parameters_are_every_combination(self):
        found = [{"param": 6, "value": 1, "holds": ["Why am I here?"], "else": ["As I waited."]},
                 {"param": 7, "value": 1, "holds": ["Our world."], "else": ["Not everyone."]},
                 {"param": 6, "value": 1, "holds": ["later"], "else": []}]
        params, opts = eo.options(found)
        self.assertEqual(params, [6, 7])
        self.assertEqual([o["params"] for o in opts], [[0, 0, 0, 0, 0, 0, 1, 1], [0, 0, 0, 0, 0, 0, 1], [0, 0, 0, 0, 0, 0, 0, 1], []])
        self.assertEqual(opts[1]["label"], 'parameter 7 = 1: "Why am I here?"; parameter 8 = 0: "Not everyone."')

    def test_a_parameters_choices_are_its_values_and_otherwise_with_what_each_says(self):
        found = [{"param": 7, "value": 1, "holds": ["Our world."], "else": ["Not everyone."]},
                 {"param": 7, "value": 63, "holds": [], "else": ["later"]},
                 {"param": 3, "value": 0, "holds": ["The prompt."], "else": ["The cutscene."]}]
        self.assertEqual(eo.choices(found), [
            {"param": 3, "values": [{"value": 0, "says": "The prompt."}, {"value": 1, "says": "The cutscene."}]},
            {"param": 7, "values": [{"value": 1, "says": "Our world."}, {"value": 63, "says": ""},
                                    {"value": 0, "says": "Not everyone."}]}])

    def test_a_value_none_of_the_tests_names_stands_for_otherwise(self):
        found = [{"param": 3, "value": 0, "holds": ["The prompt."], "else": ["The cutscene."]}]
        self.assertEqual([o["params"] for o in eo.options(found)[1]], [[], [0, 0, 0, 1]])

    def test_too_many_combinations_are_not_listed(self):
        found = [{"param": p, "value": 1, "holds": ["a"], "else": ["b"]} for p in range(4)]
        self.assertEqual(eo.options(found), ([0, 1, 2, 3], None))
        self.assertEqual(eo.options([]), ([], None))


if __name__ == "__main__":
    unittest.main()
