from unittest import TestCase
from .market_retained import enabled, state


class Membership(TestCase):
    def test_native_table_excludes_other_spell_links(self):
        line = '<li><a href="https://www.wowhead.com/spell=13">Tier</a> (2pc)</li>'
        html = f"<th>Set Bonus</th>\n{line}\n</table>\n{line}\n</html>"
        self.assertEqual(enabled(html), {13})
        self.assertEqual(enabled("<html></html>"), set())
        for broken in (
            html[:-7],
            html + html,
            html.replace("/spell=", "/other="),
            html.replace(line, line + "\n" + line),
        ):
            with self.assertRaises(ValueError):
                enabled(broken)

    def test_distinct_piece_ids_and_current_spec(self):
        db = {
            "equipped": {"1": [0] * 4 + [9], "2": [0] * 4 + [9]},
            "spells": {"9": [[2, 33, 66, 0], [2, 34, 65, 0], [2, 35, 0, 0]]},
        }
        self.assertEqual(state({"a": 1, "b": 1}, db, 66), ((1,), ()))
        self.assertEqual(state({"a": 1, "b": 2}, db, 66), ((1, 2), (33, 35)))
        db["spells"]["9"][0][-1] = 3
        with self.assertRaises(ValueError):
            state({"a": 1, "b": 2}, db, 66)
