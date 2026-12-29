"""Swap the resource rule or collapse a shared model key before testing."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

m.SUITES["gnome_cache"] = (
    ("fury::rotation::hybrid::gnome::",),
    [
        (
            "rotation_cap",
            "fury/rotation.rs",
            "self.rage_rules_for(race, recklessness)?",
            "self.rage_rules(recklessness)?",
        ),
        (
            "sustain_cap",
            "fury/sustain.rs",
            "self.rage_rules_for(race, false)?",
            "self.rage_rules(false)?",
        ),
        (
            "same_haste_key",
            "fury/rotation/hybrid/reuse.rs",
            "race: build.race_id(race)?,",
            'race: if race == "gnome" { 9 } else { build.race_id(race)? },',
        ),
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
