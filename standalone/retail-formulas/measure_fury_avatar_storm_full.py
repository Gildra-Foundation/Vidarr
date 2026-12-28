"""Measure Avatar of the Storm with Improved Raging Blow and Wrath and Fury.

Use BINARY NEW_FOLDER [--simc PATH] to freeze both --avatar-storm-full
forecasts before external verification. Use --check FOLDER to audit a bundle
offline. The reduced --avatar-storm series has its own files and controls.
"""

from dataclasses import replace
from functools import partial

import measure_fury_avatar_storm as reduced
import measure_fury_cooldowns as study
import verify_fury_avatar_storm_full as verify
import verify_fury_rotation as base


def check_predictions(frozen):
    for row in frozen.values():
        base.check(row, improved_raging_blow="1", wrath_and_fury="1")
    reduced.check_predictions(frozen)


SERIES = replace(
    reduced.SERIES,
    name="avatar-storm-full",
    script=__file__,
    adapter=verify,
    extra=reduced.SERIES.extra.union({"improved_raging_blow", "wrath_and_fury"}),
    check_predictions=check_predictions,
)
predictions = partial(study.predictions, series=SERIES)
compare = partial(study.compare, series=SERIES)
audit = partial(study.audit, series=SERIES)
run = partial(study.run, series=SERIES)
gains = reduced.gains
show = reduced.show


if __name__ == "__main__":
    study.main(SERIES, __doc__, show)
