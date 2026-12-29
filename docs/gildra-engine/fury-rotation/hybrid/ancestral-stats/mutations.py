from pathlib import Path
from functools import partial
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

m.SUITES["grants"] = (
    tuple(["fury::racial::grants::", "fury::racial::tests::"]),
    [
        ["one_stack", "fury/racial.rs", "3. * 0.643087", "1. * 0.643087"],
        [
            "truncate_each",
            "fury/racial.rs",
            "(3. * 0.643087 * scale + 0.001).trunc()",
            "3. * (0.643087 * scale + 0.001).trunc()",
        ],
        [
            "rounded_rating",
            "fury/racial.rs",
            "(1.716 * scale + 0.001).trunc()",
            "(1.716 * scale + 0.001).round()",
        ],
        [
            "pick_low",
            "fury/racial.rs",
            "rating[b].total_cmp(&rating[a])",
            "rating[a].total_cmp(&rating[b])",
        ],
        ["always_top", "fury/racial.rs", "rank[slot - 1]", "rank[0]"],
        [
            "raw_cutoff",
            "fury/racial.rs",
            "totals.ratings.map(f64::round)",
            "totals.ratings",
        ],
        ["allow_ties", "fury/racial.rs", "rating[rank[1]] == rating[rank[2]]", "false"],
        [
            "short_window",
            "fury/racial.rs",
            "Self::Fireblood => 8_000",
            "Self::Fireblood => 7_000",
        ],
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["grants"][1]:
        m.replace(Path(file).read_text(), old, new)
    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
