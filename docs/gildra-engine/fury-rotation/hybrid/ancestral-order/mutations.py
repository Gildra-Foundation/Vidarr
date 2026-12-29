from pathlib import Path
from functools import partial
import sys

sys.path.insert(0, str(Path.cwd()))
import mutate_fury as m

m.SUITES["ties"] = (
    tuple(["fury::racial::grants::", "fury::static_priority::windows::ancestral_call"]),
    [
        [
            "swap_0",
            "fury/racial.rs",
            "mut rank = [0, 1, 2, 3]",
            "mut rank = [1, 0, 2, 3]",
        ],
        [
            "swap_1",
            "fury/racial.rs",
            "mut rank = [0, 1, 2, 3]",
            "mut rank = [0, 2, 1, 3]",
        ],
        [
            "swap_2",
            "fury/racial.rs",
            "mut rank = [0, 1, 2, 3]",
            "mut rank = [0, 1, 3, 2]",
        ],
        [
            "unsummed_rounding",
            "fury/racial.rs",
            "totals.ratings.map(f64::round)",
            "totals.ratings",
        ],
        [
            "deny_ties",
            "fury/racial.rs",
            "totals.ratings[rank[slot - 1]] +=",
            "if rating[rank[1]] == rating[rank[2]] { return Err(Error::Stats); } totals.ratings[rank[slot - 1]] +=",
        ],
        [
            "lowest",
            "fury/racial.rs",
            "rating[b].total_cmp(&rating[a])",
            "rating[a].total_cmp(&rating[b])",
        ],
    ],
)
if __name__ == "__main__":
    for _, file, old, new in m.SUITES["ties"][1]:
        m.replace(Path(file).read_text(), old, new)
    m.cargo_test = partial(m.cargo_test, timeout=600)
    raise SystemExit(m.main())
