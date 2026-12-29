"""One source change per executable, using only the two targeted modules."""

import mutate_fury as m

ROOT = "fury/rotation/hybrid/"
D = ROOT + "paired/differences.rs"
G = ROOT + "gear.rs"
M = ROOT + "gear/many.rs"
R = ROOT + "horizon/solve/shortlist.rs"
m.SUITES["gaps"] = (
    ("fury::rotation::hybrid::gear::gaps::", "fury::rotation::hybrid::paired::differences::tests::"),
    [
        ("omit_last", D, "ids.iter().enumerate()", "ids.iter().take(2).enumerate()"),
        ("self_pairs", D, "if a != b {", "if true {"),
        ("bound", D, "b >= size", "b > size"),
        ("no_order", D, "a >= b", "a > b"),
        ("wrong_difference", D, "damage[a] - damage[b]", "damage[a] + damage[b]"),
        ("population", D, "n * (n - 1.)", "n * n"),
        ("damage_units", D, ".sqrt() / seconds", ".sqrt()"),
        ("incomplete", D, "self.groups != groups", "false"),
        ("mean", D, "diff / n", "diff / (n+1.)"),
        ("nan", D, "error.is_finite().then_some", "true.then_some"),
        ("unshared", M, "Differences::plan(&ids, &mut contrasts);", ""),
        ("skip_reduce", R, "self.differences.observe(&self.damage);", ""),
        ("wrong_leader", G, "let leader = standings[0].index;", "let leader = 0;"),
        ("reindex", G, "g.leader = finalists[g.leader].0;", "g.leader += 0;"),
        (
            "flipped",
            G,
            "score.dps - scores[leader].dps",
            "scores[leader].dps-score.dps",
        ),
        (
            "drop_uncertainty",
            G,
            "g.delta_dps + simultaneous_width * g.standard_error",
            "g.delta_dps",
        ),
        ("strict", G, "close |= upper >= 0.;", "close |= upper > 0.;"),
        ("ignore_overflow", G, "if !upper.is_finite() {", "if false {"),
    ],
)

if __name__ == "__main__":
    raise SystemExit(m.main())
