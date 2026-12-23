// Single-target Slayer, SimC 18428cd. Event inputs are precombat stats only.
use super::{book::fast::*, combat, hasted, Gear, Rng, END, GCD, INF, POWER};
use bladestorm_446035 as storm;
use bloodbath_335096 as bb;
use bloodthirst_23881 as bt;
use cold_steel_hot_blood_383959 as cold;
use executioners_wrath_1265570 as wrath;
use frothing_berserker_392792 as refund;
use hack_and_slash_383877 as hack;
use imminent_demise_444769 as demise;
use opportunist_444774 as opp;
use overwhelming_blades_444772 as overwhelm;
use rampaging_berserker_1269308 as berserk;
use rampaging_berserker_1269309 as apex;
use recklessness_1719 as reck;
use slayers_dominance_444767 as dominance;
use std::collections::BTreeMap;
use std::time::Instant;
use sudden_death_29725 as sudden;
use surge_of_adrenaline_1265359 as surge;
use unrelenting_onslaught_444780 as onslaught;
use wild_strikes_382946 as wild;

// Continuous limit of real_ppm_t::proc_chance with bad luck protection.
// Reciprocal mean wait = 1 / integral exp(-x - 1.5*max(x-1.5,0)^2) dx, x >= 0.
const RPPM_FACTOR: f64 = 1.13073;
type Effects = BTreeMap<u32, f64>;
fn flag(b: bool) -> f64 {
    b as u8 as f64
}
fn active(t: f64, end: f64, m: f64) -> f64 {
    if t < end {
        m
    } else {
        1.
    }
}
fn stacks(t: f64, ends: &[f64]) -> f64 {
    ends.iter().filter(|&&e| e > t).count() as f64
}
fn add(ends: &mut [f64], until: f64) {
    let oldest = ends.iter_mut().min_by(|a, b| a.total_cmp(b)).unwrap();
    *oldest = until;
}
#[derive(Clone, Copy, Debug, PartialEq)]
enum Action {
    Rampage,
    Crushing,
    Raging,
    Execute,
    Bloodbath,
    Bloodthirst,
    Bladestorm,
    Odyn,
    Whirlwind,
}
use Action::*;
const NAMES: [&str; 20] = [
    "Rampage",
    "CrushingBlow",
    "RagingBlow",
    "Execute",
    "Bloodbath",
    "Bloodthirst",
    "Bladestorm",
    "OdynsFury",
    "Whirlwind",
    "Melee",
    "SlayersStrike",
    "DeepWounds",
    "BloodbathDot",
    "GushingWound",
    "Rend",
    "StormBolt",
    "Items",
    "Recklessness",
    "Unhinged",
    "ReapTheStorm",
];
#[derive(Default)]
struct Row {
    damage: [f64; 20],
    casts: [u32; 20],
}
impl Row {
    fn hit(&mut self, i: usize, d: f64) {
        self.casts[i] += 1;
        self.damage[i] += d;
    }
}
#[derive(Default)]
struct State {
    rage: f64,
    enrage: f64,
    reck: f64,
    next_reck: f64,
    rb: f64,
    charges: i32,
    bt: f64,
    ex: f64,
    od: f64,
    bs: f64,
    bolt: f64,
    reap: f64,
    sudden: f64,
    sd: f64,
    demise: f64,
    attempts: f64,
    counter: f64,
    icd: f64,
    frenzy: [f64; 10],
    berserk: [f64; 10],
    executioner: [f64; 5],
    over: f64,
    over_end: f64,
    hack: f64,
    opp: f64,
    surge: f64,
    euphoria: f64,
    wrath: f64,
    bloodborne: f64,
    wild: f64,
    wild_icd: f64,
    extensions: u8,
    crit_stacks: f64,
    first: bool,
    bleed_end: f64,
    rend_end: f64,
}
impl State {
    fn gain(&mut self, x: f64) {
        self.rage = (self.rage + x).min(100. + overwhelming_rage_382767::rage_cap_add())
    }
    fn charge(&mut self) {
        self.charges = (self.charges + 1).min(improved_raging_blow_383854::charges() as i32);
        if self.charges == 2 {
            self.rb = INF
        }
    }
    fn sudden(&mut self, t: f64) {
        self.sd = sudden::charges(self.sd);
        self.sudden = t + sudden::seconds();
        self.ex = t;
    }
    fn overwhelm(&mut self, t: f64, n: f64) {
        for _ in 0..n as usize {
            self.over = overwhelm::stacks(self.over);
        }
        self.over_end = t + overwhelm::seconds();
    }
    fn speed(&self, g: Gear, t: f64) -> f64 {
        (1. + g.haste)
            * active(t, self.enrage, frenzied_enrage_383848::haste_mul())
            * frenzy_335077::haste_mul(stacks(t, &self.frenzy))
            * active(t, self.euphoria, violent_euphoria_1270717::haste_mul())
    }
    // Ordered single-target actions.slayer, with duplicate predicates collapsed.
    fn choose(&self, t: f64, gcd: f64) -> Action {
        let r = t < self.reck;
        let can = self.rage >= rampage_184367::cost() + apex::cost_delta_r2(flag(r));
        let sd = self.sd > 0. && self.sudden > t;
        let execute = (sd || t >= END * (1. - massacre_206315::hp_threshold())) && t >= self.ex;
        if can && (self.enrage - t < gcd || r && (self.rage >= 100. || self.bs <= t)) {
            return Rampage;
        }
        if self.bs <= t && (r || END - t <= 5.) {
            return Bladestorm;
        }
        if r {
            if sd && execute {
                return Execute;
            }
            if can && self.hack <= t {
                return Rampage;
            }
            if self.charges > 0 {
                return Crushing;
            }
            if self.od <= t {
                return Odyn;
            }
            if execute {
                return Execute;
            }
            if self.bt <= t {
                return Bloodbath;
            }
        }
        if self.rage > 100. && can {
            return Rampage;
        }
        if execute {
            return Execute;
        }
        if self.od <= t {
            return Odyn;
        }
        if !r && self.charges > 0 {
            return Raging;
        }
        if can {
            return Rampage;
        }
        if !r && self.bt <= t {
            return Bloodthirst;
        }
        Whirlwind
    }
}

