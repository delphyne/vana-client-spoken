"""scene_script.py on small graphs: where ways rejoin, a menu's answers, and the scripts a fork makes."""

import sys
import unittest
import unittest.mock
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import scene_script as ss  # noqa: E402

S, E = ss.START, ss.END


def scene(texts, graph, menus=()):
    """Rows, lines and a block for messages at offsets 10, 20, ...: `texts` gives each one's wordings (a list;
    empty for a message nothing is voiced from), `menus` the offsets that are menus."""
    rows, lines = [], []
    for n, wordings in enumerate(texts):
        offset = (n + 1) * 10
        rows.append({"block_actor": 1, "offset": offset, "text_id": 100 + n,
                     "kind": "menu" if offset in menus else "say",
                     "text": "Well?\x07\x0bYes.\x07No!\x7f1" if offset in menus else ""})
        for text in wordings:
            lines.append({"speaker": "A", "text": text, "sources": [{"zone": 1, "event": 5, "text_id": 100 + n}]})
    block = {"actor": 1, "events": {5: 0}, "code": b"", "imm": []}
    with unittest.mock.patch.object(ss, "message_graph", lambda b, cs: graph):
        made = ss.scripts(rows, lines, [block], 5)
    return [[(i["role"], i["text"]) for i in script] for script in made]


class GraphTest(unittest.TestCase):
    def test_where_the_ways_rejoin(self):
        graph = {S: [(10, None)], 10: [(20, 0), (30, 1)], 20: [(40, None)], 30: [(40, None)], 40: [(E, None)]}
        self.assertEqual(ss.rejoin(graph), {S: 10, 10: 40, 20: 40, 30: 40, 40: E})
        skip = {S: [(10, None)], 10: [(20, None), (30, None)], 20: [(30, None)], 30: [(E, None)]}
        self.assertEqual(ss.rejoin(skip)[10], 30)

    def test_a_menus_answers(self):
        self.assertEqual(ss.menu_answers("How do you respond?\x07\x0bWhat happened?\x07Don't leave!\x7f1"),
                         ["What happened?", "Don't leave!"])
        self.assertEqual(ss.menu_answers(None), [])


class ScriptsTest(unittest.TestCase):
    def test_a_scene_with_no_fork_is_one_script(self):
        graph = {S: [(10, None)], 10: [(20, None)], 20: [(E, None)]}
        self.assertEqual(scene([["One."], ["Two."]], graph), [[("line", "One."), ("line", "Two.")]])

    def test_a_menu_stops_the_script_and_each_answer_is_its_own(self):
        graph = {S: [(10, None)], 10: [(20, None)], 20: [(30, 0), (40, 1)], 30: [(50, None)], 40: [(50, None)],
                 50: [(E, None)]}
        made = scene([["Before."], [], ["To yes."], ["To no."], ["After."]], graph, menus=(20,))
        self.assertEqual(made, [
            [("line", "Before.")],
            [("rewind", "Before."), ("response", "Yes."), ("line", "To yes.")],
            [("rewind", "Before."), ("response", "No!"), ("line", "To no.")],
            [("line", "After.")]])

    def test_a_way_that_says_nothing_makes_no_script(self):
        graph = {S: [(10, None)], 10: [(20, None), (30, None)], 20: [(30, None)], 30: [(E, None)]}
        self.assertEqual(scene([["Before."], ["Sometimes."], ["After."]], graph), [
            [("line", "Before.")], [("rewind", "Before."), ("line", "Sometimes.")], [("line", "After.")]])

    def test_a_line_with_two_wordings_is_two_branches(self):
        graph = {S: [(10, None)], 10: [(20, None)], 20: [(30, None)], 30: [(E, None)]}
        made = scene([["Before."], ["A tale of friendship.", "A tale of love."], ["After."]], graph)
        self.assertEqual(made, [
            [("line", "Before.")],
            [("rewind", "Before."), ("line", "A tale of friendship.")],
            [("rewind", "Before."), ("line", "A tale of love.")],
            [("line", "After.")]])

    def test_a_fork_inside_a_branch_and_a_loop_back(self):
        graph = {S: [(10, None)], 10: [(20, None), (50, None)], 20: [(30, None), (40, None)], 30: [(40, None)],
                 40: [(50, None)], 50: [(10, None), (E, None)]}
        made = scene([["One."], ["Two."], ["Three."], ["Four."], ["Five."]], graph)
        self.assertEqual(made, [
            [("line", "One.")],
            [("rewind", "One."), ("line", "Two.")],
            [("rewind", "Two."), ("line", "Three.")],
            [("line", "Four.")],
            [("line", "Five.")]])


if __name__ == "__main__":
    unittest.main()
