//! pick|winner|paired|full SEED WORKERS GROUPS [CONFIRM_GROUPS]. Keep race, stats,
//! weapon phases and points per tree fixed, without asserting path legality.
#[path = "support/thane.rs"]
mod thane;

use retail_formulas::{
    fury::{
        rotation::hybrid::{Horizon, Ranked, SlayerTiming},
        Fury,
    },
    talent,
};
use std::io::{self, Write};

const DURATION: u64 = 120_000_000;
// Two choice nodes and three one-point substitutions in the same trees.
const CHANGES: [(u32, u32); 5] = [
    (119112, 112267), // Powerful Enrage -> Frenzied Enrage
    (118834, 117389), // Thorim's Might -> Gathering Clouds
    (112215, 112205), // Wrecking Throw -> Thunder Clap
    (112219, 112245), // Bounding Stride -> Overwhelming Rage
    (118836, 117413), // Steadfast as the Peaks -> Crashing Thunder
];

fn variant(base: &[(u32, u8)], mask: usize) -> Vec<(u32, u8)> {
    let mut entries = base.to_vec();
    for (i, (from, to)) in CHANGES.into_iter().enumerate() {
        if mask & (1 << i) == 0 {
            continue;
        }
        let [a, b] = [from, to].map(|id| talent(id).unwrap());
        assert_eq!(a.tree, b.tree);
        if i < 2 {
            assert!(a.choice && b.choice && a.node == b.node);
        }
        let slot = entries.iter_mut().find(|e| **e == (from, 1)).unwrap();
        slot.0 = to;
    }
    entries
}

fn prepare(workers: usize) -> Vec<Horizon> {
    let profile = thane::selected();
    let builds: Vec<Fury> = (0..1 << CHANGES.len())
        .map(|mask| thane::control(&variant(&profile, mask), 0))
        .collect();
    let inputs: Vec<_> = builds.iter().map(thane::candidate).collect();
    let mut models = Horizon::prepare_thane_variable_charge(&inputs, workers).unwrap();
    for m in &mut models {
        m.set_variable_timing(SlayerTiming::M70).unwrap();
    }
    models
}

fn save(out: &mut impl Write, stage: &str, rows: &[Ranked]) -> io::Result<()> {
    for row in rows {
        let s = row.standing;
        let f = row.forecast;
        writeln!(
            out,
            "{stage}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}\t{}",
            s.index,
            row.seed,
            row.groups,
            f.dps,
            f.standard_error,
            s.gain_pct,
            s.standard_error_pp,
            row.rank,
            u8::from(s.contender),
            f.lightning_dps,
            f.rampage_casts,
            f.clap_casts,
            f.rend_dps
        )?;
    }
    out.flush()
}

fn main() -> io::Result<()> {
    let mut args = std::env::args().skip(1);
    let mode = args.next().unwrap();
    let seed = args.next().unwrap().parse().unwrap();
    let workers = args.next().unwrap().parse().unwrap();
    let groups = args.next().unwrap().parse().unwrap();
    let confirm = args.next().map(|n| n.parse::<usize>().unwrap());
    assert!(args.next().is_none() && confirm.is_some() == (mode != "full"));
    assert!(matches!(
        mode.as_str(),
        "pick" | "winner" | "paired" | "full"
    ));
    let models = prepare(workers);
    let mut out = io::BufWriter::new(io::stdout().lock());
    writeln!(out,"stage\tmask\tseed\tgroups\tdps\tse\tgain_pct\tgain_se_pp\trank\tcontender\tlightning\trampages\tclaps\trend")?;
    let top = if mode == "pick" { 5 } else { 1 };
    let mut screen = Horizon::screen(&models, DURATION, seed, groups, workers, top, 2.).unwrap();
    if matches!(mode.as_str(), "winner" | "paired") {
        screen = screen.retain_top(5);
    }
    if let Some(n) = confirm {
        save(&mut out, "screen", screen.ranking())?;
        if mode == "paired" {
            let leader = screen
                .ranking()
                .iter()
                .find(|r| r.rank == 1)
                .unwrap()
                .standing
                .index;
            let (verified, contrasts) = screen.confirm_against_leader(n, workers).unwrap();
            save(&mut out, "verify", verified.ranking())?;
            writeln!(out, "leader\tmask\tchange_pct\tse_pp\tunpaired_se_pp")?;
            for (row, g) in verified.ranking().iter().zip(contrasts) {
                writeln!(
                    out,
                    "{leader}\t{}\t{}\t{}\t{}",
                    row.standing.index, g.percent, g.standard_error_pp, g.unpaired_error_pp
                )?;
            }
            return out.flush();
        }
        let verified = screen.confirm(n, workers).unwrap();
        save(&mut out, "verify", verified.ranking())
    } else {
        save(&mut out, "full", screen.ranking())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::{BTreeMap, BTreeSet};

    #[test]
    fn paired_substitutions_preserve_tree_budgets_and_exclude_conflicting_choices() {
        let base = thane::selected();
        let budget = |entries: &[(u32, u8)]| {
            let mut used = BTreeSet::new();
            let mut totals = BTreeMap::new();
            for &(id, rank) in entries {
                let t = talent(id).unwrap();
                assert!(!t.choice || used.insert(t.node));
                *totals.entry(t.tree).or_insert(0_u32) += u32::from(rank);
            }
            totals
        };
        let mut unique = BTreeSet::new();
        for mask in 0..1 << CHANGES.len() {
            let v = variant(&base, mask);
            assert_eq!(budget(&v), budget(&base));
            assert!(unique.insert(v));
        }
        assert_eq!(unique.len(), 32);
        assert_eq!(variant(&base, 0), base);
    }
}
