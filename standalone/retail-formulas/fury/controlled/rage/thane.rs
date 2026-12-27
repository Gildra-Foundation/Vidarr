//! The archived Mountain Thane. Only the single-target, full-raid profile
//! is supported. Shape and gear policy are checked before entering this path.
use super::*;
use crate::fury::{
    controlled::duration,
    raw,
    thane::{Buffs, Snapshot},
    Fury,
};
use crate::Error as PrepareError;

fn priority() -> Result<&'static Priority, PrepareError> {
    static POLICY: LazyLock<Option<Priority>> = LazyLock::new(|| {
        crate::apl::Policy::prepare(
            72,
            "thane",
            |_, key| {
                Some(match key {
                    "buff.enrage.remains" => 0,
                    "gcd" => 1,
                    "buff.recklessness.up" => 2,
                    "rage" => 3,
                    "talent.deep_wounds" => 4,
                    "buff.hack_and_slash.up" => 5,
                    "talent.wrath_and_fury" => 6,
                    "buff.avatar.up" => 7,
                    "buff.avatar.remains" => 8,
                    // No Thunder Blast or MID2 set on the checked export.
                    "buff.fury_mid2_4pc_crit.stack"
                    | "buff.thunder_blast.stack"
                    | "buff.thunder_blast.remains" => 9,
                    _ => return None,
                })
            },
            |name, opts| {
                if opts.is_empty() {
                    match name {
                        "execute" => Some(Action::Execute),
                        "odyns_fury" => Some(Action::Odyn),
                        // SimC resolves all three as unavailable on this export.
                        "avatar" | "thunder_blast" | "thunder_clap" => Some(Action::Omitted),
                        _ => attack(name),
                    }
                } else {
                    None
                }
            },
        )
        .ok()
    });
    POLICY.as_ref().ok_or(PrepareError::Entry)
}

pub struct Battle {
    base: RagePlan,
    rules: Rules,
}

struct Rules {
    darkness: Option<f64>,
    lightning: f64,
    lightning_critical: f64,
    chance: f64,
    chance_bonus: f64,
    lightning_rage: f64,
    avatar_chance: f64,
    avatar_duration: Ms,
    avatar: f64,
    burst_chance: f64,
    burst_duration: Ms,
    burst_cap: u16,
    burst_damage: f64,
    burst_rage: f64,
    scent_duration: Ms,
    scent_cap: u16,
    scent_damage: f64,
    drinker_duration: Ms,
    drinker_damage: f64,
    reck_rage: f64,
    deep_wounds: bool,
    wrath: bool,
}

