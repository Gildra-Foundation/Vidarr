"""Alter evidence in memory. Neither the solver nor the committed files change."""

from copy import deepcopy
import json
import unittest

from check import HERE, inventory, verify_row


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trace = inventory("party-intake/rows.csv")
        cls.caps = inventory("party-prepared/markets.csv")

    def rejected(self, row, mode, job, actor, edits):
        verify_row(row, job, actor, mode, self.trace, self.caps)
        for edit in edits:
            with self.subTest(line=edit.__code__.co_firstlineno):
                modified = deepcopy(row)
                edit(modified)
                with self.assertRaises(ValueError):
                    verify_row(modified, job, actor, mode, self.trace, self.caps)

    def test_control_requires_all_the_losers_on_a_different_seed(self):
        row = json.loads((HERE / "runs/control-8.json").read_text())[2]
        self.rejected(
            row,
            "control",
            8,
            2,
            [
                lambda r: r["control"]["ranking"].pop(),
                lambda r: r["control"].update(seed=634577),
                lambda r: r["actor"].update(excluded_omnium=[]),
                lambda r: r["control"]["ranking"][0].update(dps=float("nan")),
                lambda r: r["audit"]["audit"]["reasons"].update(head=0),
                lambda r: r["audit"].update(complete_market=True),
            ],
        )

    def test_paired_check_requires_equipped_and_frozen_candidates(self):
        row = json.loads((HERE / "runs/plate-10.json").read_text())[0]
        self.rejected(
            row,
            "plate",
            10,
            0,
            [
                lambda r: r["checked"]["ranking"].pop(),
                lambda r: r["frozen"]["predictions"][0].update(lots=[1, 2]),
                lambda r: r["checked"]["ranking"][1].update(gain_pct=0.25),
                lambda r: r["checked"]["ranking"][1].update(se_pp=-1),
                lambda r: r["summary"].update(leader=0),
                lambda r: r["actor"].update(race="dwarf"),
            ],
        )

    def test_refinement_must_change_both_seed_and_work(self):
        path = next((HERE / "runs").glob("plate-0+*.json"))
        row = json.loads(path.read_text())[27]
        self.rejected(
            row,
            "plate",
            9,
            0,
            [
                lambda r: r["refined"].update(groups=4096),
                lambda r: r["refined"].update(seed=r["checked"]["seed"]),
                lambda r: r.pop("refined"),
                lambda r: r["refined"].update(seed=r["checked"]["seed"] + 1),
                lambda r: r["checked"]["ranking"][0]["vs_pick"].update(index=0),
                lambda r: r["refined"]["ranking"][1]["vs_pick"].update(gap_pct=1),
                lambda r: r["refined"]["ranking"][2]["vs_pick"].update(se_pp=-1),
                lambda r: r["checked"]["ranking"][0].update(contender=False),
                lambda r: r["refined"]["ranking"][1].update(se=float("inf")),
                lambda r: r["frozen"].update(width_se=3),
                lambda r: r["summary"].update(
                    unresolved=not r["summary"]["unresolved"]
                ),
            ],
        )


if __name__ == "__main__":
    unittest.main()
