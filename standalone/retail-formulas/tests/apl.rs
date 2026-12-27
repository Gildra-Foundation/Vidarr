use retail_formulas::expression::Expression;
use std::collections::HashMap;
#[test]
fn syntax_coverage() {
    let mut symbols = HashMap::new();
    let mut count = 0;
    let mut failures = 0;
    for row in include_str!("../apl.tsv").lines().skip(1) {
        let fields: Vec<_> = row.split('\t').collect();
        for option in fields[5].split(',') {
            let Some((key, value)) = option.split_once('=') else {
                continue;
            };
            let expr = match key {
                "target_if" => value
                    .strip_prefix("min:")
                    .or_else(|| value.strip_prefix("max:"))
                    .or_else(|| value.strip_prefix("first:"))
                    .unwrap_or(value),
                "if" | "condition" | "value" | "value_else" | "default" | "interrupt_if"
                | "cancel_if" | "early_chain_if" | "line_cd" | "sec" => value,
                _ => continue,
            };
            count += 1;
            if let Err(err) = Expression::compile(expr, |name| {
                let next = symbols.len();
                Some(*symbols.entry(name.to_string()).or_insert(next))
            }) {
                failures += 1;
                eprintln!("{} {} {err:?} {expr}", fields[0], fields[1]);
            }
        }
    }
    assert_eq!(failures, 0);
    assert_eq!(count, 2384);
}

use retail_formulas::apl::Policy;
#[test]
fn fury_decisions() {
    let mut symbols = HashMap::new();
    let mut bind = |_: &str, name: &str| {
        let next = symbols.len();
        Some(*symbols.entry(name.to_string()).or_insert(next))
    };
    let actions = |name: &'static str, options: &[(&str, &str)]| {
        if options.is_empty()
            || matches!(
                (name, options),
                ("berserker_stance", [("toggle", "on")])
                    | ("use_item", [("slot" | "name", _)])
                    | ("invoke_external_buff", [("name", "power_infusion")])
            )
        {
            Some(name)
        } else {
            None
        }
    };
    let pre = Policy::prepare(72, "precombat", &mut bind, actions).unwrap();
    let combat = Policy::prepare(72, "default", &mut bind, actions).unwrap();
    let mut state = vec![0.; symbols.len()];
    state[symbols["trinket.2.has_use_buff"]] = 1.;
    state[symbols["trinket.2.proc.any_dps.duration"]] = 15.;
    assert_eq!(pre.choose(&mut state, |_| false), Ok(None));
    assert_eq!(state[symbols["variable.trinket_priority"]], 2.);
    state[symbols["active_enemies"]] = 1.;
    state[symbols["talent.slayers_dominance"]] = 1.;
    state[symbols["gcd"]] = 1.25;
    state[symbols["target.health.pct"]] = 19.;
    let ready = |name| matches!(name, "rampage" | "bloodbath" | "whirlwind" | "odyns_fury");
    assert_eq!(combat.choose(&mut state, ready), Ok(Some("rampage")));
    assert_eq!(state[symbols["variable.execute_phase"]], 1.);
    state[symbols["buff.enrage.remains"]] = 1.25;
    assert_eq!(combat.choose(&mut state, ready), Ok(Some("bloodbath")));
    state[symbols["active_enemies"]] = 3.;
    state[symbols["talent.improved_whirlwind"]] = 1.;
    assert_eq!(combat.choose(&mut state, ready), Ok(Some("whirlwind")));
    state[symbols["talent.slayers_dominance"]] = 0.;
    state[symbols["talent.lightning_strikes"]] = 1.;
    assert_eq!(combat.choose(&mut state, ready), Ok(Some("odyns_fury")));
    state[symbols["active_enemies"]] = 1.;
    state[symbols["rage"]] = 100.;
    assert_eq!(combat.choose(&mut state, ready), Ok(Some("rampage")));
    assert_eq!(combat.choose(&mut state, |_| false), Ok(None));
}
#[test]
fn reject_unsupported_bindings() {
    assert!(Policy::prepare(72, "slayer", |_, _| None, |name, _| Some(name)).is_err());
    assert!(Policy::prepare(
        72,
        "default",
        |_, _| Some(0),
        |name, opts| opts.is_empty().then_some(name)
    )
    .is_err());
    assert!(Policy::prepare(0, "default", |_, _| Some(0), |_, _| Some(())).is_err());
}

#[test]
fn enhancement_binds_action_local_state() {
    let policy = Policy::prepare(
        263,
        "single_sb",
        |action, operand| match (action, operand) {
            ("flame_shock", "ticking") => Some(1),
            ("stormstrike", "charges_fractional") => Some(2),
            (_, "ticking" | "charges_fractional") => None,
            (_, "time") => Some(3),
            _ => Some(0),
        },
        |name, options| {
            (options.is_empty() || matches!(name, "use_item" | "invoke_external_buff"))
                .then_some(name)
        },
    )
    .unwrap();
    let mut slots = [0., 0., 1.7, 30.];
    let ready = |name| matches!(name, "flame_shock" | "stormstrike" | "lava_lash");
    assert_eq!(policy.choose(&mut slots, ready), Ok(Some("flame_shock")));
    slots[1] = 1.;
    assert_eq!(policy.choose(&mut slots, ready), Ok(Some("stormstrike")));
}