impl Battle {
    pub(crate) fn prepare(build: &Fury, mut s: Snapshot) -> Result<Self, PrepareError> {
        // sc_warrior.cpp:9607. Powerful Enrage adds mastery points only
        // inside the Enrage branches. The static snapshot stays unchanged.
        if build.entry(119112).is_some() {
            s.combat.mastery_points += raw(184362, 5);
        }
        // Storm Bolt is learned but is absent from the Thane list. Do not
        // enter Slayer's Bladestorm-specific validation or policy.
        let mut base = RagePlan::from_build(s.combat, s.strength_before_floor, s.weapons, build)?;
        let direct = base.common.direct_factor;
        base.execute = Some(execute::Plan::prepare(s.combat, direct, build)?);
        base.bleeds = bleeds::Plan::prepare(build, s.combat)?;
        base.odyn = Some(odyn::Plan::prepare(s.combat, direct)?);
        base.speed = Some(speed::Plan::prepare(s.combat, s.weapons, build)?);
        base.slayer_control = true; // observe Enrage expiry when Rampage is ready
        if [
            117400, 117402, 117404, 117405, 118834, 136069, 136447, 136454, 136735,
        ]
        .iter()
        .any(|id| build.entry(*id).is_none())
        {
            return Err(PrepareError::Hero);
        }
        let stance = opening::stance()?;
        for hand in &mut base.hands {
            hand.damage *= stance;
        }
        base.charge = Some(opening::Charge::prepare(
            s.combat,
            base.common.direct_factor,
            build,
        )?);
        base.vulnerability = Buffs::FULL.raid.prepare()?.1;
        base.extra_swings = Buffs::FULL.raid.skyfury.repeats()?;
        base.speed
            .as_mut()
            .ok_or(PrepareError::Entry)?
            .add_bloodlust(crate::raid::Bloodlust::at(0)?, s.weapons, build);
        base.potion = Some(plate::OpeningPotion::prepare(
            base.berserk.as_ref().ok_or(PrepareError::Entry)?,
            false,
            None,
        ));
        base.priority = priority()?;
        // Strength of the Mountain and Thorim's Might. Check spell masks on
        // each child, including the off hand, rather than the parent cost.
        let factor = |id| {
            let target = spell(id).ok_or(PrepareError::Entry)?;
            [117405, 118834]
                .iter()
                .find_map(|&node| {
                    build
                        .entry(node)?
                        .effects()
                        .find_map(|effect| effect.amount_factor(target, false))
                })
                .ok_or(PrepareError::Entry)
        };
        for (row, id) in base
            .common
            .strikes
            .damage
            .iter_mut()
            .zip(crate::fury::StrikePlan::IDS)
        {
            let mult = factor(id)?;
            for value in row {
                *value *= mult;
            }
        }
        for part in base
            .parts
            .iter_mut()
            .chain(&mut base.execute.as_mut().unwrap().hands)
        {
            part.base *= factor(part.id)?;
        }
        // 435791 is Nature damage. Direct Fury aura #1 and label #11 both
        // apply. Avoid the physical armor term on this child.
        let lightning = Part::direct(435791, false, s.combat, 1. + s.combat.versatility).base
            * (1. + raw(137050, 11) / 100.)
            * (1. + build.raw(136069, 1) / 100.);
        let burst = spell(437121).ok_or(PrepareError::Entry)?;
        let rules = Rules {
            darkness: None,
            lightning,
            // Conductivity #2 amplifies only the critical damage bonus.
            lightning_critical: 1. + build.raw(136069, 2) / 100.,
            chance: build.raw(117400, 1) / 100.,
            chance_bonus: build.raw(117400, 2) / 100.,
            lightning_rage: build.raw(118834, 1) / 10.,
            avatar_chance: build.raw(117402, 2) / 100.,
            avatar_duration: (build.raw(117402, 3) * 1000.) as Ms,
            avatar: 1. + raw(107574, 1) / 100.,
            burst_chance: f64::from(
                spell(437118)
                    .and_then(|s| s.proc_percent)
                    .ok_or(PrepareError::Entry)?,
            ) / 100.,
            burst_duration: duration(437121),
            burst_cap: burst.max_stacks.ok_or(PrepareError::Entry)?,
            burst_damage: 1. + raw(437121, 2) / 100.,
            burst_rage: raw(437121, 3) / 10.,
            scent_duration: duration(1265399),
            scent_cap: spell(1265399)
                .and_then(|s| s.max_stacks)
                .ok_or(PrepareError::Entry)?,
            scent_damage: raw(1265399, 1) / 100.,
            drinker_duration: duration(1265403),
            drinker_damage: 1. + raw(1265403, 1) / 100.,
            reck_rage: base.ability_bonus,
            deep_wounds: build.entry(136451).is_some(),
            wrath: build.entry(112255).is_some(),
        };
        Ok(Self { base, rules })
    }
    pub(crate) fn enable_darkness(
        &mut self,
        build: &Fury,
        normal: Snapshot,
        mut active: Snapshot,
    ) -> Result<(), PrepareError> {
        // All damage sources use the same versatility ratio. Do not bake
        // it into the precomputed strikes a second time.
        let ratio = (1. + active.combat.versatility) / (1. + normal.combat.versatility);
        active.combat.versatility = normal.combat.versatility;
        let boosted = Self::prepare(build, active)?.base;
        let clock = self.base.speed.as_mut().ok_or(PrepareError::Entry)?;
        clock.gear_offset = clock.clocks.len();
        clock
            .clocks
            .extend(boosted.speed.ok_or(PrepareError::Entry)?.clocks);
        self.base
            .rating_profiles
            .push(Some(Box::new(plate::RatingProfile {
                common: boosted.common,
                mastery: boosted.mastery,
                bleeds: boosted.bleeds,
                odyn: boosted.odyn,
            })));
        self.rules.darkness = Some(ratio);
        Ok(())
    }

