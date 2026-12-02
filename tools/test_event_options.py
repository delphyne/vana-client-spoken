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
