"""One source mutation per build in an isolated crate."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
from mutate import mutate

cases = [
    ("accept_everyone", "Wearer::from_profile(actor) != Ok(self.wearer)", "false"),
    ("ignore_race", "Wearer::from_profile(actor) != Ok(self.wearer)", "actor.candidate().build.level() != self.wearer.level()"),
    ("wrong_tag", "self.wearer\n", "Wearer::BloodElf81\n"),
]
for method in ["streamed", "exhaustive", "streamed_stat_only", "exhaustive_stat_only"]:
    call = "plate::" + method + "(actor,"
    cases.append((method, "self.check(actor)?;\n        " + call, call))
for method in ["streamed", "exhaustive"]:
    call = "plate::" + method
    cases.append((method + "_unreported", call + "(actor,", call + "_stat_only(actor,"))
    cases.append((method + "_blocked", call + "_stat_only(actor,", call + "(actor,"))

mutate(
    "prepared",
    ["snapshot", "catalog", "dbc", "levels", "intake", "prepared"],
    cases, 3, "raw_",
)