    pub fn start(&self, seed: u64, trial: u64, trace: bool) -> Player<'_> {
        Player {
            base: self.base.start(seed, trial),
            hero: State {
                rules: &self.rules,
                trace: trace.then(Vec::new),
                darkness: self.rules.darkness.map(|_| Darkness {
                    timer: Default::default(),
                    rng: Stream::new(seed ^ 1253327, trial),
                    end: 0,
                    procs: 0,
                    uptime: 0,
                }),
                scent: 0,
                scent_end: 0,
                drinker_end: 0,
                burst: 0,
                burst_end: 0,
                avatar_end: 0,
            },
        }
    }
}

pub struct Player<'a> {
    base: Fighter<'a>,
    hero: State<'a>,
}

impl Player<'_> {
    pub fn darkness(&self) -> Option<(u32, Ms)> {
        self.hero.darkness.as_ref().map(|d| (d.procs, d.uptime))
    }
    pub fn trace(&self) -> Option<&[Decision]> {
        self.hero.trace.as_deref()
    }
    pub fn fighter(&self) -> &Fighter<'_> {
        &self.base
    }
}

impl Actor for Player<'_> {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        if w.encounter_end != 120000
            || w.start != 0
            || w.end != w.encounter_end
            || w.phase.moving
            || !w.phase.in_melee
            || w.phase.enemies.len() != 1
        {
            return Err(Error::Unsupported);
        }
        self.base
            .step_hero::<true, S>(now, w, out, Some(&mut self.hero))
    }
}

#[derive(Clone, Copy, Debug)]
pub struct Decision {
    pub ms: Ms,
    pub action: &'static str,
    pub rage: f64,
}

struct Darkness {
    timer: retail_combat::rppm::RealPpm,
    rng: Stream,
    end: Ms,
    procs: u32,
    uptime: Ms,
}

pub(super) struct State<'a> {
    darkness: Option<Darkness>,
    rules: &'a Rules,
    trace: Option<Vec<Decision>>,
    scent: u16,
    scent_end: Ms,
    drinker_end: Ms,
    burst: u16,
    burst_end: Ms,
    avatar_end: Ms,
}

#[derive(Clone, Copy)]
pub(super) struct Modifiers {
    pub avatar: f64,
    blood: f64,
    blow: f64,
}

impl Modifiers {
    pub fn factor(self, spell: u32) -> f64 {
        match spell {
            23881 | 335096 => self.blood,
            96103 | 85384 | 335098 | 335100 => self.blow,
            _ => 1.,
        }
    }
}

#[derive(Default)]
pub(super) struct Outcome {
    pub rage: f64,
    pub reset: bool,
    pub lightning: Option<(f64, f64)>,
}

