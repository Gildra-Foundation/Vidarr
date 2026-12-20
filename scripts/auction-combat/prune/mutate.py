"""Run individual source mutations in isolated, temporary modules."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
SERVER = ROOT.parents[1]/"forever-auction"


def check(directory, module, tests, edits):
    source = (directory/f"{module}.py").read_text()
    with tempfile.TemporaryDirectory() as work:
        if directory == SERVER:
            (Path(work)/"passive-necks.json").write_bytes((SERVER/"passive-necks.json").read_bytes())
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, (directory, ROOT, SERVER, ROOT.parent))))
        for old, new in [("", ""), *edits]:
            if old and source.count(old) != 1:
                raise ValueError(f"stale mutation {old}")
            Path(work, f"{module}.py").write_text(source.replace(old, new))
            p = subprocess.run([sys.executable, "-B", "-m", "unittest", tests],
                               cwd=work, env=env, capture_output=True, text=True)
            if (not old and p.returncode) or (old and (not p.returncode or "FAIL:" not in p.stderr)):
                raise ValueError((module, old, p.stderr[-500:]))
        print(module, len(edits))


if __name__ == "__main__":
    check(ROOT, "equivalence", "test_equivalence", [
        ("bool(small) and small == large[:len(small)]", "len(small) <= len(large)"),
        ("samples != seen[key]", "False"),
        ("variance/n/n", "variance/(n-1)/n"),
        ('row["score"]["engine"], body', 'body'),
        ('score["dpsError"]', '0'),
    ])
    check(ROOT, "pair", "test_pair", [
        ('items[1] != {"id": 12034, "randomSuffix": 12725}', 'True'),
    ])
    check(ROOT, "dependencies", "test_dependencies", [
        ("queue.extend(graph[node])", "pass"),
        ("not static or kind", "False or kind"),
        ("i < 0 or i >=", "False or i >="),
        ("other != series[0]", "False"),
    ])
    check(ROOT, "rounds", "test_rounds", [
        ("strict or card", "card"), ("strict or card", "strict"),
        ("upper < peak and", "True and"), ("upper < rate*cost", "True"),
        ("upper < peak and", "upper <= peak and"),
    ])
    check(ROOT, "calibrate_replay", "test_calibrate_replay", [
        ("changes and changes <=", "changes and changes !="),
        ("mapping.append(seen[k])", "mapping.append(i)"),
    ])
    check(ROOT, "branches", "test_branches", [
        ("x.state is None or ", ""), ("x.cost <= 0", "x.cost < 0"),
        ("not x.display and ", ""), ("or not x.available", ""),
        ("rows[j].cost < x.cost", "rows[j].cost <= x.cost"),
        ("x.scores != rows[j].scores", "False"),
    ])
    check(SERVER, "neck_equivalence", "test_neck_equivalence", [
        ("checksum(Path(binary)) == SCORER", "True"),
        ('"itemSwap" in actor', "False"), ('"database" in actor', "False"),
        ("any(item in config for item in IDS)", "False"),
        ("not neck.enchant and", "True and"),
        ("Worn(target, neck.suffix)", "Worn(target, 0)"),
    ])
    check(SERVER, "combat_batches", "test_neck_equivalence", [
        ("if self.share_necks:", "if False:"),
        ("unique.setdefault(key,gear)", "unique.setdefault(key,normalized)"),
    ])
