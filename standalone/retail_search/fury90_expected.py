"""One ordered batch of deterministic expected values. No trials or cached DPS."""

from math import isfinite
import subprocess


def evaluate(exe, actor, inputs):
    lines = tuple(inputs)
    if not lines or any(not s.endswith("\n") or s.count("\n") != 1 for s in lines):
        raise ValueError("one equipped row followed by one line per outfit required")
    result = subprocess.run(
        [exe, actor],
        input="".join(lines),
        text=True,
        stdout=subprocess.PIPE,
        timeout=120,
        check=True,
    )
    values = list(map(float, result.stdout.splitlines()))
    if len(values) != len(lines) or not all(isfinite(x) and x > 0 for x in values):
        raise ValueError("invalid expected DPS batch")
    return values
