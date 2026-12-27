//! Use only static coefficient checks from the level 81 reference.
#[path = "lib.rs"]
mod book;
#[derive(Clone, Copy)]
struct Spell(f64, f64, f64);
fn hasted(base: f64, speed: f64) -> f64 {
    (base * 1000. / speed).floor() / 1000.
}
const CD23881: f64 = 4.5;
const CD1719: f64 = 90.0;
const RB_CD: f64 = 8.0;
const COST: f64 = 80.0;
const BT: Spell = Spell(7.2001035697499995, 0.1, 1.05);
const BB: Spell = Spell(7.56010620225, 0.1, 1.05);
const DOT: Spell = Spell(1.21082316, 0.0, 1.0);
const RB: Spell = Spell(3.8647727188400003, 0.05, 1.1576250000000001);
const RO: Spell = Spell(3.8647727188400003, 0.05, 1.1576250000000001);
const CB: Spell = Spell(4.6376973896800004, 0.05, 1.1576250000000001);
const CO: Spell = Spell(4.6376973896800004, 0.05, 1.1576250000000001);
const EX: Spell = Spell(6.22785722, 0.0, 1.1);
const EO: Spell = Spell(6.22785722, 0.0, 1.1);
const DW: Spell = Spell(0.31355703119999995, 0.0, 1.0);
const OD: Spell = Spell(2.3613573359999998, 0.0, 1.0);
const OO: Spell = Spell(2.3613573359999998, 0.0, 1.0);
const LS: Spell = Spell(2.934417552, 0.0, 1.1);
const R1: Spell = Spell(3.6108002975, 0.0, 1.0);
const R2: Spell = Spell(2.1063075825, 0.0, 1.0);
const R3: Spell = Spell(4.814447813999999, 0.0, 1.0);
const R4: Spell = Spell(2.70812245, 0.0, 1.0);
const OD2: Spell = Spell(2.3613573359999998, 0.0, 1.0);
const BLEED: Spell = Spell(1.68116, 0.0, 1.0);
use book as catalog;
use catalog::{ap_coefficient, evaluate, Error, CASES};
fn close(x: f64, y: f64) {
    assert!((x - y).abs() < 1e-10, "{x} vs {y}")
}
fn value(id: u32, rank: u8, key: &str, args: &[(&str, f64)]) -> f64 {
    evaluate(id, rank, args)
        .unwrap()
        .into_iter()
        .find(|(k, _)| *k == key)
        .unwrap()
        .1
}
#[test]
fn every_rank_has_a_finite_output() {
    assert_eq!(CASES.len(), 178);
    let mut ids = std::collections::BTreeSet::new();
    for &(id, rank, keys) in CASES {
        ids.insert(id);
        let args: Vec<_> = keys.iter().map(|&name| (name, 1.)).collect();
        let result = evaluate(id, rank, &args).unwrap();
        assert!(!result.is_empty() && result.iter().all(|(_, v)| v.is_finite()));
        assert_eq!(evaluate(id, 0, &args), Err(Error::UnknownRule));
    }
    assert_eq!(ids.len(), 168);
}
#[test]
fn invalid_inputs() {
    assert_eq!(evaluate(23881, 2, &[]), Err(Error::UnknownRule));
    assert_eq!(evaluate(23881, 1, &[]), Err(Error::Missing("hp")));
    for n in [0., 1.5, -1., f64::NAN] {
        assert_eq!(evaluate(444778, 1, &[("n", n)]), Err(Error::Invalid("n")))
    }
    assert_eq!(
        evaluate(444778, 1, &[("n", 1.), ("n", 2.)]),
        Err(Error::Invalid("n"))
    );
}
#[test]
fn ranks_and_thresholds() {
    close(value(383852, 1, "damage_mul", &[]), 1.025);
    close(value(383852, 2, "damage_mul", &[]), 1.05);
    close(value(1269309, 2, "cost_delta", &[("reck", 1.)]), -30.);
    close(value(1269309, 2, "cost_delta", &[("reck", 0.)]), 0.);
    close(value(383885, 1, "damage_mul", &[("target_hp", 0.35)]), 1.);
    close(
        value(383885, 1, "damage_mul", &[("target_hp", 0.3499)]),
        1.25,
    );
    close(value(5246, 1, "move_mul", &[]), 0.3);
}
#[test]
fn hands_and_bleed() {
    close(
        value(
            184367,
            1,
            "damage",
            &[("mh_power", 600.), ("oh_power", 250.)],
        ),
        (2.03065 + 2.70756) * 250. + (1.18455 + 1.523) * 600.,
    );
    let args = [("hp", 10000.), ("mh_power", 600.), ("left", 2.)];
    close(value(335096, 1, "bleed_left", &args), 8.);
    close(value(335096, 1, "tick_damage", &args), 0.9363 * 600.);
    close(value(335096, 1, "heal", &args), 300.);
    close(
        value(383295, 2, "extend_s", &[("crit", 1.), ("enraged", 1.)]),
        2.,
    );
}
#[test]
fn hero_mechanics() {
    close(
        value(434969, 1, "chance", &[("avatar", 1.), ("mh_power", 600.)]),
        0.325,
    );
    close(value(444778, 1, "damage_mul", &[("n", 4.)]), 1.05);
    let mut survival = 1.;
    let mut attempts = 0.;
    for k in 0..100 {
        attempts += survival;
        survival *= 1.
            - value(
                444767,
                1,
                "chance",
                &[("failures", k as f64), ("mh_power", 600.), ("k", 0.)],
            );
    }
    close(1. / attempts, 0.15);
    close(
        value(444780, 1, "bladestorm_cd", &[("left", 12.), ("k", 3.)]),
        0.,
    );
}
#[test]
fn elkardia_static_coefficients_match_precombat_simc() {
    // Compare independent static precombat modifiers.
    let passive = |id, rank, key| value(id, rank, key, &[]);
    let fury = |key| value(137050, 1, key, &[("speed", 1.)]);
    let base = fury("direct_mul") * passive(382900, 2, "damage_mul");
    let bleed = fury("periodic_mul") * passive(382900, 2, "damage_mul");
    let spite = passive(383852, 2, "damage_mul");
    let bt = base * spite * passive(437068, 1, "bt_mul");
    let ex = base * passive(436152, 1, "damage_mul");
    let rb = ex * spite * passive(383082, 1, "damage_mul");
    let ls = base * fury("label3164_mul") * passive(1270723, 1, "damage_mul");
    let ramp =
        base * passive(437068, 1, "rampage_mul") * value(1269308, 1, "rampage_mul", &[("k", 0.)]);
    for (id, j, buff, reference) in [
        (23881, 1, bt, BT),
        (335096, 1, bt, BB),
        (113344, 1, bleed, DOT),
        (96103, 1, rb, RB),
        (85384, 1, rb, RO),
        (335098, 1, rb, CB),
        (335100, 1, rb, CO),
        (280849, 1, ex, EX),
        (163558, 1, ex, EO),
        (262115, 1, bleed, DW),
        (385060, 1, base, OD),
        (385061, 1, base, OO),
        (435791, 1, ls, LS),
        (184707, 1, ramp, R1),
        (184709, 1, ramp, R2),
        (201364, 1, ramp, R3),
        (201363, 1, ramp, R4),
        (385062, 1, base, OD2),
        (385060, 2, bleed, BLEED),
    ] {
        let reported = reference.0 / ap_coefficient(id, j).unwrap();
        println!("{id}.{j} {buff:.10} {reported:.10}");
        // SimC prints these percentages to four decimal places.
        assert!((reported - buff).abs() <= 0.0000005 + 1e-12);
    }
    close(passive(383297, 1, "crit_add"), RB.1);
    close(
        passive(383297, 1, "crit_bonus_mul")
            * passive(383082, 1, "crit_bonus_mul")
            * passive(383852, 2, "crit_bonus_mul"),
        RB.2,
    );
}

#[test]
fn cast_costs_and_timers() {
    let cast = |id| catalog::base_cast(id).unwrap();
    let speed = 1.1269873379863218;
    for id in [23881, 335096] {
        let bt = cast(id).timed(speed).unwrap();
        close(bt.gcd, 1.330);
        close(bt.cd, hasted(CD23881, speed));
        close(bt.category_cd, bt.cd);
    }
    for id in [85288, 335097] {
        let rb = cast(id).timed(speed).unwrap();
        close(rb.recharge, hasted(RB_CD, speed));
        assert_eq!(rb.charges, 1);
    }
    close(cast(1719).timed(speed).unwrap().cd, CD1719);
    assert_eq!(cast(5308).rage, (20., 40.));
    assert_eq!(cast(184367).rage, (COST, COST));
}