impl State<'_> {
    pub fn darkness_at(&self, now: Ms) -> Option<f64> {
        self.rules
            .darkness
            .filter(|_| now < self.darkness.as_ref().unwrap().end)
    }
    pub fn expiry(&self, now: Ms) -> Ms {
        self.darkness
            .as_ref()
            .filter(|d| now < d.end)
            .map_or(Ms::MAX, |d| d.end)
    }
    pub fn attempt_darkness(&mut self, now: Ms) -> Result<bool, Error> {
        let Some(d) = self.darkness.as_mut() else {
            return Ok(false);
        };
        // SimC 18428cd driver 1253327, trigger 1253325 on held item
        // 251883 at ilvl 133. Reapplication refreshes, never stacks.
        if d.timer.attempt(now, 2., 0, true, |p| d.rng.roll(p))? {
            d.procs += 1;
            let until = (now + 10_000).min(120_000);
            d.uptime += until - d.end.max(now);
            d.end = until;
            return Ok(true);
        }
        Ok(false)
    }

    pub fn inputs(&self, now: Ms, slots: &mut [f64]) {
        slots[4] = f64::from(self.rules.deep_wounds);
        slots[6] = f64::from(self.rules.wrath);
        slots[7] = f64::from(now < self.avatar_end);
        slots[8] = self.avatar_end.saturating_sub(now) as f64 / 1000.;
        slots[9] = 0.;
    }
    pub fn buffs(&self, now: Ms) -> Modifiers {
        let r = self.rules;
        // Scent stacks count empowered strikes, not the damage multiple.
        let scent = now < self.scent_end && self.scent > 0;
        Modifiers {
            avatar: if now < self.avatar_end { r.avatar } else { 1. },
            blow: if now < self.drinker_end {
                r.drinker_damage
            } else {
                1.
            },
            blood: (1. + f64::from(scent) * r.scent_damage)
                * if self.burst > 0 && now < self.burst_end {
                    r.burst_damage
                } else {
                    1.
                },
        }
    }
    pub fn record(&mut self, ms: Ms, action: &'static str, rage: f64) {
        if let Some(t) = &mut self.trace {
            t.push(Decision { ms, action, rage });
        }
    }

    #[allow(clippy::too_many_arguments)]
    pub fn resolve(
        &mut self,
        now: Ms,
        rage: f64,
        empowered: bool,
        strike: Option<StrikeFamily>,
        rampage: bool,
        odyn: bool,
        executing: bool,
        blood_crit: Option<bool>,
        crit: f64,
        rng: &mut Stream,
    ) -> Result<Outcome, Error> {
        use StrikeFamily::*;
        let name = match strike {
            Some(Bloodthirst) => {
                if empowered {
                    "bloodbath"
                } else {
                    "bloodthirst"
                }
            }
            Some(RagingBlow) => {
                if empowered {
                    "crushing_blow"
                } else {
                    "raging_blow"
                }
            }
            None if rampage => "rampage",
            None if odyn => "odyns_fury",
            None if executing => "execute",
            _ => return Err(Error::Unsupported),
        };
        self.record(now, name, rage);
        let mut result = Outcome::default();
        let r = self.rules;
        // Every possible trigger is separated by the 750 ms GCD. This
        // exceeds the Scent and Burst internal cooldowns (500/250/100 ms).
        if rampage {
            self.scent = if now < self.scent_end {
                (self.scent + 1).min(r.scent_cap)
            } else {
                1
            };
            self.scent_end = now + r.scent_duration;
        } else if matches!(strike, Some(Bloodthirst)) {
            self.scent = self.scent.saturating_sub(1);
            if blood_crit.unwrap_or_else(|| rng.roll(crit)) {
                self.drinker_end = now + r.drinker_duration;
            }
            if self.burst > 0 && now < self.burst_end {
                self.burst -= 1;
                result.reset = true;
                result.rage = r.burst_rage * if empowered { r.reck_rage } else { 1. };
            }
        } else if matches!(strike, Some(RagingBlow)) || executing {
            let avatar = now < self.avatar_end;
            if rng.roll(r.chance * if avatar { 1. + r.chance_bonus } else { 1. }) {
                result.lightning = Some((
                    r.lightning * if avatar { r.avatar } else { 1. },
                    r.lightning_critical,
                ));
                result.rage = r.lightning_rage;
                if rng.roll(r.burst_chance) {
                    self.burst = r.burst_cap;
                    self.burst_end = now + r.burst_duration;
                }
                if !avatar && rng.roll(r.avatar_chance) {
                    self.avatar_end = now + r.avatar_duration;
                }
            }
        }
        Ok(result)
    }
}

#[test]
fn active_mastery_and_scent_charges_match_impact_modifiers() {
    use crate::fury::thane::Thane;
    let actor = Thane::from_profile(include_str!("../../../../fury-poc/hero.simc")).unwrap();
    let battle = actor.battle(crate::fury::thane::tests::owned()).unwrap();
    assert!((battle.base.mastery - 0.7632793711400924).abs() < 1e-12);
    assert_eq!(battle.rules.lightning_critical, 1.1);
    let mut player = battle.start(301901, 0, false);
    let state = &mut player.hero;
    let mut rng = Stream::new(1, 1);
    let mut cast = |now, rampage: bool| {
        let strike = (!rampage).then_some(StrikeFamily::Bloodthirst);
        state
            .resolve(
                now,
                80.,
                false,
                strike,
                rampage,
                false,
                false,
                Some(true),
                1.,
                &mut rng,
            )
            .unwrap();
        state.buffs(now)
    };
    assert_eq!(cast(0, true).blood, 1.1);
    assert_eq!(cast(1000, true).blood, 1.1);
    assert_eq!(cast(2000, false).blood, 1.1);
    assert_eq!(cast(3000, false).blood, 1.);
    assert_eq!(state.buffs(6999).blow, 1.1);
    assert_eq!(state.buffs(7000).blow, 1.);
}