// Approximate renewal uptime for independent temporary ratings. No measured
// buff uptimes, action counts or reference DPS enter these calculations.
struct Tier {
    ramp: f64,
    odyn: f64,
    odyn_dot: f64,
    reduction: f64,
    rb: f64,
    extension: f64,
    max_extensions: u8,
    bt: f64,
    crit: f64,
    cap: f64,
}
// Inverse cumulative hazard of real_ppm_t in the continuous-attempt limit.
fn wait_proc(r: &mut Rng, ppm: f64) -> f64 {
    let x = -(1. - r.unit()).ln();
    let interval = if x <= 1.5 {
        x
    } else {
        1.5 + ((1. + 6. * (x - 1.5)).sqrt() - 1.) / 3.
    };
    interval * 60. / ppm
}

// DBC secondary rating curve 21024. Values are fractions before class modifiers.
fn dr(x: f64) -> f64 {
    let mut y = x;
    for limit in [0.30, 0.40, 0.50, 0.60, 0.80] {
        y -= 0.1 * (x - limit).max(0.);
    }
    y
}
fn inverse_dr(y: f64) -> f64 {
    let mut x = y;
    for (i, limit) in [0.30, 0.39, 0.47, 0.54, 0.66].into_iter().enumerate() {
        let slope = 1. - 0.1 * i as f64;
        x += (y - limit).max(0.) * 0.1 / (slope * (slope - 0.1));
    }
    x
}
struct Procs {
    base: [f64; 4],
    rite: f64,
    ritual: f64,
    venom: [f64; 2],
    asc: [f64; 2],
    rune: f64,
}
impl Procs {
    fn new(g: Gear, val: impl Fn(u32) -> f64) -> Self {
        Self {
            base: [
                inverse_dr(g.crit - 0.07) * 4600.,
                inverse_dr((1. + g.haste) / wild::haste_mul_r2() - 1.) * 4400.,
                inverse_dr(g.mastery / 1.4 - 0.08) * 4600.,
                inverse_dr(g.vers) * 5400.,
            ],
            rite: val(1297652),
            ritual: val(1297382),
            venom: [val(13079062), val(1307906)],
            asc: [val(13175822), val(1317582)],
            rune: val(1279612),
        }
    }
}
#[derive(Default)]
struct Buffs {
    next: [f64; 5],
    rites: [f64; 4],
    rituals: [f64; 4],
    venom: f64,
    asc: f64,
    chosen: usize,
    runes: [f64; 20],
}
impl Buffs {
    fn ratings(&self, t: f64, p: &Procs) -> [f64; 4] {
        let mut v = p.base;
        for (i, x) in v.iter_mut().enumerate() {
            *x += flag(self.rites[i] > t) * p.rite
                + flag(self.rituals[i] > t) * p.ritual
                + flag(self.venom > t) * p.venom[(i == 0) as usize]
                + flag(self.asc > t) * p.asc[(i == self.chosen) as usize];
        }
        v[2] += p.rune * stacks(t, &self.runes);
        v
    }
    fn update(&mut self, t: f64, p: &Procs, r: &mut Rng, mut g: Gear) -> Gear {
        let rates = [2., 2., 3., rune_of_unleashed_fire_1279599::rate(), 3.];
        if self.next[0] == 0. {
            for (i, ppm) in rates.into_iter().enumerate() {
                self.next[i] = wait_proc(r, ppm);
            }
        }
        // Process overlapping procs chronologically so a later buff cannot
        // change which rating was highest when Rite triggered.
        while self.next.iter().any(|&v| v <= t) {
            let i = (0..5)
                .min_by(|&a, &b| self.next[a].total_cmp(&self.next[b]))
                .unwrap();
            let ppm = rates[i];
            let at = self.next[i];
            self.next[i] += wait_proc(r, ppm);
            match i {
                0 => self.venom = at + 12.,
                1 => {
                    self.asc = at + 12.;
                    self.chosen = (r.unit() * 4.) as usize;
                }
                2 => self.rituals[(r.unit() * 4.) as usize] = at + 15.,
                3 => add(
                    &mut self.runes,
                    at + rune_of_masterful_cunning_1279612::seconds(),
                ),
                _ => {
                    self.rites[0] = 0.;
                    let ratings = self.ratings(at, p);
                    let selected = if r.roll(0.6) {
                        (0..4)
                            .max_by(|&a, &b| ratings[a].total_cmp(&ratings[b]))
                            .unwrap()
                    } else {
                        (r.unit() * 4.) as usize
                    };
                    self.rites[selected] = at + 15.;
                }
            }
        }
        let [crit, haste, mastery, vers] = self.ratings(t, p);
        g.crit = 0.07 + dr(crit / 4600.);
        g.haste = (1. + dr(haste / 4400.)) * wild::haste_mul_r2() - 1.;
        g.mastery = (0.08 + dr(mastery / 4600.)) * 1.4;
        g.vers = dr(vers / 5400.);
        g
    }
}

