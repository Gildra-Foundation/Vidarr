// Single target Mountain Thane. Event times are seconds, rage is in points.
use std::time::Instant;
#[derive(Clone, Copy)]
struct Spell(f64, f64, f64); // effective AP coefficient, bonus crit probability, crit bonus multiplier
#[derive(Clone, Copy)]
enum Action {
    Rampage,
    Bloodbath,
    Bloodthirst,
    CrushingBlow,
    RagingBlow,
    Execute,
    OdynsFury,
}
enum Cond {
    Any,
    Urgent,
    Reck,
}
use Action::*;
use Cond::*;
include!("model.rs");
#[derive(Clone, Copy)]
struct Gear {
    ap: f64,
    haste: f64,
    crit: f64,
    vers: f64,
    mastery: f64,
    armor: f64,
    mh: f64,
    mhs: f64,
    mhavg: f64,
    oh: f64,
    ohs: f64,
    ohavg: f64,
}
impl Default for Gear {
    fn default() -> Self {
        Self {
            ap: AP,
            haste: HASTE,
            crit: CRIT,
            vers: VERS,
            mastery: MASTERY,
            armor: ARMOR,
            mh: MH,
            mhs: MHS,
            mhavg: MHAVG,
            oh: OH,
            ohs: OHS,
            ohavg: OHAVG,
        }
    }
}
impl Gear {
    fn read(args: Vec<String>) -> Self {
        if args.is_empty() {
            return Self::default();
        }
        assert_eq!(
            args.len(),
            12,
            "expected AP haste crit vers mastery armor_factor MH_dps speed avg OH_dps speed avg"
        );
        let mut values = args
            .iter()
            .map(|x| x.parse::<f64>().expect("invalid gear input"));
        let g = Self {
            ap: values.next().unwrap(),
            haste: values.next().unwrap(),
            crit: values.next().unwrap(),
            vers: values.next().unwrap(),
            mastery: values.next().unwrap(),
            armor: values.next().unwrap(),
            mh: values.next().unwrap(),
            mhs: values.next().unwrap(),
            mhavg: values.next().unwrap(),
            oh: values.next().unwrap(),
            ohs: values.next().unwrap(),
            ohavg: values.next().unwrap(),
        };
        assert!([g.ap, g.mh, g.mhs, g.mhavg, g.oh, g.ohs, g.ohavg, g.armor]
            .iter()
            .all(|x| x.is_finite() && *x > 0.));
        assert!(
            g.armor <= 1.
                && [g.haste, g.crit, g.vers, g.mastery]
                    .iter()
                    .all(|x| (0.0..=1.0).contains(x))
        );
        g
    }
}
// SimC stores integer milliseconds. Round durations down before adding lag.
// At 12.699% haste the GCD is 1330 ms, not 1331 ms.
fn hasted(base: f64, speed: f64) -> f64 {
    (base * 1000. / speed).floor() / 1000.
}
const TOLERANCE: f64 = 0.25;
const END: f64 = 300.;
const INF: f64 = 1e6;
const NAMES: [&str; 13] = [
    "Rampage",
    "Bloodbath",
    "Bloodthirst",
    "CrushingBlow",
    "RagingBlow",
    "Execute",
    "OdynsFury",
    "Lightning",
    "MeleeMH",
    "MeleeOH",
    "BloodbathDot",
    "DeepWounds",
    "Charge",
];
struct Rng(u64);
impl Rng {
    fn unit(&mut self) -> f64 {
        let mut x = self.0;
        x ^= x << 13;
        x ^= x >> 7;
        x ^= x << 17;
        self.0 = x;
        (x >> 11) as f64 / 9007199254740992.
    }
    fn roll(&mut self, p: f64) -> bool {
        self.unit() < p
    }
    fn delay(&mut self, mean_ms: f64, sd_ms: f64, min_ms: f64) -> f64 {
        loop {
            let val = mean_ms + sd_ms * self.normal();
            if val >= min_ms {
                return val.floor() / 1000.;
            }
        }
    }
    fn normal(&mut self) -> f64 {
        (-2. * self.unit().max(f64::MIN_POSITIVE).ln()).sqrt()
            * (std::f64::consts::TAU * self.unit()).cos()
    }
}
#[derive(Default)]
struct ResultRow {
    damage: [f64; 13],
    casts: [u32; 13],
    up: f64,
    reck: f64,
}
impl ResultRow {
    fn add(&mut self, i: usize, d: f64) {
        self.damage[i] += d;
        self.casts[i] += 1
    }
}
fn bonus(active: bool, p: f64) -> f64 {
    if active {
        1. + p / 100.
    } else {
        1.
    }
}
#[derive(Default)]
struct State {
    gear: Gear,
    rage: f64,
    enrage: f64,
    reck: f64,
    avatar: f64,
    drinker: f64,
    berserk: [f64; 10],
    cursor: usize,
    berserk_at: f64,
    scent: u8,
    scent_exp: f64,
    burst: u8,
    burst_exp: f64,
    sudden: f64,
    bt: f64,
    ex: f64,
    od: f64,
    rb: f64,
    charges: i32,
    next_reck: f64,
}
impl State {
    fn gain(&mut self, r: f64) {
        self.rage = (self.rage + r).min(100.)
    }
    fn stack(&mut self, t: f64) {
        // All stacks have the same lifetime, so the oldest slot expires first.
        self.berserk[self.cursor] = t + D1269349;
        self.cursor = (self.cursor + 1) % 10;
    }
    // Delayed buffs merge triggers before the first application. A simultaneous
    // Rampage therefore contributes one more stack to Recklessness.
    fn request_berserk(&mut self, t: f64, count: usize, r: &mut Rng) {
        if self.cursor == 0 && self.berserk[0] == 0. || t >= self.berserk_at + 0.5 {
            self.berserk_at = t + r.delay(30., 5., 0.);
        } else if t >= self.berserk_at {
            return;
        }
        for _ in 0..count {
            self.stack(self.berserk_at)
        }
    }
    fn power(&self, t: f64) -> f64 {
        let stacks = self
            .berserk
            .iter()
            .filter(|&&e| e > t && e <= t + D1269349)
            .count();
        (self.gear.ap * (1. + stacks as f64 * E1269349_1 / 100.)).floor()
    }
    fn multiplier(&self, t: f64) -> f64 {
        (1. + self.gear.vers)
            * bonus(t < self.avatar, E107574_1)
            * if t < self.enrage {
                1. + self.gear.mastery + E184362_5 * MASTERY_UNIT
            } else {
                1.
            }
    }
    fn cost(&self, t: f64) -> f64 {
        rampage_184367::cost()
            + rampaging_berserker_1269309::cost_delta_r2((self.reck > t) as u8 as f64)
    }
    fn cooldown(&self, a: Action) -> f64 {
        match a {
            Bloodbath | Bloodthirst => self.bt,
            RagingBlow | CrushingBlow if self.charges == 0 => self.rb,
            Execute => self.ex,
            OdynsFury => self.od,
            _ => 0.,
        }
    }
    fn allowed(&self, a: Action, t: f64) -> bool {
        match a {
            Rampage => self.rage >= self.cost(t),
            Bloodbath | CrushingBlow => self.reck > t,
            Bloodthirst | RagingBlow => self.reck <= t,
            Execute => self.sudden > t || t >= END * (1. - massacre_206315::hp_threshold()),
            OdynsFury => true,
        }
    }
    fn choose(&self, t: f64, gcd: f64) -> Option<Action> {
        let reck = self.reck > t;
        for &(a, ref cond) in RULES {
            if !match cond {
                Any => true,
                Reck => reck,
                Urgent => {
                    ((self.enrage - t) * 1000.).round() < (gcd * 1000.).round() || self.rage >= 100.
                }
            } {
                continue;
            }
            if self.allowed(a, t) && self.cooldown(a) <= t + TOLERANCE + 1e-9 {
                return Some(a);
            }
        }
        None
    }
}
#[derive(Clone, Copy)]
struct Dot {
    weight: f64,
    end: f64,
    next: f64,
    period: f64,
    duration: f64,
    spell: Spell,
    idx: usize,
}
impl Dot {
    fn refresh(&mut self, t: f64) {
        if self.end <= t {
            self.next = t + self.period;
            self.weight = 1.
        } else if self.idx == 11 {
            // A new Deep Wounds application adds a full set of ticks to the remaining pool.
            let left = 1. + ((self.end - self.next) / self.period).round();
            let ticks = self.duration / self.period;
            self.weight = (ticks + left * self.weight) / (ticks + 1.);
            self.end = self.next + self.duration;
            return;
        }
        if self.idx == 10 {
            self.end = t.max(self.end) + self.duration;
            return;
        }
        self.end = t + self.duration + (self.end - t).clamp(0., 0.3 * self.duration)
    }
}
#[allow(dead_code)]
#[path = "formulas/lib.rs"]
mod book;
mod combat;
mod slayer;
use book::fast::*;
fn fight(r: &mut Rng, g: Gear) -> ResultRow {
    let [bt, bb, dot_spell, rb, ro, cb, co, ex, eo, dw, od, oo, ls, r1, r2, r3, r4, od2, bleed] =
        combat::thane();
    let mut out = ResultRow::default();
    let mut s = State {
        gear: g,
        rage: charge_100::rage(),
        charges: improved_raging_blow_383854::charges() as i32,
        rb: INF,
        ..Default::default()
    };
    out.add(
        12,
        charge_100::damage(1.)
            * (g.ap.floor() + (g.mh * POWER).floor())
            * g.armor
            * (1. + g.vers)
            * (1. + g.crit),
    );
    let speed = 1. + g.haste;
    let gcd = hasted(GCD, speed);
    let mut dots = [
        Dot {
            weight: 1.,
            end: 0.,
            next: INF,
            period: T113344,
            duration: D113344,
            spell: dot_spell,
            idx: 10,
        },
        Dot {
            weight: 1.,
            end: 0.,
            next: INF,
            period: T262115,
            duration: D262115,
            spell: dw,
            idx: 11,
        },
        Dot {
            weight: 1.,
            end: 0.,
            next: INF,
            period: T385060,
            duration: D385060,
            spell: bleed,
            idx: 6,
        },
    ];
    let mut swings = [0., r.delay(50., 25., 10.)];
    let (mut t, mut ready, mut first, mut last_roll, mut last_proc) =
        (0.0_f64, 0.0_f64, true, 0., 0.);
    let mut queued = None;
    while t < END {
        let enr = t < s.enrage;
        let mut reck = t < s.reck;
        let mut gen = bonus(reck, E1719_1);
        if t >= s.rb {
            s.charges += 1;
            s.rb = if s.charges < improved_raging_blow_383854::charges() as i32 {
                t + hasted(combat::timer(85288).recharge, speed)
            } else {
                INF
            };
        }
        for (i, (swing, (base, avg))) in swings
            .iter_mut()
            .zip([(g.mhs, g.mhavg), (g.ohs, g.ohavg)])
            .enumerate()
        {
            if *swing <= t {
                let hand = if i == 0 { 1. } else { 0.5 };
                let miss = if enr { 0. } else { 0.19 };
                let dmg = (avg + base * s.power(t) / POWER)
                    * hand
                    * combat::auto()
                    * g.armor
                    * s.multiplier(t);
                out.add(8 + i, dmg * (1. - miss + g.crit));
                if !r.roll(miss) {
                    s.gain((base * 1.75 * bonus(true, E262231_3) * hand * 10.).round() / 10. * gen);
                }
                *swing += hasted(base, speed);
            }
        }
        // SimC permits selecting an action 250 ms before its cooldown ends.
        if queued.is_none() && t >= ready && s.next_reck > t && s.next_reck <= t + TOLERANCE {
            ready = s.next_reck;
        }
        if queued.is_none() && t >= s.next_reck && t >= ready {
            s.gain(reckless_abandon_396749::rage());
            s.reck = t + recklessness_1719::seconds() * rampaging_berserker_1269310::duration_mul();
            s.next_reck = t + combat::timer(1719).cd;
            out.reck += 1.;
            s.request_berserk(t, E1269310_2 as usize, r);
            reck = true;
            gen = bonus(true, E1719_1);
        }
        if ready <= t || dots.iter().any(|d| d.next <= t) {
            let crit = g.crit
                + if reck {
                    recklessness_1719::crit_add()
                } else {
                    0.
                };
            let ap = s.power(t);
            let mh = ap + (POWER * g.mh).floor();
            let oh = (ap + (POWER * g.oh).floor()) * 0.5;
            let hit = |spell: Spell, power: f64, cm: f64| {
                spell.0 * power * (1. + (crit + spell.1).min(1.) * spell.2 * cm)
            };
            for dot in &mut dots {
                if dot.next <= t {
                    if t <= dot.end + 1e-8 {
                        out.damage[dot.idx] +=
                            dot.weight * hit(dot.spell, mh, 1.) * s.multiplier(t);
                        dot.next += dot.period;
                    } else {
                        dot.next = INF
                    }
                }
            }
            if ready <= t {
                // Recheck availability at execution, including the end of Recklessness.
                let selected = match queued.take() {
                    Some(a) => s.allowed(a, t).then_some(a),
                    None => s.choose(t, gcd),
                };
                if let Some(a) = selected {
                    let cd = s.cooldown(a);
                    if cd > t {
                        ready = cd;
                        queued = Some(a);
                    } else {
                        let idx = a as usize;
                        ready = t + gcd + r.delay(5., 1., 0.);
                        let mult = s.multiplier(t);
                        let phys = mult * g.armor;
                        let cruelty = bonus(enr, E392931_1);
                        match a {
                            Rampage => {
                                let cost = s.cost(t);
                                s.rage -= cost;
                                s.next_reck = (s.next_reck - cost / E152278_3).max(t + 0.001);
                                if r.roll(frothing_berserker_392792::chance()) {
                                    s.gain(cost * E392792_2 / 100.)
                                }
                                s.enrage = t + enrage_184361::seconds();
                                if t >= s.scent_exp {
                                    s.scent = 0
                                }
                                s.scent = (s.scent + 1).min(2);
                                s.scent_exp = t + D1265399;
                                let damage = hit(r1, oh, 1.);
                                out.add(
                                    idx,
                                    damage * g.armor * s.multiplier(t) * bonus(reck, E1269309_2),
                                );
                                s.request_berserk(t + 0.001, 1, r);
                                for (spell, delay, off) in [
                                    (r2, DELAY184709, false),
                                    (r3, DELAY201364, true),
                                    (r4, DELAY201363, false),
                                ] {
                                    let at = t + delay;
                                    if at < END {
                                        let power = s.power(at);
                                        let weapon = if off {
                                            (power + (g.oh * POWER).floor()) * 0.5
                                        } else {
                                            power + (g.mh * POWER).floor()
                                        };
                                        let crit = g.crit
                                            + if at < s.reck {
                                                recklessness_1719::crit_add()
                                            } else {
                                                0.
                                            };
                                        out.damage[idx] += spell.0
                                            * weapon
                                            * (1. + (crit + spell.1) * spell.2)
                                            * g.armor
                                            * s.multiplier(at)
                                            * bonus(at < s.reck, E1269309_2);
                                    }
                                }
                            }
                            Bloodthirst | Bloodbath => {
                                let b = if reck { bb } else { bt };
                                let scent = s.scent > 0 && s.scent_exp > t;
                                let burst = s.burst > 0 && s.burst_exp > t;
                                out.add(
                                    idx,
                                    hit(b, mh, 1.)
                                        * phys
                                        * cruelty
                                        * bonus(scent, E1265399_1)
                                        * bonus(burst, E437121_2),
                                );
                                if scent {
                                    s.scent -= 1
                                }
                                if reck {
                                    dots[0].refresh(t);
                                    out.casts[10] += 1
                                }
                                s.bt = t + hasted(combat::timer(23881).cd, speed);
                                s.gain(bloodthirst_23881::rage() * gen);
                                if burst {
                                    s.burst -= 1;
                                    s.bt = t;
                                    s.gain(E437121_3 / 10. * gen)
                                }
                                let critical = r.roll(crit + b.1);
                                if critical {
                                    s.drinker = t + D1265403
                                }
                                if first || r.roll(fresh_meat_215568::enrage_p(0.)) {
                                    s.enrage = t + enrage_184361::seconds()
                                }
                                first = false;
                                if s.enrage > t {
                                    s.enrage += deft_experience_383295::extend_s_r2(
                                        critical as u8 as f64,
                                        1.,
                                    )
                                }
                            }
                            RagingBlow | CrushingBlow => {
                                let (m, o) = if reck { (cb, co) } else { (rb, ro) };
                                let cm = bonus(reck, E1719_13);
                                out.add(
                                    idx,
                                    (hit(m, mh, cm) + hit(o, oh, cm))
                                        * phys
                                        * cruelty
                                        * bonus(enr, E392936_2)
                                        * bonus(t < s.drinker, E1265403_1),
                                );
                                s.gain(raging_blow_85288::rage() * gen);
                                s.charges -= 1;
                                if s.rb == INF {
                                    s.rb = t + hasted(combat::timer(85288).recharge, speed)
                                }
                                if r.roll((E85288_1 + if enr { E392936_1 } else { 0. }) / 100.) {
                                    s.charges += 1;
                                    if s.charges == improved_raging_blow_383854::charges() as i32 {
                                        s.rb = INF;
                                    }
                                }
                            }
                            Execute => {
                                s.sudden = 0.;
                                s.ex = t + hasted(
                                    combat::timer(5308).cd + massacre_206315::cd_delta(),
                                    speed,
                                );
                                s.gain(improved_execute_316402::rage() * gen);
                                out.add(idx, (hit(ex, mh, 1.) + hit(eo, oh, 1.)) * phys);
                                out.casts[11] += 1;
                                dots[1].refresh(t)
                            }
                            OdynsFury => {
                                s.od = t + combat::timer(385059).cd;
                                s.enrage = t + enrage_184361::seconds();
                                s.gain(odyns_fury_385059::rage() * gen);
                                out.add(
                                    idx,
                                    (hit(od, mh, 1.) + hit(od2, mh, 1.) + 2. * hit(oo, oh, 1.))
                                        * g.armor
                                        * s.multiplier(t),
                                );
                                dots[2].refresh(t)
                            }
                        }
                        if matches!(a, Execute | CrushingBlow | RagingBlow)
                            && r.roll(lightning_strikes_434969::chance(
                                (s.avatar > t) as u8 as f64,
                            ))
                        {
                            s.gain(thorims_might_436152::rage());
                            out.add(7, hit(ls, mh, 1.) * mult);
                            if r.roll(burst_of_power_437118::chance()) {
                                s.burst = 2;
                                s.burst_exp = t + D437121
                            }
                            if s.avatar <= t && r.roll(E437134_2 / 100.) {
                                s.avatar = t + E437134_3
                            }
                        }
                        let rate = sudden_death_29725::rate(speed) / 60.;
                        let blp = (1. + 3. * ((t - last_proc) * rate - 1.5)).max(1.);
                        if t - last_proc >= SD_ICD || last_proc == 0. {
                            if r.roll(rate * (t - last_roll).min(10.) * blp) {
                                s.sudden = t + D52437;
                                s.ex = t;
                                last_proc = t
                            }
                            last_roll = t;
                        }
                    }
                } else {
                    ready = t + r.delay(100., 10., 1.);
                }
            }
        }
        let next = [
            ready,
            s.rb,
            swings[0],
            swings[1],
            dots[0].next,
            dots[1].next,
            dots[2].next,
            END,
        ]
        .into_iter()
        .fold(INF, |x, y| if y < x { y } else { x });
        debug_assert!(next > t);
        out.up += (next.min(s.enrage) - t).max(0.);
        t = next;
    }
    out
}
fn main() {
    let mut args = std::env::args().skip(1);
    let n = args.next().unwrap_or("1000".into()).parse::<u32>().unwrap();
    let mut rng = Rng(args.next().unwrap_or("987654321".into()).parse().unwrap());
    assert!(n > 1 && rng.0 != 0);
    let mut params: Vec<_> = args.collect();
    if params.first().is_some_and(|s| s == "slayer") {
        return slayer::run(
            n,
            &mut rng,
            Gear::read(params[1..13].to_vec()),
            &params[13..],
        );
    }
    if params.first().is_some_and(|s| s == "thane") {
        params.remove(0);
    }
    let gear = Gear::read(params);
    let start = Instant::now();
    let mut sum = ResultRow::default();
    let (mut mean, mut m2) = (0., 0.);
    for j in 1..=n {
        let o = fight(&mut rng, gear);
        let x = o.damage.iter().sum::<f64>() / END;
        let d = x - mean;
        mean += d / j as f64;
        m2 += d * (x - mean);
        for i in 0..13 {
            sum.casts[i] += o.casts[i];
            sum.damage[i] += o.damage[i]
        }
        sum.up += o.up;
        sum.reck += o.reck;
    }
    let ms = start.elapsed().as_secs_f64() * 1000.;
    let n = n as f64;
    for i in 0..13 {
        println!(
            "{} {:.4} {:.4}",
            NAMES[i],
            sum.casts[i] as f64 / n,
            sum.damage[i] / n / END
        )
    }
    println!(
        "Enrage {:.4} Recklessness {:.4}",
        sum.up / n / END * 100.,
        sum.reck / n
    );
    println!(
        "DPS {mean:.5} CI95 {:.4} ms {ms:.4}",
        1.96 * (m2 / n / (n - 1.)).sqrt()
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn priority_and_resources() {
        let mut s = State {
            rage: COST,
            reck: RECK,
            ..Default::default()
        };
        assert!(matches!(s.choose(0., GCD), Some(Rampage)));
        s.enrage = D184362;
        assert!(matches!(s.choose(0., GCD), Some(Bloodbath)));
        assert_eq!(s.cost(0.), 50.);
        assert_eq!(s.cost(RECK), 80.);
        s.gain(50.);
        assert_eq!(s.rage, 100.);
    }
    #[test]
    fn periodic_pool_preserves_damage() {
        let mut d = Dot {
            weight: 1.,
            end: 6.,
            next: 4.,
            period: 1.,
            duration: 6.,
            spell: DW,
            idx: 11,
        };
        d.refresh(3.2);
        assert_eq!(d.end, 10.);
        assert!((d.weight * 7. - 9.).abs() < 1e-10);
        d.idx = 10;
        d.refresh(4.5);
        assert_eq!(d.end, 16.);
    }
    #[test]
    fn mastery_points() {
        let s = State {
            enrage: 4.,
            ..Default::default()
        };
        assert!((s.multiplier(1.) / s.multiplier(5.) - 1. - MASTERY - 0.21).abs() < 1e-10);
    }
    #[test]
    fn deterministic() {
        let mut a = Rng(13);
        let mut b = Rng(13);
        for _ in 0..50 {
            let x = fight(&mut a, Gear::default());
            let y = fight(&mut b, Gear::default());
            assert_eq!(x.damage, y.damage);
            assert!(x.up <= END && x.up > 0.);
            assert!(x.damage.iter().all(|v| v.is_finite() && *v >= 0.));
            assert_eq!(x.casts[8], (END * (1. + HASTE) / MHS).ceil() as u32);
        }
    }
}

#[cfg(test)]
mod gear_tests {
    use super::*;
    #[test]
    fn input_matches_default() {
        let g = Gear::read(
            [
                AP, HASTE, CRIT, VERS, MASTERY, ARMOR, MH, MHS, MHAVG, OH, OHS, OHAVG,
            ]
            .iter()
            .map(|x| x.to_string())
            .collect(),
        );
        assert_eq!(
            fight(&mut Rng(53), g).damage,
            fight(&mut Rng(53), Gear::default()).damage
        );
    }
    #[test]
    fn versatility_scales_damage_only() {
        let g = Gear::default();
        let other = Gear {
            vers: g.vers + 0.02,
            ..g
        };
        let a = fight(&mut Rng(73), g);
        let b = fight(&mut Rng(73), other);
        assert_eq!(a.casts, b.casts);
        for (x, y) in a.damage.iter().zip(b.damage) {
            assert!((x * (1. + other.vers) / (1. + g.vers) - y).abs() < 1e-6);
        }
    }
    #[test]
    fn haste_changes_swings() {
        let a = fight(&mut Rng(111), Gear::default());
        let b = fight(
            &mut Rng(111),
            Gear {
                haste: 0.23,
                ..Default::default()
            },
        );
        assert!(b.casts[8] > a.casts[8] && b.casts[9] > a.casts[9]);
    }
}

#[cfg(test)]
mod timing_tests {
    use super::*;
    #[test]
    fn equal_enrage_and_gcd_keeps_bloodbath_first() {
        let gcd = hasted(1.5, 1.1269873379863218);
        assert_eq!(gcd, 1.330);
        let s = State {
            rage: 65.,
            reck: 18.,
            enrage: 4.,
            ..Default::default()
        };
        assert!(matches!(s.choose(2.670, gcd), Some(Bloodbath)));
        assert!(matches!(s.choose(2.671, gcd), Some(Rampage)));
    }
    #[test]
    fn queue_waits_for_cooldown_and_checks_recklessness_again() {
        let mut s = State {
            reck: 10.,
            bt: 10.1,
            charges: 1,
            ..Default::default()
        };
        assert!(matches!(s.choose(9.85, 1.33), Some(Bloodbath)));
        assert!(!s.allowed(Bloodbath, s.bt));
        assert!(s.allowed(Bloodthirst, s.bt));
        s.bt = 10.101;
        assert!(matches!(s.choose(9.85, 1.33), Some(CrushingBlow)));
    }
    #[test]
    fn delayed_berserk_merges_stacks_then_enforces_icd() {
        let mut s = State::default();
        let mut r = Rng(113);
        s.request_berserk(0., 3, &mut r);
        s.request_berserk(0.001, 1, &mut r);
        let at = s.berserk_at;
        assert_eq!(s.power(0.), AP.floor());
        s.request_berserk(at + 0.01, 1, &mut r);
        assert_eq!(s.power(at + 0.1), (AP * 1.12).floor());
        assert_eq!(s.power(at + D1269349), AP.floor());
    }
    #[test]
    fn bloodbath_count_near_haste_boundary() {
        let mut rng = Rng(3021);
        let g = Gear {
            haste: 0.12698733798632178,
            crit: 0.32808540804098885,
            ..Default::default()
        };
        let total: u32 = (0..1000)
            .map(|_| fight(&mut rng, g).casts[Bloodbath as usize])
            .sum();
        assert!((27.5..28.5).contains(&(total as f64 / 1000.)));
    }
}
