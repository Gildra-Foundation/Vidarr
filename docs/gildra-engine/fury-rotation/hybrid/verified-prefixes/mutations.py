"""One change at a time in a temporary Rust source tree."""

import mutate_fury as m

H = "fury/rotation/hybrid/"
M = H + "gear/many.rs"
B = H + "horizon/solve/bounded.rs"
S = H + "horizon/solve/shortlist.rs"
m.SUITES["prefixes"] = (
    (
        "fury::rotation::hybrid::gear::many::tests::prefixes_",
        "fury::rotation::hybrid::horizon::solve::shortlist::tests::prefixes_",
    ),
    [
        ("reuse_pilot", M, "*groups <= c.groups()", "*groups < c.groups()"),
        ("one_length", M, "groups.len() == 2", "groups.len() == 1"),
        ("last_request", M, "lengths[id].max(n)", "n"),
        ("wrong_depth", M, "config: Comparison { groups, ..config }", "config"),
        (
            "overreserve",
            M,
            "prior.checked_add(groups)",
            "prior.checked_add(config.groups)",
        ),
        ("wrong_gain", B, "result.gains[i - 1]", "result.gains[0]"),
        ("wrong_dps", B, "result.estimates[i].dps", "result.estimates[0].dps"),
        ("missing_baseline", B, "if i == start {", "if i == 0 {"),
        ("wrong_block", B, "start += n;", "start += 0;"),
        ("all_long", B, "repeat_n(plan.groups, n)", "repeat_n(self.groups, n)"),
        ("three_lengths", B, "1..=2", "1..=3"),
        (
            "no_first_equipped",
            B,
            "plan.models.first() != Some(&0)",
            "plan.models.is_empty()",
        ),
        ("swapped_span", B, "plans[0].groups != self.groups", "false"),
        ("oversize", B, "n > inputs.len()", "false"),
        ("loose_edge", B, "a >= n || b >= n", "a >= n || b > n"),
        ("mixed_counts", S, "n != counts[start]", "false"),
        ("drop_tail", S, "routes.len() != counts.len()", "false"),
        ("route_first", S, "(index, local)", "(0, local)"),
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
