use retail_formulas::fury::StrikePlan;
use std::process::Command;

#[test]
fn separate_hand_power() {
    let plan = StrikePlan::prepare(1000., 500., 0., 0, 0).unwrap();
    assert_eq!(
        plan.direct(96103, false).unwrap(),
        plan.direct(85384, false).unwrap() * 4.
    );
    assert_eq!(plan.direct(9999, false), None);
    assert!(StrikePlan::prepare(1000., -1., 0., 0, 0).is_err());
    assert!(StrikePlan::prepare(1000., 1000., 0., 3, 1).is_err());
}

#[test]
#[ignore = "SIMC must point to the pinned Live executable"]
fn controlled_simc_strikes() {
    let sim = std::env::var("SIMC").unwrap();
    let version = Command::new(&sim)
        .arg("spell_query=spell.id=383852@90")
        .output()
        .unwrap();
    let banner = String::from_utf8(version.stdout).unwrap();
    assert!(
        version.status.success()
            && banner.contains("18428cd")
            && banner.contains("12.1.0.69587 Live")
    );
    for rank in [1, 2] {
        let plan = StrikePlan::prepare(1427., 1427., 8., rank, rank).unwrap();
        let mut counts = [[0; 2]; 6];
        let mut worst = 0f64;
        for seed in [1, 2, 3, 4] {
            let talents = include_str!("probe.simc")
                .lines()
                .find(|l| l.starts_with("spec_talents="))
                .unwrap()
                .replace("spite:2", &format!("spite:{rank}"))
                .replace("cruelty:2", &format!("cruelty:{rank}"));
            let output = Command::new(&sim)
                .arg("tests/probe.simc")
                .arg(talents)
                .arg(format!("seed={seed}"))
                .output()
                .unwrap();
            assert!(
                output.status.success(),
                "{}",
                String::from_utf8_lossy(&output.stderr)
            );
            let mut active = false;
            for line in String::from_utf8(output.stdout).unwrap().lines() {
                if line.contains("gains Buff 'enrage' (184362)") {
                    active = true;
                }
                if line.contains("loses Buff 'enrage' (184362)") {
                    active = false;
                }
                let Some((_, tail)) = line.split_once("Player 'Probe' direct amount for Action ")
                else {
                    continue;
                };
                let (head, amount) = tail.split_once("): amount=").unwrap();
                let id: u32 = head.split_once('(').unwrap().1.parse().unwrap();
                let Some(i) = StrikePlan::IDS.iter().position(|&v| v == id) else {
                    continue;
                };
                assert!(line.contains(" a_power=1427 "));
                let reference: f64 = amount.split_whitespace().next().unwrap().parse().unwrap();
                let predicted = plan.direct(id, active).unwrap();
                let err = (reference - predicted).abs();
                assert!(
                    err < 0.000001,
                    "rank={rank} enraged={active} predicted={predicted} {line}"
                );
                worst = worst.max(err);
                counts[i][active as usize] += 1;
            }
        }
        assert!(counts.iter().flatten().all(|&n| n > 0), "{counts:?}");
        println!("rank={rank} samples={counts:?} worst={worst:.9}");
    }
}
