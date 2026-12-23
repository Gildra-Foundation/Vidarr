"""Resolve a prepared Fury loadout without SimC, its sources or combat reports."""

import hashlib
import json
from pathlib import Path

BUILD = "18428cd"
SCHEMA = 2
DEFAULT = Path(__file__).with_name("inputs") / "fury-cache.json"


def digest(data):
    return hashlib.sha256(data.encode()).hexdigest()


def load(path=DEFAULT):
    cache = json.loads(path.read_text())
    if cache["schema"] != SCHEMA or cache["simc"] != BUILD:
        raise ValueError("Incompatible Fury cache, rebuild with prepare.py")
    return cache


def resolve(cache, data):
    entry = cache["loadouts"].get(digest(data))
    if entry is None:
        raise ValueError("Unknown loadout, prepare this profile with prepare.py")
    params = {int(k): v for k, v in cache["effects"][entry["effects"]].items()}
    return entry["tree"], entry["stats"], params


def arguments(profile):
    tree, stats, params = profile
    return [
        tree,
        *map(str, stats),
        *(f"{key}={value}" for key, value in params.items()),
    ]


if __name__ == "__main__":
    import argparse
    import subprocess

    parser = argparse.ArgumentParser()
    parser.add_argument("rust")
    parser.add_argument("profile", type=Path)
    parser.add_argument("--cache", type=Path, default=DEFAULT)
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=392700)
    args = parser.parse_args()
    build = resolve(load(args.cache), args.profile.read_text())
    subprocess.run(
        [args.rust, str(args.iterations), str(args.seed), *arguments(build)], check=True
    )
