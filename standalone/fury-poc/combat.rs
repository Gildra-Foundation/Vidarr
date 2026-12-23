// Single-target builds. Values are per point of effective hand power.
use super::{book, Spell};
use book::fast::*;
pub fn base() -> f64 {
    fury_warrior_137050::direct_mul() * dual_wield_specialization_382900::damage_mul_r2()
}
pub fn bleed() -> f64 {
    fury_warrior_137050::periodic_mul() * dual_wield_specialization_382900::damage_mul_r2()
}
pub fn auto() -> f64 {
    fury_warrior_137050::auto_mul()
        * dual_wield_specialization_382900::damage_mul_r2()
        * berserker_stance_386196::auto_mul()
}
pub fn timer(id: u32) -> book::Cast {
    book::base_cast(id).expect("missing cast")
}
pub fn thane() -> [Spell; 19] {
    let b = base();
    let d = bleed();
    let bt = b * spite_383852::damage_mul_r2() * strength_of_the_mountain_437068::bt_mul();
    let ex = b * thorims_might_436152::damage_mul();
    let rb = ex * spite_383852::damage_mul_r2() * barbaric_training_383082::damage_mul();
    let ramp = b
        * strength_of_the_mountain_437068::rampage_mul()
        * rampaging_berserker_1269308::rampage_mul();
    let blood = |a| {
        Spell(
            a * bt,
            deft_experience_383295::crit_add_r2(),
            spite_383852::crit_bonus_mul_r2(),
        )
    };
    let raging = |a| {
        Spell(
            a * rb,
            critical_thinking_383297::crit_add_r1(),
            spite_383852::crit_bonus_mul_r2()
                * barbaric_training_383082::crit_bonus_mul()
                * critical_thinking_383297::crit_bonus_mul_r1(),
        )
    };
    let execute = |a| {
        Spell(
            a * ex,
            0.,
            cruel_strikes_392777::execute_crit_bonus_mul_r2(),
        )
    };
    let plain = |id, mul| Spell(book::ap_coefficient(id, 1).unwrap() * mul, 0., 1.);
    [
        blood(bloodthirst_23881::damage(1.)),
        blood(bloodbath_335096::damage(1.)),
        Spell(bloodbath_335096::tick_damage(1.) * d, 0., 1.),
        raging(raging_blow_85288::damage(1., 0.)),
        raging(raging_blow_85288::damage(0., 1.)),
        raging(crushing_blow_335097::damage(1., 0.)),
        raging(crushing_blow_335097::damage(0., 1.)),
        execute(execute_5308::damage(1., 1., 0.)),
        execute(execute_5308::damage(0., 1., 1.)),
        Spell(deep_wounds_1261060::tick_damage(1.) * d, 0., 1.),
        plain(385060, b),
        plain(385061, b),
        Spell(
            lightning_strikes_434969::damage(1.)
                * b
                * fury_warrior_137050::label3164_mul()
                * conductivity_1270723::damage_mul(),
            0.,
            conductivity_1270723::crit_bonus_mul(),
        ),
        plain(184707, ramp),
        plain(184709, ramp),
        plain(201364, ramp),
        plain(201363, ramp),
        plain(385062, b),
        Spell(odyns_fury_385059::tick_damage(1., 1.) * d, 0., 1.),
    ]
}
