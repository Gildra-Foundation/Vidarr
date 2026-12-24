//! Only the five runes selected in the archived MID2 Marksmanship profile.
//! Self-Mending has no outgoing effect with no incoming damage.
use super::*;
use crate::{mid2::Rune, MID2};

pub(super) const FIRE: u32 = 1286970;
pub(super) const DOT: u32 = 1287663;
pub(super) const ENTRIES: [u32; 5] = [136814, 136817, 136818, 136819, 136822];

// Internal aliases leave room for an independent Masterful Cunning snapshot
// in the low 18 bits of the existing batch event. Auto and Storm lack mastery.
const SOURCES: [u32; 10] = [
    ARCANE,
    STEADY,
    AIMED,
    257045,
    batch::PLAIN_ARCANE,
    explosive::ID,
    batch::PLAIN_KILL,
    KILL,
    volley::DAMAGE,
    chakram::KEY,
];
const FIRST: u32 = 4096;
// Five low bits hold rune stacks. Bit 5 saves Genius Insight at release.
const STRIDE: u32 = 64;
const LIMIT: u32 = FIRST + STRIDE * SOURCES.len() as u32;

pub(super) fn encode(id: u32, stacks: usize, insight: bool) -> u32 {
    if stacks == 0 && !insight {
        return id;
    }
    match SOURCES.iter().position(|&x| x == id) {
        Some(i) => FIRST + STRIDE * i as u32 + 32 * u32::from(insight) + stacks as u32,
        None => id,
    }
}
pub(super) fn source(key: u32) -> u32 {
    if (FIRST..LIMIT).contains(&key) {
        SOURCES[((key - FIRST) / STRIDE) as usize]
    } else {
        key
    }
}
#[derive(Clone)]
pub(super) struct Factors {
    pub crit: u64,
    pub vers: f64,
    pub enchant: Option<crate::enchants::RatingProc>,
    boosts: Box<[f64]>,
}
impl Factors {
    pub fn new(
        ratings: Ratings,
        multipliers: [f64; 4],
        crit: f64,
        vers: f64,
        weapon: Option<u32>,
    ) -> Result<Self, Error> {
        if MID2.cap >= 32 {
            return Err(Error::Unavailable);
        }
        let effect = spell(193468)
            .ok_or(Error::Unavailable)?
            .effects()
            .find(|e| e.effect.index == 2)
            .ok_or(Error::Unavailable)?;
        let enchant = match weapon {
            None => None,
            Some(id) => Some(
                crate::enchants::Pair::prepare([Some(id), None])
                    .map_err(|_| Error::Unsupported)?
                    .mastery
                    .ok_or(Error::Unsupported)?,
            ),
        };
        let mut boosts = Vec::with_capacity(if enchant.is_some() { 64 } else { 32 });
        for extra in std::iter::once(0.).chain(enchant.map(|p| p.rating)) {
            for n in 0..=MID2.cap {
                let mut r = ratings;
                r.mastery += extra + (n as f64 * MID2.mastery).floor();
                let points = r
                    .convert(multipliers)
                    .map_err(|_| Error::InvalidAmount)?
                    .mastery_points;
                let Ok(Value::Number(Op::Mastery, value)) = effect.evaluate(Stats {
                    mastery_points: 8. + points,
                    ..Stats::default()
                }) else {
                    return Err(Error::Unavailable);
                };
                boosts.push(1. + value);
            }
            boosts.resize(boosts.len() + 31 - MID2.cap, 1.);
        }
        let base = boosts[0];
        for v in &mut boosts {
            *v /= base;
        }
        Ok(Self {
            crit: crit.to_bits(),
            vers,
            enchant,
            boosts: boosts.into_boxed_slice(),
        })
    }
    pub fn factor(&self, id: u32) -> f64 {
        let key = id & ((1 << 18) - 1);
        if (FIRST..LIMIT).contains(&key) {
            self.boosts[(key % STRIDE) as usize]
        } else {
            1.
        }
    }
}
pub(super) struct State {
    pub clock: Rune,
    attempt: Option<bool>,
    pub weapon_attempt: bool,
}
impl State {
    pub fn new(seed: u64, trial: u64) -> Self {
        Self {
            clock: Rune::new(seed, trial),
            attempt: None,
            weapon_attempt: false,
        }
    }
    pub fn offer(&mut self, enemy: bool) {
        self.weapon_attempt = true;
        self.attempt.get_or_insert(enemy);
    }
    // Periodic damage rolls Omnium. Venomcursed only sees the aura
    // application and any action caused by a successful rune proc.
    pub fn periodic(&mut self) {
        self.attempt.get_or_insert(true);
    }
    pub fn next_event(&self) -> Option<Ms> {
        let t = self.clock.next();
        (t != Ms::MAX).then_some(t)
    }
}
impl Marks<'_> {
    pub fn rune_counts(&self) -> (u32, u32) {
        self.runes
            .as_ref()
            .map_or((0, 0), |r| (r.clock.grants(), r.clock.hits))
    }
    pub(super) fn rune_event<S: Sink>(
        &mut self,
        tick: bool,
        now: Ms,
        target: Unit,
        out: &mut Output<'_, S>,
    ) -> Result<bool, Error> {
        let Some(r) = &mut self.runes else {
            return Ok(false);
        };
        let factor = if self.plan.batch {
            1.
        } else {
            self.plan.runes.as_ref().ok_or(Error::Unavailable)?.vers
        };
        let mut emit = |spell, amount| {
            out.emit(Event {
                source: self.source,
                target,
                kind: Kind::Damage,
                spell,
                amount,
            })
        };
        if tick {
            emit(DOT, MID2.tick * factor)?;
        }
        let mut eligible = std::mem::take(&mut r.weapon_attempt);
        if let Some(enemy) = r.attempt.take() {
            if r.clock.attempt(now, enemy)? {
                emit(FIRE, MID2.fire * factor)?;
                eligible = true;
            }
        }
        Ok(eligible)
    }
}

#[test]
fn insight_and_rune_stacks_survive_launch_and_impact_flags() {
    let ratings = Ratings::secondary([1083., 349., 1484., 123.]);
    let read = |id| Factors::new(ratings, [1.; 4], 0.38, 1.02, id);
    let plain = read(None).unwrap();
    let low = read(Some(8040)).unwrap();
    let high = read(Some(8041)).unwrap();
    assert!(read(Some(7983)).is_err());
    for stacks in 0..=MID2.cap {
        for id in SOURCES {
            let base = encode(id, stacks, false);
            let tagged = encode(id, stacks, true) | finish::LAUNCH | (1 << 31);
            assert_eq!(finish::base(tagged), id);
            assert_eq!(plain.factor(base), high.factor(base));
            assert!(high.factor(tagged) > low.factor(tagged));
            assert!(low.factor(tagged) > plain.factor(base));
        }
    }
    assert_eq!(high.factor(encode(75, 10, true)), 1.);
    assert_eq!(high.factor(encode(storm::KEY, 10, true)), 1.);
}
