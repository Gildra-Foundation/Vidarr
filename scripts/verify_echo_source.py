"""Check the exact SimC source and DBC inputs for the Echo sensitivity scenario."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from verify_holy_spells import BUILD, ENGINE, capture

REVISION = "23531295509a45365c45538c209a764583879d9b"


def source(engine):
    binary = engine / "simc"
    spells = capture(binary)
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=engine, text=True).strip() != REVISION:
        raise ValueError("Unexpected SimC checkout")

    def query(sid):
        text = subprocess.check_output([binary, f"spell_query=spell.id={sid}"], text=True, timeout=30)
        if not all(token in text for token in [BUILD + " Live", "git build HEAD " + ENGINE, f"(id={sid})"]):
            raise ValueError("Wrong DBC")
        return text

    mastery, echo = query(77485), query(77489)
    if not (re.search(r"^#1 \(id=68102\).*\n +Base Value: .* SP Coefficient: 0\.908437 ", mastery, re.M)
            and "Mastery Affects Points (285)" in mastery and "direct healing spells" in mastery
            and re.search(r"^Duration +: 4 seconds$", echo, re.M) and "Rolling Periodic (334)" in echo
            and re.search(r"^#1 \(id=68109\).*Periodic Heal \(8\): every 2 seconds", echo, re.M)):
        raise ValueError("Review updated Echo spell data")

    files = {}
    for path, required in {
        "dbc/generated/sc_scale_data.inc": [r"// Mastery\s+\{[^}]*?\b46,\s*//\s*90\s+\}"],
        "player/player.cpp": [r"base.mastery\s*= 8\.0;", r"apply_combat_rating_dr\( RATING_MASTERY,"],
        "class_modules/priest/sc_priest.hpp": [r"s->result_total \* p\(\).composite_mastery_value\(\)"],
        "action/residual_action.hpp": [r"current_amount = old_amount \* ticks_left;",
                                       r"current_amount / dot->ticks_left_fractional\(\)"],
        "action/action.cpp": [r"case dot_behavior_e::DOT_ROLLING:[^:]+return dot->time_to_next_full_tick\(\) \+ triggered_duration;"],
    }.items():
        raw = subprocess.check_output(["git", "show", f"{REVISION}:engine/{path}"], cwd=engine)
        if not all(re.search(pattern, raw.decode()) for pattern in required):
            raise ValueError("Review " + path)
        files[path] = hashlib.sha256(raw).hexdigest()
    return dict(revision=REVISION, files=files, binarySha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
                holy=spells, echo=dict(passive=77485, effect=77489, coefficient=.908437, level90Divisor=46,
                                      base=8, period=2, duration=4, rolling=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("engine", type=Path)
    print(json.dumps(source(parser.parse_args().engine.resolve()), indent=2))
