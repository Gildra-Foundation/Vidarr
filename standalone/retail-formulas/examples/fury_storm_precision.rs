//! BINS WORKERS SEED GROUPS adaptive|buffered|checked|fixed [charge|MID1|MID2] [blade]
//! Use 1 and charge for the exact swing clock with a variable opening delay.
//! Compare five omissions, or six with MID blade, to the same 120-second base.
#[path = "support/elkardia.rs"]
mod elkardia;
#[path = "support/mid.rs"]
mod mid;
use elkardia::{control, GEAR, MAIN, OFF};
use retail_formulas::{
    armor::Armor,
    fury::rotation::{
        hybrid::{Candidate, Horizon, Precision},
        Grid, Resolution,
    },
};

const OMIT: [u32; 6] = [0, 136735, 112279, 112268, 136069, 117404];
const DURATION_US: u64 = 120_000_000;

fn main() {
    let mut args = std::env::args().skip(1);
    let bins: u8 = args.next().unwrap().parse().unwrap();
    let workers: usize = args.next().unwrap().parse().unwrap();
    let seed: u64 = args.next().unwrap().parse().unwrap();
    let groups: usize = args.next().unwrap().parse().unwrap();
    let mode = args.next().unwrap();
    let opening = args.next();
    let charge = opening.is_some();
    let mid = match opening.as_deref() {
        Some("MID1") => Some(1),
        Some("MID2") => Some(2),
        Some("charge") | None => None,
        _ => panic!("expected charge, MID1, MID2 or no opening flag"),
    };
    let blade = match args.next().as_deref() {
        None => false,
        Some("blade") if mid.is_some() => true,
        _ => panic!("blade requires MID1 or MID2"),
    };
    assert!(
        args.next().is_none()
            && matches!(mode.as_str(), "fixed" | "adaptive" | "buffered" | "checked")
    );
    assert!(if charge { bins == 1 } else { bins >= 2 });
    assert!(workers > 0 && (2..=u32::MAX as usize).contains(&groups));

    let (models, omissions) = if let Some(index) = mid {
        let profiles = mid::controls(index, blade);
        let candidates = profiles
            .iter()
            .map(mid::Profile::candidate)
            .collect::<Vec<_>>();
        (
            Horizon::prepare_slayer_charge(&candidates, workers).unwrap(),
            profiles
                .iter()
                .map(|p| p.omission(&profiles[0]))
                .collect::<Vec<_>>(),
        )
    } else {
        let selected = elkardia::entries(
            true,
            &[
                112281, 119139, 134032, 137004, 137003, 137002, 136451, 136735,
            ],
        );
        assert_eq!(selected.len(), 70);
        assert!(OMIT[1..].iter().all(|&id| selected.contains(&(id, 1))));
        let builds = OMIT.map(|id| control(&selected, id));
        let candidates = builds.each_ref().map(|build| Candidate {
            build,
            race: "blood_elf",
            items: &GEAR,
            full_plate: true,
            weapons: [&MAIN, &OFF],
            target: Armor::RAID_81.into(),
            resolution: Resolution {
                rage: Grid::Exact,
                weapon_bins: bins,
            },
        });
        let models = if charge {
            Horizon::prepare_charge(&candidates, workers)
        } else {
            Horizon::prepare_many(&candidates, workers)
        }
        .unwrap();
        (models, OMIT.iter().map(u32::to_string).collect())
    };
    let (confirmation, counts, rows, refs, gains, pilot) = if mode != "fixed" {
        let goal = Precision {
            // Compare nominal allocation with a stricter planning target.
            target_se_pp: if mode == "adaptive" { 0.08 } else { 0.065 },
            min_batches: 128,
            max_batches: 4096,
        };
        let r = if mode == "checked" {
            Horizon::compare_checked(&models, DURATION_US, seed, groups, goal, 0.08, workers)
        } else {
            Horizon::compare_adaptive(&models, DURATION_US, seed, groups, goal, workers)
        }
        .unwrap();
        let target = if mode == "checked" {
            0.08
        } else {
            goal.target_se_pp
        };
        assert_eq!(r.met, r.gains.iter().all(|g| g.standard_error_pp <= target));
        assert_eq!(r.pilot_gains.len(), omissions.len() - 1);
        (
            r.seeds,
            r.counts,
            r.estimates,
            r.references,
            r.gains,
            Some(r.pilot_gains),
        )
    } else {
        let (rows, gains) = Horizon::compare(&models, DURATION_US, seed, groups, workers).unwrap();
        let refs = vec![rows[0].dps; omissions.len() - 1];
        (
            vec![seed; omissions.len()],
            vec![groups; omissions.len()],
            rows,
            refs,
            gains,
            None,
        )
    };
    let size = omissions.len();
    assert_eq!(
        (counts.len(), rows.len(), refs.len(), gains.len()),
        (size, size, size - 1, size - 1)
    );
    let standings = Horizon::standings(rows[0].dps, &gains, 5, 2.).unwrap();
    println!("omit,bins,mode,seed,groups,confirmation_seed,count,dps,se,reference_dps,gain_pct,gain_se_pp,pilot_se_pp,work,paired_dps,rank,contender");
    for (i, omit) in omissions.into_iter().enumerate() {
        // The paired omission is a single CSV cell, as in the TSV reference.
        let omit = if omit.contains(',') {
            format!("\"{omit}\"")
        } else {
            omit
        };
        let r = &rows[i];
        let rank = standings.iter().position(|v| v.index == i).unwrap() + 1;
        let standing = standings[rank - 1];
        let count = counts[i];
        let confirmation = confirmation[i];
        // A shorter confirmation uses only the matching baseline prefix.
        let (reference, gain, se) = if i == 0 {
            (r.dps, 0., 0.)
        } else {
            let g = gains[i - 1];
            (refs[i - 1], g.percent, g.standard_error_pp)
        };
        let initial = match &pilot {
            None => String::new(),
            Some(_) if i == 0 => "0".to_string(),
            Some(p) => p[i - 1].standard_error_pp.to_string(),
        };
        println!(
            "{omit},{bins},{mode},{seed},{groups},{confirmation},{count},{},{},{reference},{gain},{se},{initial},{},{},{rank},{}",
            r.dps, r.standard_error, r.work, standing.paired_dps,u8::from(standing.contender)
        );
    }
}
