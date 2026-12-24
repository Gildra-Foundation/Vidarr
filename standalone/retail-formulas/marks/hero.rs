//! Sentinel talents with deterministic adjustments to the base rotation.
use super::*;

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq, PartialOrd, Ord)]
pub(super) struct Hero {
    pub stars: bool,
    pub moon: bool,
    pub storm: bool,
    pub armaments: bool,
    pub stalk: bool,
    pub chakram: bool,
    pub radiant: bool,
    lunar: bool,
    talons: bool,
    pulse: bool,
    accuracy: bool,
}

#[derive(Default)]
pub(super) struct Effects {
    pub lunar: f64,
    pub talons: f64,
    pub focus: f64,
    pub gain: f64,
    pub steady: f64,
    pub arcane: f64,
    pub kill: f64,
    pub duration: Ms,
    pub chakram_extension: Ms,
}

impl Hero {
    pub fn take(entries: &mut Vec<(u32, u8)>) -> Self {
        let mut h = Self::default();
        entries.retain(|&(id, rank)| {
            match (id, rank) {
                (117555, 1) => h.stars = true,
                (117578, 1) => h.armaments = true,
                (117575, 1) => h.storm = true,
                (117570, 1) => h.moon = true,
                (117562, 1) => h.lunar = true,
                (117567, 1) => h.talons = true,
                (117568, 1) => h.pulse = true,
                (117587, 1) => h.accuracy = true,
                (136521, 1) => h.stalk = true,
                (136065, 1) => h.chakram = true,
                (136063, 1) => h.radiant = true,
                (117577 | 117586, 1) => {}
                _ => return true,
            }
            false
        });
        h
    }
    pub fn effects(self) -> Result<Effects, Error> {
        let mut f = Effects {
            steady: 1.,
            ..Default::default()
        };
        let get = |id, idx| {
            spell(id)
                .ok_or(Error::Unavailable)?
                .effects()
                .find(|e| e.effect.index == idx)
                .ok_or(Error::Unavailable)
        };
        let flat = |id, idx, target| {
            let e = get(id, idx)?;
            if e.effect.op != Op::Flat || !e.effect.targets.contains(&target) {
                return Err(Error::Unavailable);
            }
            Ok(e.raw())
        };
        if self.lunar {
            f.lunar = get(1253852, 1)?.raw() / 100.;
        }
        if self.talons {
            f.talons = flat(1253846, 1, 1253601)? / 100.;
            if flat(1253846, 1, 1301098)? / 100. != f.talons {
                return Err(Error::Unavailable);
            }
        }
        if self.pulse {
            f.focus = get(450379, 2)?.raw();
            // The label modifier targets Steady Shot's energize (77443).
            f.gain = get(450379, 3)?.raw();
            f.steady = get(450379, 4)?
                .amount_factor(spell(STEADY).ok_or(Error::Unavailable)?, false)
                .ok_or(Error::Unavailable)?;
        }
        if self.accuracy {
            f.arcane = flat(1253830, 1, 260242)? / 100.;
            f.kill = flat(1253830, 5, 260242)? / 100.;
            let ms = flat(1253830, 3, 288613)?;
            if ms < 0. || ms.fract() != 0. {
                return Err(Error::Duration);
            }
            f.duration = ms as Ms;
            // Aura 219 uses label 6394 on 1264946 instead of a target list.
            let effect = get(1253830, 6)?;
            if effect.effect.id != 1276520 || effect.effect.op != Op::Flat {
                return Err(Error::Unavailable);
            }
            let extra = effect.raw();
            if extra < 0. || extra.fract() != 0. {
                return Err(Error::Duration);
            }
            f.chakram_extension = extra as Ms;
        }
        Ok(f)
    }
}

#[test]
fn live_sentinel_hero_adjustments() {
    let mut entries = vec![
        (117562, 1),
        (117567, 1),
        (117568, 1),
        (117587, 1),
        (136521, 1),
        (136065, 2),
    ];
    let f = Hero::take(&mut entries).effects().unwrap();
    assert_eq!(entries, [(136065, 2)]);
    assert_eq!((f.focus, f.gain, f.steady), (25., 5., 1.20));
    assert_eq!((f.lunar, f.talons), (0.10, 0.15));
    assert_eq!(f.chakram_extension, 2000);
    assert_eq!((f.arcane, f.kill, f.duration), (0.10, 0.10, 2000));
}
