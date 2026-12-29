"""Exercise the initial paired margins in the Rust solo and shared paths."""

import mutate_fury as m

SOLO = "fury/rotation/hybrid/gear.rs"
MANY = "fury/rotation/hybrid/gear/many.rs"
CHECK = "plan.keep_for_final(lead, se).map_err(|_| Error::Stats)?"
EDITS = [
    (
        "solo",
        SOLO,
        "self.pilot_gaps = self.initial_gaps()?;",
        "self.pilot_gaps = Box::default();",
    ),
    ("different_leader", SOLO, "if gap.leader != leader", "if false"),
    (
        "use_leader_id",
        SOLO,
        "Ok((row.standing.index, -gap.delta_dps",
        "Ok((leader, -gap.delta_dps",
    ),
    (
        "wrong_sign",
        SOLO,
        "-gap.delta_dps, gap.standard_error",
        "gap.delta_dps, gap.standard_error",
    ),
    (
        "marginal",
        SOLO,
        "-gap.delta_dps, gap.standard_error",
        "-gap.delta_dps, row.score.standard_error",
    ),
    (
        "reverse_lists",
        MANY,
        "refined.iter_mut().zip(gaps)",
        "refined.iter_mut().rev().zip(gaps)",
    ),
    (
        "missing_pairs",
        MANY,
        "if self.pilot_gaps.len() != self.ranking.len()",
        "if false",
    ),
    ("refinement_only", MANY, CHECK, "false"),
    ("drop_first_winner", MANY, CHECK, f"lead > 0. && {CHECK}"),
    ("strict", MANY, CHECK, f"{CHECK} && (se == 0. || lead < 3.3 * se)"),
    ("rounded", MANY, CHECK, f"{CHECK} || lead <= (3.3 * se).next_up()"),
    ("ignore_nan", MANY, CHECK, "plan.keep_for_final(lead, se).unwrap_or(false)"),
    ("pilot_decides", MANY, "if close.is_empty()", "if false"),
]
m.SUITES["pilot"] = (("fury::rotation::hybrid::gear::many::focus::",), EDITS)

if __name__ == "__main__":
    raise SystemExit(m.main())