struct Loadout {
    procs: Option<Procs>,
    gear: Gear,
    tier: Tier,
    crit_mult: f64,
    aln: f64,
    heart: f64,
    stack: f64,
    morsel: f64,
    guillotine: f64,
    venom: f64,
    void: f64,
    rune: f64,
}
impl Loadout {
    fn new(mut g: Gear, e: Effects) -> Self {
        let val = |id| e.get(&id).copied().unwrap_or(0.);
        let uptime = |ppm: f64, dur: f64| 1. - (-ppm * dur / 60.).exp();
        let u = uptime(3., 15.);

        let hunt = val(1245054) * uptime(4., 15.);
        g.crit += (hunt * 3. / 8. + val(1251822) * uptime(2., 12.) * 6.5 / 12.) / 4600.;
        g.haste += val(1236728) * u / 4400. * wild::haste_mul_r2();
        g.mastery += (val(1236721) * u + hunt * 5. / 8.) / 4600. * 1.4;
        let procs = [1297652, 1297382, 1307906, 1317582, 1279612]
            .iter()
            .any(|id| val(*id) > 0.)
            .then(|| Procs::new(g, val));
        g.ap += 1.05 * (val(1283697) * 0.8 * uptime(2., 20.));
        Self {
            procs,
            gear: g,
            tier: Tier {
                ramp: 1. + val(12648771) / 100.,
                odyn: (1. + val(12648772) / 100.) * (1. + val(12648782) / 100.),
                odyn_dot: (1. + val(12648773) / 100.) * (1. + val(12648783) / 100.),
                reduction: val(12648781) / 1000.,
                rb: 1. + val(12966451) / 100.,
                extension: val(12966452) / 1000.,
                max_extensions: val(12966453) as u8,
                bt: 1. + val(12966461) / 100.,
                crit: val(12966462) / 100.,
                cap: val(12966463),
            },
            crit_mult: e.get(&0).copied().unwrap_or(1.),
            aln: val(1256896),
            heart: val(1297760),
            stack: val(1305376),
            morsel: val(1305374),
            guillotine: val(1291728),
            venom: val(1291718) * 6. + val(1306639),
            void: val(253793),
            rune: val(1279599),
        }
    }
}
fn strike(s: &mut State, r: &mut Rng, row: &mut Row, t: f64, mh: f64, phys: f64, normal: f64) {
    if s.icd <= t {
        if r.roll(dominance::chance(s.attempts)) {
            row.hit(10, dominance::damage(mh) * phys * normal);
            s.attempts = 0.;
            s.icd = t + dominance::icd();
            add(&mut s.executioner, t + deadly_focus_1270718::seconds());
            if demise::sudden(s.counter) > 0. {
                s.sudden(t);
            }
            s.counter = demise::counter_next(s.counter);
        } else {
            s.attempts += 1.;
        }
    }
}
fn fight(r: &mut Rng, load: &Loadout) -> Row {
    let g = load.gear;
    let mut s = State {
        rage: charge_100::rage(),
        charges: 2,
        rb: INF,
        first: true,
        ..Default::default()
    };
    let mut row = Row::default();
    row.damage[9] += charge_100::damage(g.ap.floor() + (g.mh * POWER).floor())
        * g.armor
        * (1. + g.vers)
        * (1. + g.crit);
    let mut t = 0.;
    let mut swings = [0., 0.05];
    let (mut last_roll, mut last_proc) = (0., 0.);
    let mut blade_ticks = 0;
    let mut blade_interval = 0.;
    let mut blade_index = 0;
    let mut bolt = false;
    let mut speed_before = 1. + g.haste;
    let (mut sight, mut essence, mut essence_icd, mut essence_stacks) = (0., 0., 0., 0.0_f64);
    let mut last_time = 0.;
    let mut pending = [INF; 2];
    let mut wound_end = 0.;
    let mut swing_speed = speed_before;

    let mut buffs = Buffs::default();
    while t < END {
        let g = if let Some(p) = &load.procs {
            buffs.update(t, p, r, g)
        } else {
            g
        };
        if t >= s.over_end {
            s.over = 0.
        }
        if t >= s.sudden {
            s.sd = 0.
        }
        if t >= s.next_reck && blade_ticks == 0 {
            s.next_reck = t + combat::timer(1719).cd;
            s.reck = t + reck::seconds() * rampaging_berserker_1269310::duration_mul();
            s.gain(reckless_abandon_396749::rage());
            s.extensions = 0;
            s.crit_stacks = 0.;
            for _ in 0..rampaging_berserker_1269310::stacks(0.) as usize {
                add(&mut s.berserk, t + berserk::seconds());
            }
            row.hit(17, 0.);
        }
        // Dynamic haste samples all due stat changes before choosing the GCD.
        // Keep the existing averaged rotation for builds without these effects.
        if load.procs.is_some() {
            for &when in &pending {
                if when <= t {
                    add(&mut s.frenzy, when + frenzy_335077::seconds());
                }
            }
        }
        let speed = s.speed(g, t);
        let gcd = hasted(GCD, speed).max(0.75);
        if s.rb < INF {
            s.rb = t + (s.rb - t) * speed_before / speed;
        }
        if s.bt > t {
            s.bt = t + (s.bt - t) * speed_before / speed;
        }
        if s.ex > t {
            s.ex = t + (s.ex - t) * speed_before / speed;
        }
        speed_before = speed;
        if s.rb <= t {
            s.charge();
            if s.charges < 2 {
                s.rb = t + hasted(combat::timer(85288).recharge, speed);
            }
        }
        let enr = t < s.enrage;
        let rc = t < s.reck;
        let gen = active(t, s.reck, reck::rage_mul());
        let crit = g.crit + flag(rc) * (reck::crit_add() + s.crit_stacks * load.tier.crit);
        let crit_mul = |p: f64, bonus: f64| 1. + p.min(1.) * ((1. + bonus) * load.crit_mult - 1.);
        let normal = crit_mul(crit, 1.);
        let passive_crit = crit_mul(g.crit + flag(rc) * s.crit_stacks * load.tier.crit, 1.);
        let dt = t - last_time;
        last_time = t;
        let heart_time = t % 90.;
        let extra = if heart_time < 20. {
            load.heart + load.stack * heart_time * speed * 18. * RPPM_FACTOR / 60.
        } else {
            0.
        };
        // One eligible hit per action and each hand swing. The buff is
        // refreshed on a successful stack and lasts past the proc window.
        if load.aln > 0. {
            if t >= essence {
                essence_stacks = 0.;
            }
            if r.roll(dt * 2. / 60.) {
                sight = t + 12.;
            }
            for at in [swings[0], swings[1], t] {
                if at <= t && at < sight && at >= essence_icd {
                    essence_stacks = (essence_stacks + 1.).min(20.);
                    essence = at + 12.;
                    essence_icd = at + 0.75;
                }
            }
        }
        let ap = ((g.ap + 1.05 * (extra + essence_stacks * load.aln))
            * berserk::strength_mul(stacks(t, &s.berserk)))
        .floor();
        let mh = ap + (POWER * g.mh).floor();
        let oh = (ap + (POWER * g.oh).floor()) * 0.5;
        let damage = (1. + g.vers) * overwhelm::damage_mul(s.over);
        let mult = damage * (1. + flag(enr) * g.mastery);
        let phys = combat::base() * mult * g.armor;
        let bleed = combat::bleed()
            * mult
            * active(t, s.bloodborne, bloodborne_385703::bleed_mul())
            * normal;
        // Integrate independent proc damage over the elapsed interval.
        let guillotine = load.guillotine * 3. * (1. + 2. * t / END);
        let venom = load.venom * (5. + if load.guillotine > 0. { 3. } else { 0. });
        let morsel = if heart_time < 20. {
            18. * load.morsel
        } else {
            0.
        };
        // Physical trinket damage is reduced by armor. Venom is Nature.
        // Recklessness affects attacks, the tier crit buff also affects procs.
        // Overwhelmed is parsed only by warrior attacks, not generic item procs.
        row.damage[16] += dt / 60.
            * (1. + g.vers)
            * RPPM_FACTOR
            * (passive_crit * speed * ((guillotine + morsel) * g.armor + venom + 5. * load.void)
                + rune_of_unleashed_fire_1279599::rate()
                    * load.rune
                    * (rune_of_overload_1279614::core_mul() + 1.));
        let swing = speed
            * stance_mastery_1280961::swing_mul()
            * active(t, s.wild, wild::swing_mul_r2())
            * active(t, s.surge, surge::swing_mul());
        for (i, (delay, avg)) in [(g.mhs, g.mhavg), (g.ohs, g.ohavg)].into_iter().enumerate() {
            let hand = if i == 0 { 1. } else { 0.5 };
            if swings[i] > t {
                swings[i] = t + (swings[i] - t) * swing_speed / swing;
            }
            while swings[i] <= t {
                let miss = focus_in_chaos_383486::miss_p(flag(enr), dual_wield_231842::miss_add());
                let roll = r.unit();
                if roll >= miss {
                    s.gain(
                        attack_88163::rage(hand, delay * war_machine_262231::auto_rage_mul()) * gen,
                    );
                    if roll < miss + g.crit && s.wild_icd <= t {
                        s.wild = t + wild::seconds_r2();
                        s.wild_icd = t + wild::icd_r2();
                    }
                }
                row.hit(
                    9,
                    attack_88163::damage(ap, hand, delay, avg)
                        * combat::auto()
                        * mult
                        * g.armor
                        * active(t, s.surge, surge::auto_mul())
                        * (passive_crit - miss),
                );
                swings[i] += delay / swing;
            }
        }
        swing_speed = swing;
        for when in &mut pending {
            if *when <= t {
                if load.procs.is_none() {
                    add(&mut s.frenzy, *when + frenzy_335077::seconds());
                }

                strike(&mut s, r, &mut row, *when, mh, phys, normal);
                *when = INF;
            }
        }
        let a = if blade_ticks > 0 {
            Bladestorm
        } else {
            s.choose(t, gcd)
        };
        let cost = rampage_184367::cost() + apex::cost_delta_r2(flag(rc));
        let mut dt = gcd + r.delay(5., 1., 0.);
        let mut eligible = matches!(a, Raging | Crushing | Execute | Bloodthirst);
        let on_gcd = blade_ticks == 0;
        let mut blood = matches!(a, Bloodbath | Bloodthirst);
        let i = a as usize;
        match a {
            Rampage => {
                s.rage -= cost;
                s.next_reck = t + anger_management_152278::remaining(s.next_reck - t, cost);
                if r.roll(refund::chance()) {
                    s.gain(refund::refund(cost));
                }
                s.enrage = t + rampage_184367::enrage_s();
                let amp = combat::base()
                    * g.armor
                    * damage
                    * (1. + g.mastery)
                    * berserk::rampage_mul()
                    * apex::damage_mul_r2(flag(rc))
                    * active(t, s.wrath, wrath::rampage_mul())
                    * load.tier.ramp;
                row.hit(i, rampage_184367::damage(mh, oh) * amp * normal);
                add(&mut s.berserk, t + berserk::seconds());
                *pending.iter_mut().find(|x| **x == INF).unwrap() = t + super::DELAY201363;
                if r.roll(hack::chance()) {
                    s.charge();
                    s.charge();
                    s.hack = t + hack::seconds();
                }
                s.od -= load.tier.reduction;
            }
            Raging | Crushing => {
                let attack = if rc {
                    crushing_blow_335097::damage(mh, oh)
                } else {
                    raging_blow_85288::damage(mh, oh)
                };
                let bonus = spite_383852::crit_bonus_mul_r2()
                    * critical_thinking_383297::crit_bonus_mul_r2()
                    * barbaric_training_383082::crit_bonus_mul()
                    * active(t, s.opp, opp::crit_bonus_mul(1.))
                    * active(t, s.reck, 1. + super::E1719_13 / 100.);
                let amp = spite_383852::damage_mul_r2()
                    * slayers_malice_444779::damage_mul()
                    * barbaric_training_383082::damage_mul()
                    * wrath_and_fury_392936::damage_mul(flag(enr))
                    * cruelty_392931::damage_mul_r2(flag(enr))
                    * active(t, s.opp, opp::damage_mul(1.))
                    * active(t, s.hack, hack::rb_mul())
                    * load.tier.rb;
                row.hit(
                    i,
                    attack
                        * phys
                        * amp
                        * crit_mul(crit + critical_thinking_383297::crit_add_r2(), bonus),
                );
                s.gain(gen * raging_blow_85288::rage());
                s.charges -= 1;
                if s.rb == INF {
                    s.rb = t + hasted(combat::timer(85288).recharge, speed);
                }
                let reset = r.roll(
                    improved_raging_blow_383854::reset_p()
                        + wrath_and_fury_392936::reset_bonus(flag(enr)),
                );
                s.hack = 0.;
                s.opp = if reset && s.opp <= t {
                    t + opp::seconds()
                } else {
                    0.
                };
                if reset {
                    s.charge();
                    s.surge = t + surge::seconds();
                }
                if rc && s.extensions < load.tier.max_extensions {
                    s.reck += load.tier.extension;
                    s.extensions += 1;
                }
            }
            Execute => {
                let k = stacks(t, &s.executioner);
                let amp = slayers_malice_444779::damage_mul() * dominance::execute_mul(k);
                let cm = cruel_strikes_392777::execute_crit_bonus_mul_r2()
                    * show_no_mercy_444771::crit_bonus_mul(k);
                row.hit(
                    i,
                    execute_5308::damage(mh, 1., oh)
                        * phys
                        * amp
                        * crit_mul(crit + show_no_mercy_444771::crit_add(k), cm),
                );
                s.ex = t + hasted(combat::timer(5308).cd + massacre_206315::cd_delta(), speed);
                s.gain(gen * (improved_execute_316402::rage() + wrath::rage()));
                s.wrath = t + wrath::seconds();
                row.hit(
                    11,
                    deep_wounds_1261060::tick_damage(mh)
                        * bleed
                        * deep_wounds_1261060::seconds().min(END - t)
                        / deep_wounds_1261060::period(),
                );
                if s.sd > 0. {
                    if t >= s.reap && r.roll(demise::reap_p()) {
                        row.hit(19, reap_the_storm_444775::damage(mh, 1.) * phys * normal);
                        s.reap = t + reap_the_storm_444775::icd();
                        s.overwhelm(t, 1.);
                    }
                    s.sd -= 1.;
                    s.demise = demise::stacks(s.demise);
                    s.bs = t + onslaught::bladestorm_cd(k, s.bs - t);
                    s.overwhelm(t, onslaught::overwhelmed_add(k));
                }
            }
            Bladestorm => {
                if on_gcd {
                    row.casts[i] += 1;
                    s.bs = t + combat::timer(446035).cd;
                    let duration =
                        storm::base_duration() + fury_warrior_137050::bladestorm_time_add();
                    blade_ticks = 1 + (duration + s.demise) as i32;
                    blade_interval = storm::period(speed) * demise::period_mul(duration, s.demise);
                    blade_index = 0;
                    s.demise = 0.;
                    bolt = false;
                }
                blood = unhinged_386628::cast(blade_index as f64) > 0.;
                eligible = blood && !rc;
                row.damage[i] += storm::tick_damage(mh, 1., oh)
                    * phys
                    * normal
                    * culling_cyclone_444778::damage_mul(1.)
                    * onslaught::bladestorm_mul();
                s.gain(storm::rage_tick() * gen);
                s.overwhelm(t, 1.);
                if blade_index > 0 && !bolt && s.bolt <= t {
                    bolt = true;
                    s.bolt = t + combat::timer(107570).recharge;
                    row.hit(15, storm_bolt_107570::damage(mh) * phys * normal);
                }
                blade_index += 1;
                blade_ticks -= 1;
                dt = blade_interval;
                if blade_ticks == 0 {
                    s.euphoria = t + violent_euphoria_1270717::seconds();
                    dt = r.delay(5., 1., 0.);
                }
            }
            Bloodthirst | Bloodbath => {}
            Odyn => {
                s.od = t + combat::timer(385059).cd;
                s.enrage = t + odyns_fury_385059::enrage_s();
                s.gain(gen * odyns_fury_385059::rage());

                row.hit(
                    i,
                    normal
                        * (1. + g.mastery)
                        * damage
                        * combat::base()
                        * (load.tier.odyn * odyns_fury_385059::damage(mh, 1., oh) * g.armor
                            + load.tier.odyn_dot
                                * odyns_fury_385059::tick_damage(mh, 1.)
                                * odyns_fury_385059::seconds().min(END - t)
                                * active(t, s.bloodborne, bloodborne_385703::bleed_mul())),
                );
            }
            Whirlwind => {
                s.gain(gen * whirlwind_190411::rage(0., 1.));
                row.hit(
                    i,
                    whirlwind_190411::damage(mh, 1., oh)
                        * phys
                        * barbaric_training_383082::damage_mul()
                        * crit_mul(crit, barbaric_training_383082::crit_bonus_mul()),
                );
                let until = (t + storm_of_blood_1299025::seconds()).min(END);
                row.hit(
                    14,
                    storm_of_blood_1299025::tick_damage(mh)
                        * bleed
                        * speed
                        * (until - s.rend_end.max(t))
                        / storm_of_blood_1299025::period(),
                );
                s.rend_end = until;
            }
        }
        if blood {
            let raw = if rc { bb::damage(mh) } else { bt::damage(mh) };
            let amp = cruelty_392931::damage_mul_r2(flag(enr))
                * spite_383852::damage_mul_r2()
                * load.tier.bt;
            row.hit(
                if a == Bladestorm { 18 } else { i },
                raw * phys * amp * crit_mul(crit, spite_383852::crit_bonus_mul_r2()),
            );
            if a != Bladestorm {
                s.bt = t + hasted(combat::timer(23881).cd, speed);
            }
            if rc {
                let extra = bb::bleed_left(0.).min(END - t.max(s.bleed_end));
                row.hit(12, bb::tick_damage(mh) * bleed * extra / bb::period());
                s.bleed_end = s.bleed_end.max(t) + extra;
                s.crit_stacks = (s.crit_stacks + 1.).min(load.tier.cap);
            }
            s.gain(gen * bt::rage());
            if r.roll(crit) {
                s.gain(gen * cold::rage());
                let old = f64::max(wound_end, t);
                wound_end = (t + cold::seconds() + (old - t).min(0.3 * cold::seconds())).min(END);
                row.hit(13, cold::tick_damage(mh) * bleed * (wound_end - old) / 2.);
            }
            if r.roll(fresh_meat_215568::enrage_p(flag(s.first))) {
                s.enrage = t + enrage_184361::seconds();
            }
            s.first = false;
            s.bloodborne = t + bloodborne_385703::seconds();
        }
        // Both hand attacks are eligible. A proc on the first starts the ICD.
        let attempts = if matches!(a, Crushing | Raging) { 2 } else { 1 };
        for _ in 0..attempts {
            if eligible {
                strike(&mut s, r, &mut row, t, mh, phys, normal);
            }
        }
        if on_gcd && (t - last_proc >= sudden::icd() || last_proc == 0.) {
            let rate = sudden::rate(speed) / 60.;
            let blp = (1. + 3. * ((t - last_proc) * rate - 1.5)).max(1.);
            if r.roll(rate * (t - last_roll).min(10.) * blp) {
                s.sudden(t);
                last_proc = t;
            }
            last_roll = t;
        }
        t += dt.max(0.001);
    }
    row
}
pub fn run(n: u32, r: &mut Rng, g: Gear, args: &[String]) {
    let mut e = Effects::new();
    for a in args {
        let (k, v) = a.split_once('=').unwrap();
        e.insert(k.parse().unwrap(), v.parse().unwrap());
    }
    let load = Loadout::new(g, e);
    let start = Instant::now();
    let (mut mean, mut m2) = (0., 0.);
    let mut damage = [0.; 20];
    let mut casts = [0.; 20];
    for j in 1..=n {
        let o = fight(r, &load);
        let x = o.damage.iter().sum::<f64>() / END;
        let d = x - mean;
        mean += d / j as f64;
        m2 += d * (x - mean);
        for i in 0..20 {
            damage[i] += o.damage[i];
            casts[i] += o.casts[i] as f64;
        }
    }
    let ms = start.elapsed().as_secs_f64() * 1000.;
    let n = n as f64;
    for i in 0..20 {
        println!(
            "{} {:.4} {:.4}",
            NAMES[i],
            casts[i] / n,
            damage[i] / n / END
        );
    }
    println!(
        "DPS {mean:.5} CI95 {:.4} ms {ms:.4}",
        1.96 * (m2 / n / (n - 1.)).sqrt()
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn slayer_priority_respects_enrage_and_sudden_death() {
        let mut s = State {
            rage: 100.,
            reck: 18.,
            ..State::default()
        };
        assert_eq!(s.choose(0., 1.), Rampage);
        s.rage = 40.;
        assert_eq!(s.choose(0., 1.), Bladestorm);
        s.bs = 90.;
        s.sudden(0.);
        assert_eq!(s.choose(0., 1.), Execute);
        s.enrage = 4.;
        s.rage = 60.;
        s.sd = 0.;
        assert_eq!(s.choose(0., 1.), Rampage);
        s.hack = 4.;
        s.charges = 1;
        assert_eq!(s.choose(0., 1.), Crushing);
    }
    #[test]
    fn two_hands_share_one_proc_lockout() {
        let mut s = State {
            attempts: 100.,
            counter: 2.,
            ex: 50.,
            ..State::default()
        };
        let mut row = Row::default();
        let mut r = Rng(31);
        for _ in 0..2 {
            strike(&mut s, &mut r, &mut row, 1., 100., 1., 1.)
        }
        assert_eq!(row.casts[10], 1);
        assert_eq!(s.attempts, 0.);
        assert_eq!(s.sd, 1.);
        assert_eq!(s.ex, 1.);
        assert_eq!(stacks(1., &s.executioner), 1.);
        assert_eq!(stacks(19., &s.executioner), 0.);
    }
    #[test]
    fn renewal_factor_matches_integrated_wait() {
        let step = 0.0001;
        let wait: f64 = (0..60000)
            .map(|i| {
                let x = (i as f64 + 0.5) * step;
                step * (-x - 1.5 * (x - 1.5).max(0.).powi(2)).exp()
            })
            .sum();
        assert!((RPPM_FACTOR * wait - 1.).abs() < 0.00001);
    }
    #[test]
    fn mastery_rune_stacks_and_venom_penalizes_other_ratings() {
        let base = Gear::default();
        let load = Loadout::new(
            base,
            Effects::from([(1279612, 78.2), (1307906, 377.), (13079062, -62.)]),
        );
        let p = load.procs.as_ref().unwrap();
        let mut b = Buffs {
            next: [100.; 5],
            ..Default::default()
        };
        b.runes[..2].fill(10.);
        let rune = b.update(1., p, &mut Rng(1), base);
        assert!(rune.mastery > base.mastery + 78.2 * 1.4 / 4600.);
        b.venom = 20.;
        let penalty = b.update(11., p, &mut Rng(1), base);
        assert!(penalty.crit > base.crit && penalty.vers < base.vers);
        assert!(penalty.mastery < base.mastery && penalty.haste < base.haste);
    }
    #[test]
    fn dr_round_trip_and_thresholds() {
        for (x, y) in [
            (0.23, 0.23),
            (0.3, 0.3),
            (0.4, 0.39),
            (0.5, 0.47),
            (0.6, 0.54),
            (0.8, 0.66),
            (1., 0.76),
        ] {
            assert!((dr(x) - y).abs() < 1e-10);
            assert!((inverse_dr(y) - x).abs() < 1e-10);
        }
    }
    #[test]
    fn rite_uses_current_ratings_and_expires_crit() {
        let base = Gear::default();
        let mut p = Procs::new(base, |_| 0.);
        p.base = [800., 900., 850., 300.];
        p.rite = 141.;
        p.rune = 78.;
        let mut b = Buffs {
            next: [100., 100., 100., 100., 1.],
            ..Default::default()
        };
        b.runes[0] = 10.;
        b.rites[0] = 9.;
        b.update(1., &p, &mut Rng(1), base);
        assert_eq!(b.rites, [0., 0., 16., 0.]);
        assert_eq!(b.ratings(17., &p), p.base);
    }
    #[test]
    fn physical_item_damage_obeys_armor() {
        let run = |armor, id| {
            let gear = Gear {
                armor,
                ..Gear::default()
            };
            let load = Loadout::new(gear, Effects::from([(id, 100.)]));
            fight(&mut Rng(712), &load).damage[16]
        };
        assert!(run(1., 1291728) > 0.);
        assert_eq!(run(0.5, 1291728), run(1., 1291728) * 0.5);
        assert_eq!(run(0.5, 1291718), run(1., 1291718));
    }
    #[test]
    fn tier_effects_follow_equipment() {
        let new = |e| Loadout::new(Gear::default(), e);
        let empty = new(Effects::new());
        assert_eq!(empty.tier.ramp, 1.);
        assert_eq!(empty.tier.extension, 0.);
        let first = new(Effects::from([(12648771, 10.), (12648781, 2500.)]));
        assert_eq!(first.tier.ramp, 1.1);
        assert_eq!(first.tier.reduction, 2.5);
        assert_eq!(first.tier.max_extensions, 0);
        let second = new(Effects::from([(12966452, 2000.), (12966453, 3.)]));
        assert_eq!(second.tier.reduction, 0.);
        assert_eq!(second.tier.extension, 2.);
        assert_eq!(second.tier.max_extensions, 3);
    }
    #[test]
    fn slayer_actions_do_damage_without_items() {
        let l = Loadout::new(Gear::default(), Effects::new());
        let a = fight(&mut Rng(712), &l);
        let b = fight(&mut Rng(712), &l);
        assert_eq!(a.damage, b.damage);
        for i in [6, 10, 18, 19] {
            assert!(a.damage[i] > 0., "{}", NAMES[i]);
        }
        assert_eq!(a.damage[16], 0.);
    }
}
