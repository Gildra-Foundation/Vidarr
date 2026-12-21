"""Inject faults in memory and require a behavioural assertion, not a build failure."""
import contextlib
import io
import os
import unittest
from unittest.mock import patch

import combat_policy
import market_jobs
from test_combat_policy import ActualCombat

original = market_jobs.compile_policy


def mutation(kind):
    def compile_broken(req, policy):
        if kind == "drop":
            return
        if kind == "reverse":
            policy = dict(policy, rules=list(reversed(policy["rules"])))
        original(req, policy)
        actor = req["raid"]["parties"][0]["players"][0]
        if kind == "hidden":
            actor["rotation"]["priorityList"].insert(0, combat_policy.cast({"spellId": 2687}))
        if kind == "sign":
            gate = actor["rotation"]["priorityList"][0]["action"]["condition"]
            gate["cmp"]["op"] = "OpLe"
    return compile_broken


if __name__ == "__main__":
    if not all(os.getenv("GILDRA_ROTATION_" + key) for key in ("SCORE", "CASTS", "DB")):
        raise SystemExit("Set the three real-engine paths before running")
    for kind, test in (("drop", "test_priority"), ("reverse", "test_priority"),
                       ("hidden", "test_priority"), ("sign", "test_long_encounter")):
        with patch.object(market_jobs, "compile_policy", mutation(kind)), contextlib.redirect_stdout(io.StringIO()):
            result = unittest.TestResult()
            unittest.TestSuite([ActualCombat(test)]).run(result)
        if result.errors or result.skipped or len(result.failures) != 1:
            raise SystemExit(f"{kind}: expected an assertion, got {result.errors or result.skipped or 'survived'}")
        print(kind, "detected")
