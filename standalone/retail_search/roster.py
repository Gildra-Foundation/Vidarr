"""Classify talent strings once per search, outside numerical scoring."""

from pathlib import Path
import subprocess
from .search import search, Unsupported

BINARY = (
    Path(__file__).resolve().parents[1]
    / "retail-formulas/target/release/examples/roster"
)


def classify(spec, profile, *, binary=BINARY):
    if type(spec) != int or not 0 < spec <= 65535:
        raise ValueError("Invalid specialization")
    return subprocess.check_output(
        [binary, "--route", str(spec)], input=profile, text=True
    ).strip()


def search_profile(
    spec, profile, keys, adapters, simulate, *, binary=BINARY, **options
):
    """Only registered builders may score. Each still checks gear and encounter.

    A builder must raise Unsupported if any candidate is outside its domain.
    Exceptions from SimC itself propagate. A failed simulation is not an estimate.
    """

    def score(batch):
        route = classify(spec, profile, binary=binary)
        if route == "external" or route not in adapters:
            raise Unsupported("External screen required")
        return adapters[route](profile, batch)

    return search(keys, score, simulate, **options)
