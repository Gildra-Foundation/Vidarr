use retail_formulas::{
    expression::Error,
    fury::priority::{
        Action::{self, *},
        Branch, Conditions, Priority,
    },
};

fn choose(list: &Priority, state: Conditions, ready: &[Action]) -> Option<Action> {
    list.choose(state, |a| ready.contains(&a)).unwrap()
}

#[test]
fn single_target_rage_and_enrage_boundaries() {
    let slayer = Priority::prepare(Branch::Slayer).unwrap();
    let thane = Priority::prepare(Branch::Thane).unwrap();
    let ready = &[RagingBlow, Bloodthirst, Rampage, Whirlwind];
    let mut c = Conditions {
        rage: 100.,
        gcd: 1.2,
        enrage_remains: 1.2,
        ..Conditions::default()
    };
    // A strict rage threshold on Slayer, inclusive on Thane.
    assert_eq!(choose(&slayer, c, ready), Some(RagingBlow));
    assert_eq!(choose(&thane, c, ready), Some(Rampage));
    c.rage = 101.;
    assert_eq!(choose(&slayer, c, ready), Some(Rampage));
    c.rage = 90.;
    c.enrage_remains = 1.199;
    assert_eq!(choose(&slayer, c, ready), Some(Rampage));
    assert_eq!(choose(&thane, c, ready), Some(Rampage));
    c.enrage_remains = c.gcd;
    assert_eq!(choose(&slayer, c, ready), Some(RagingBlow));
    assert_eq!(choose(&thane, c, ready), Some(Rampage));
    assert_eq!(choose(&slayer, c, &[Bloodthirst, Rampage]), Some(Rampage));
    assert_eq!(
        choose(&thane, c, &[Bloodthirst, RagingBlow]),
        Some(Bloodthirst)
    );
    assert_eq!(choose(&slayer, c, &[]), None);
}

#[test]
fn slayer_execute_and_bladestorm_windows() {
    let p = Priority::prepare(Branch::Slayer).unwrap();
    let ready = &[Bladestorm, CrushingBlow, Execute, Rampage];
    let mut c = Conditions {
        rage: 90.,
        enrage_remains: 3.,
        ..Conditions::default()
    };
    assert_eq!(choose(&p, c, ready), Some(CrushingBlow));
    c.target_time_to_die = 5.;
    assert_eq!(choose(&p, c, ready), Some(Bladestorm));
    c.target_time_to_die = 5.001;
    assert_eq!(choose(&p, c, ready), Some(CrushingBlow));
    c.recklessness = true;
    assert_eq!(choose(&p, c, ready), Some(Bladestorm));
    c.bladestorm_ready = true;
    assert_eq!(choose(&p, c, ready), Some(Rampage));
    c.bladestorm_ready = false;
    let blocked = &[Execute, CrushingBlow, Rampage];
    assert_eq!(choose(&p, c, blocked), Some(Rampage));
    c.hack_and_slash = true;
    assert_eq!(choose(&p, c, blocked), Some(CrushingBlow));
    c.sudden_death = true;
    assert_eq!(choose(&p, c, blocked), Some(Execute));
    assert_eq!(choose(&p, c, &[StormBolt]), None);
    c.bladestorm = true;
    assert_eq!(choose(&p, c, &[StormBolt]), Some(StormBolt));
}

#[test]
fn thane_charges_duration_and_talent_gates() {
    let p = Priority::prepare(Branch::Thane).unwrap();
    let ready = &[Bloodbath, ThunderBlast, CrushingBlow];
    let mut c = Conditions {
        avatar_remains: 2.,
        thunder_blast_remains: 2.,
        thunder_blast_stacks: 1,
        hack_and_slash: true,
        ..Conditions::default()
    };
    assert_eq!(choose(&p, c, ready), Some(CrushingBlow));
    for soon in [
        Conditions {
            avatar_remains: 1.99,
            ..c
        },
        Conditions {
            thunder_blast_remains: 1.99,
            ..c
        },
        Conditions {
            thunder_blast_stacks: 2,
            ..c
        },
    ] {
        assert_eq!(choose(&p, soon, ready), Some(ThunderBlast));
    }
    c.recklessness = true;
    c.thunder_blast_stacks = 2;
    c.fury_mid2_4pc_crit_stacks = 1;
    assert_eq!(choose(&p, c, ready), Some(Bloodbath));
    c.fury_mid2_4pc_crit_stacks = 2;
    assert_eq!(choose(&p, c, ready), Some(ThunderBlast));
    let ready = &[Execute, RagingBlow, ThunderClap];
    c.hack_and_slash = false;
    assert_eq!(choose(&p, c, ready), Some(RagingBlow));
    c.deep_wounds = true;
    assert_eq!(choose(&p, c, ready), Some(Execute));
    c.deep_wounds = false;
    assert_eq!(choose(&p, c, &[Execute, ThunderClap]), Some(ThunderClap));
    c.wrath_and_fury = true;
    assert_eq!(choose(&p, c, &[Execute, ThunderClap]), Some(Execute));
}

#[test]
fn multiple_targets_use_their_own_lists() {
    let s = Priority::prepare(Branch::Slayer).unwrap();
    let t = Priority::prepare(Branch::Thane).unwrap();
    let mut c = Conditions {
        active_enemies: 2,
        improved_whirlwind: true,
        ..Conditions::default()
    };
    let ready = &[Whirlwind, Recklessness, OdynsFury, Avatar];
    assert_eq!(choose(&s, c, ready), Some(Whirlwind));
    assert_eq!(choose(&t, c, ready), Some(OdynsFury));
    c.whirlwind_stacks = 1;
    assert_eq!(choose(&s, c, ready), Some(Recklessness));
    assert_eq!(choose(&s, c, &[Whirlwind, Avatar]), Some(Avatar));
    c.rage = 90.;
    assert_eq!(choose(&t, c, &[Rampage, ThunderBlast]), Some(Rampage));
    c.enrage_remains = 0.1;
    assert_eq!(choose(&t, c, &[Rampage, ThunderBlast]), Some(ThunderBlast));
    c.avatar_remains = 5.;
    c.active_enemies = 6;
    assert_eq!(choose(&t, c, &[ThunderClap, Bloodbath]), Some(Bloodbath));
    c.active_enemies = 7;
    assert_eq!(choose(&t, c, &[ThunderClap, Bloodbath]), Some(ThunderClap));
}

#[test]
fn invalid_inputs_fail_even_when_the_first_action_is_available() {
    let p = Priority::prepare(Branch::Slayer).unwrap();
    let c = Conditions::default();
    for invalid in [
        Conditions { gcd: 0., ..c },
        Conditions {
            active_enemies: 0,
            ..c
        },
        Conditions {
            rage: f64::NAN,
            ..c
        },
        Conditions {
            enrage_remains: -1.,
            ..c
        },
        Conditions {
            target_time_to_die: f64::INFINITY,
            ..c
        },
    ] {
        assert_eq!(p.choose(invalid, |_| true), Err(Error::InvalidValue));
    }
}
