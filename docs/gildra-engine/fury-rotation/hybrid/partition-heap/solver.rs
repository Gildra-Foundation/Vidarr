// Appended to the existing allocation meter by measure.py.
use retail_formulas::{
    fury::rotation::hybrid::{Equipment, GearCheck, GearScreen},
    selection::partition,
};
use std::{collections::BTreeSet, io::Write};

const MAX_HEAP: usize = 32 * 1024 * 1024;
const OFFSETS: [usize; 5] = [0, 1, 4, 9, 11];

// Every nonzero difference between these offsets is unique mod 32.
// A shift gives the next market with no repeated pair of alternatives.
fn directory(m: usize) -> [usize; 6] {
    let mut ids = [0; 6];
    for (i, offset) in OFFSETS.iter().enumerate() {
        ids[i + 1] = (m + offset) % 32 + 1;
    }
    ids
}

fn persist(
    file: &mut fs::File,
    checks: &[GearCheck<'_>],
    picks: &[usize],
    groups: usize,
    seed: u64,
    tied: bool,
) -> (usize, usize, usize) {
    assert_eq!(checks.len(), 32);
    let mut ratios = BTreeSet::new();
    let mut deltas = BTreeSet::new();
    let mut positive = 0;
    for (m, check) in checks.iter().enumerate() {
        let ids = directory(m);
        let rows = check.ranking();
        assert_eq!(
            (rows.len(), check.groups(), check.seed()),
            (6, groups, seed)
        );
        let leader = rows[0];
        let mut seen = [false; 6];
        let mut close = false;
        for row in rows {
            let i = row.standing.index;
            assert!(!std::mem::replace(&mut seen[i], true));
            assert!(row.score.dps.is_finite() && row.score.dps > 0.);
            let (pick, gain) = row.against_pick.unwrap();
            assert_eq!(pick, picks[m]);
            assert!(gain.percent.is_finite() && gain.standard_error_pp.is_finite());
            ratios.insert((ids[pick], ids[i]));
            for &j in &ids {
                if j < ids[i] {
                    deltas.insert((j, ids[i]));
                }
            }
            let gap = row.against_leader.unwrap();
            assert_eq!(gap.leader, leader.standing.index);
            assert_eq!(gap.delta_dps, row.score.dps - leader.score.dps);
            assert!(gap.standard_error.is_finite() && gap.standard_error >= 0.);
            if i == gap.leader || tied {
                assert_eq!((gap.delta_dps, gap.standard_error), (0., 0.));
            }
            if i != gap.leader {
                close |= gap.delta_dps + 2. * gap.standard_error >= 0.;
                positive += usize::from(gap.standard_error > 0.);
            }
            writeln!(file, "{groups} {seed} {m} {row:?}").unwrap();
        }
        assert_eq!(check.directly_close(2.).unwrap(), close);
    }
    file.flush().unwrap();
    assert_eq!(deltas.len(), 352);
    if tied {
        assert_eq!((ratios.len(), positive), (192, 0));
    } else {
        assert!(positive > 0);
    }
    (ratios.len(), deltas.len(), positive)
}

fn main() {
    let a: Vec<_> = std::env::args().skip(1).collect();
    let actor = match a[0].as_str() {
        "Elkardia" => Control::Elkardia,
        "MID1" => Control::Mid1,
        "MID2" => Control::Mid2,
        _ => panic!(),
    };
    let workers: usize = a[1].parse().unwrap();
    let tied = match a[2].as_str() {
        "tied" => true,
        "varied" => false,
        _ => panic!(),
    };
    let text = fs::read_to_string(&a[3]).unwrap();
    let profile = actor.load_static(&text).unwrap();
    assert_eq!(
        profile.excluded_omnium().len(),
        if actor == Control::Mid2 { 5 } else { 0 }
    );
    let base = profile.candidate();
    let mut file = fs::File::create_new(&a[4]).unwrap();
    let start = begin();
    let options: Vec<_> = (0..32)
        .map(|m| {
            let ids = directory(m);
            std::array::from_fn::<_, 5, _>(|i| {
                let id = ids[i + 1] as f64;
                let mut stats = base.items[0];
                if tied {
                    // Preserve total armor while keeping both key columns distinct.
                    stats.armor -= id;
                    stats.bonus_armor += id;
                } else {
                    stats.strength += id;
                    stats.ratings[1] += 3. * id;
                    stats.ratings[3] += id % 4.;
                }
                [stats]
            })
        })
        .collect();
    let keys = options
        .iter()
        .map(|one| {
            one.iter()
                .map(|[s]| {
                    let [c, h, m, v] = s.ratings;
                    [s.strength, s.armor, s.bonus_armor, c, h, m, v].map(f64::to_bits)
                })
                .collect()
        })
        .collect::<Vec<Vec<_>>>();
    assert_eq!(partition(&keys, 32).unwrap(), vec![0..32]);
    let screens: Vec<_> = options
        .iter()
        .map(|one| {
            base.screen_gear(one, workers, |items| {
                Ok(Equipment {
                    items,
                    full_plate: base.full_plate,
                    weapons: base.weapons,
                })
            })
            .unwrap()
        })
        .collect();
    let picks: Vec<_> = screens
        .iter()
        .map(|s| s.predictions().next().unwrap().0)
        .collect();
    let config = Comparison {
        branch: profile.branch(),
        timing: SlayerTiming::M70,
        duration_us: 120_000_000,
        seed: 634577,
        groups: 32,
        workers,
        batch_size: 32,
    };
    let (checks, n) = GearScreen::verify_many(screens, config, 2.).unwrap();
    let first = end(start);
    assert_eq!(n, 33);
    let check_edges = persist(&mut file, &checks, &picks, 32, config.seed, tied);

    // Keep the original baseline. The confirmation peak includes every
    // retained allocation from above, even if it dies during the second pass.
    begin();
    let (checks, n) = GearCheck::confirm_many(checks, 256, workers).unwrap();
    let second = end(start);
    assert_eq!(n, 33);
    let next = config
        .seed
        .wrapping_add(0x9e37_79b9_7f4a_7c15u64.wrapping_mul(32u64 << 32));
    let refine_edges = persist(&mut file, &checks, &picks, 256, next, tied);
    for (groups, (peak, live), (ratios, deltas, positive)) in
        [(32, first, check_edges), (256, second, refine_edges)]
    {
        assert!(peak > 0 && live <= peak && peak <= MAX_HEAP);
        println!(
            "{actor:?},{},{workers},{groups},32,33,192,{ratios},{deltas},{positive},{peak},{live}",
            a[2]
        );
    }
    black_box((checks, keys));
}
