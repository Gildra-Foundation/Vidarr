//! Level-90 effect primitives. Activation, event timing and stacking belong to the caller.
pub mod apl;
pub mod armor;
pub mod caster;
pub mod expression;
pub mod hybrid;
pub mod loadout;
pub mod maghar;
pub mod markov;
pub mod market_allocations;
pub mod market_events;
pub mod market_gear;
pub mod market_level;
pub mod market_rank;
pub mod market_set;
pub mod market_stats;
pub mod market_weapon;
pub mod raid;
pub mod ratings;
pub mod roster;
pub mod selection;
pub mod sockets;
pub mod stock;
pub mod tier;
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Op {
    Mastery,
    Trigger,
    ProcLink,
    Resource,
    HealthFraction,
    ResourceFraction,
    WeaponFraction,
    Damage,
    Heal,
    DamageTick,
    HealTick,
    Absorb,
    Multiplier,
    Flat,
    CritChance,
    Leech,
    Fraction,
    Seconds,
    Unresolved,
}
pub struct Effect {
    pub delay_ms: u32,
    pub passive_scale: f64,
    pub index: u16,
    pub id: u32,
    pub op: Op,
    pub title: &'static str,
    pub value: f64,
    pub ap: f64,
    pub sp: f64,
    pub period: f64,
    pub resource: &'static str,
    pub divisor: f64,
    pub trigger: u32,
    pub targets: &'static [u32],
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Lifetime {
    Infinite,
    Finite(u64),
}
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Charges {
    pub count: u16,
    pub recharge_ms: u64,
}
/// Unmodified Live timings. Missing, zero and infinite are distinct.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Timing {
    pub cast_ms: Option<u64>,
    pub duration: Option<Lifetime>,
    pub cooldown_ms: Option<u64>,
    pub category_ms: Option<u64>,
    pub internal_ms: Option<u64>,
    pub gcd_ms: Option<u64>,
    pub charges: Option<Charges>,
}
/// Raw costs before conditional modifiers. Complex includes alternatives and gains.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum Cost {
    Absent,
    Complex,
    Fixed {
        kind: u16,
        resource: &'static str,
        amount: f64,
    },
    Range {
        kind: u16,
        resource: &'static str,
        minimum: f64,
        maximum: f64,
    },
    BaseManaFraction(f64),
}
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct ProcRate {
    pub base: f64,
    pub haste: bool,
    /// Additional modifiers must be bound for the selected equipment or talents.
    pub modifiers: &'static str,
}

pub struct Spell {
    pub yards_per_second: Option<f64>,
    pub real_ppm: Option<ProcRate>,
    pub max_stacks: Option<u16>,
    /// Unmodified DBC field. Some passive triggers use 101 percent.
    pub proc_percent: Option<u16>,
    pub cost: Cost,
    pub timing: Timing,
    pub id: u32,
    pub name: &'static str,
    pub effects: &'static [Effect],
}
pub struct Talent {
    pub tree: u8,
    pub entry: u32,
    pub choice: bool,
    pub tiered: bool,
    pub node: u32,
    pub spell: u32,
    pub name: &'static str,
    pub specs: &'static [u16],
    pub granted: &'static [u16],
    pub hero: u16,
    pub ranks: u8,
    pub overrides: &'static [(u16, &'static [f64])],
}
pub struct Spec {
    pub class: u8,
    pub nodes: &'static [&'static [u32]],
    pub id: u16,
    pub name: &'static str,
    pub mastery: u32,
    pub book: &'static [u32],
    pub heroes: &'static [u16],
    pub grants: &'static [(u16, u32)],
}
include!(concat!(env!("OUT_DIR"), "/tables.rs"));
pub fn spell(id: u32) -> Option<&'static Spell> {
    SPELLS
        .binary_search_by_key(&id, |x| x.id)
        .ok()
        .map(|i| &SPELLS[i])
}
pub fn spec(id: u16) -> Option<&'static Spec> {
    SPECS.iter().find(|x| x.id == id)
}
#[derive(Clone, Copy, Default)]
pub struct Stats {
    pub effective_ap: f64,
    pub spell_power: f64,
    pub mastery_points: f64,
}
#[derive(Debug, PartialEq)]
pub enum Value {
    Number(Op, f64),
    Link(Op, u32),
    Unresolved(f64),
}
#[derive(Debug, PartialEq)]
pub enum Error {
    Spec,
    Entry,
    Rank,
    Choice,
    Hero,
    Stats,
    Overflow,
}
#[derive(Clone, Copy)]
pub struct Bound {
    pub effect: &'static Effect,
    base: f64,
}
impl Spell {
    pub fn effects(&'static self) -> impl Iterator<Item = Bound> {
        self.effects.iter().map(|effect| Bound {
            effect,
            base: effect.value,
        })
    }
}
impl Bound {
    pub fn raw(&self) -> f64 {
        self.base
    }
    pub fn evaluate(&self, s: Stats) -> Result<Value, Error> {
        use Op::*;
        if [s.effective_ap, s.spell_power, s.mastery_points]
            .iter()
            .any(|v| !v.is_finite() || *v < 0.)
        {
            return Err(Error::Stats);
        }
        let e = self.effect;
        let v = match e.op {
            Trigger | ProcLink => return Ok(Value::Link(e.op, e.trigger)),
            Unresolved => return Ok(Value::Unresolved(self.base)),
            Damage | DamageTick | Heal | HealTick | Absorb => {
                self.base + e.ap * s.effective_ap + e.sp * s.spell_power
            }
            // Only the mastery-dependent contribution, before class-specific rules.
            Mastery => e.sp * s.mastery_points / 100.,
            Resource => self.base / e.divisor,
            Multiplier => 1. + self.base * e.passive_scale / 100.,
            Seconds => self.base / 1000.,
            Fraction | HealthFraction | ResourceFraction | CritChance | Leech => self.base / 100.,
            Flat | WeaponFraction => self.base,
        };
        if v.is_finite() {
            Ok(Value::Number(e.op, v))
        } else {
            Err(Error::Overflow)
        }
    }
    /// Additive crit probability for explicit spell targets, after rank scaling.
    pub fn critical_chance_delta(&self, target: u32) -> Option<f64> {
        let e = self.effect;
        (e.op == Op::Flat
            && e.title.ends_with("Spell Critical Chance (7)")
            && e.targets.contains(&target))
        .then(|| self.base / 100.)
    }
    /// Bonus damage only. A 20% modifier turns a 2x critical into 2.2x.
    pub fn critical_bonus_factor(&self, target: u32) -> Option<f64> {
        let e = self.effect;
        (e.op == Op::Multiplier
            && e.title.ends_with("Spell Critical Bonus Multiplier (15)")
            && e.targets.contains(&target))
        .then(|| 1. + self.base * e.passive_scale / 100.)
    }
    /// For a confirmed active aura with explicit spell targets. Labels require other rules.
    pub fn amount_factor(&self, target: &Spell, periodic: bool) -> Option<f64> {
        let e = self.effect;
        let suffix = if periodic {
            "Spell Periodic Amount (22)"
        } else {
            "Spell Direct Amount (0)"
        };
        (e.op == Op::Multiplier && e.title.ends_with(suffix) && e.targets.contains(&target.id))
            .then(|| 1. + self.base * e.passive_scale / 100.)
    }
}
pub struct Selected {
    talent: &'static Talent,
    rank: u8,
}
impl Selected {
    pub fn rank(&self) -> u8 {
        self.rank
    }
    pub fn talent(&self) -> &'static Talent {
        self.talent
    }
    pub fn effects(&self) -> impl Iterator<Item = Bound> + '_ {
        let t = self.talent;
        spell(t.spell)
            .into_iter()
            .flat_map(Spell::effects)
            .map(move |mut bound| {
                if let Some((_, values)) =
                    t.overrides.iter().find(|(i, _)| *i == bound.effect.index)
                {
                    bound.base = values[self.rank as usize - 1];
                }
                bound
            })
    }
}
/// Tree selectors are metadata and have no spell effects.
pub fn talent(entry: u32) -> Option<&'static Talent> {
    [TALENTS, SELECTORS].into_iter().find_map(|table| {
        table
            .binary_search_by_key(&entry, |x| x.entry)
            .ok()
            .map(|i| &table[i])
    })
}
/// Check local constraints only. Paths and point budgets are not validated.
pub fn select(id: u16, entries: &[(u32, u8)]) -> Result<Vec<Selected>, Error> {
    let spec = spec(id).ok_or(Error::Spec)?;
    let mut result: Vec<Selected> = vec![];
    let mut hero = None;
    for &(entry, rank) in entries {
        let t = talent(entry).ok_or(Error::Entry)?;
        if !t.specs.contains(&id) {
            return Err(Error::Spec);
        }
        if rank == 0 || rank > t.ranks {
            return Err(Error::Rank);
        }
        if result
            .iter()
            .any(|x| x.talent.entry == entry || (t.choice && x.talent.node == t.node))
        {
            return Err(Error::Choice);
        }
        if t.hero != 0 {
            if !spec.heroes.contains(&t.hero) || hero.is_some() && hero != Some(t.hero) {
                return Err(Error::Hero);
            }
            hero = Some(t.hero);
        }
        result.push(Selected { talent: t, rank });
    }
    Ok(result)
}

/// Resolve eligible starter nodes once per profile. Hero grants are active
/// only in the selected tree. This does not validate paths or point budgets.
pub fn select_build(id: u16, entries: &[(u32, u8)]) -> Result<Vec<Selected>, Error> {
    let spec = spec(id).ok_or(Error::Spec)?;
    let selected = select(id, entries)?;
    let hero = selected.iter().map(|s| s.talent().hero).find(|&h| h != 0);
    let mut expanded = entries.to_vec();
    for &(tree, entry) in spec.grants {
        if (tree == 0 || Some(tree) == hero) && !entries.iter().any(|&(e, _)| e == entry) {
            expanded.push((entry, 1));
        }
    }
    if expanded.len() == entries.len() {
        Ok(selected)
    } else {
        select(id, &expanded)
    }
}

#[test]
fn hero_starter_is_granted_once_and_only_in_its_tree() {
    for entries in [vec![(117417, 1)], vec![(117417, 1), (117411, 1)]] {
        let selected = select_build(72, &entries).unwrap();
        assert_eq!(selected.len(), 4);
        for id in [117417, 117411, 112182, 114644] {
            assert!(selected.iter().any(|s| s.talent().entry == id));
        }
    }
    assert!(select_build(72, &[(112284, 1)])
        .unwrap()
        .iter()
        .all(|s| s.talent().hero == 0));
}

#[test]
fn starter_index_agrees_with_eligible_rows_in_all_specs() {
    let mut pairs = 0;
    for s in SPECS {
        for &hero in s.heroes {
            let starter = TALENTS
                .iter()
                .find(|t| t.hero == hero && t.specs.contains(&s.id))
                .unwrap();
            let nodes = select_build(s.id, &[(starter.entry, 1)]).unwrap();
            for t in TALENTS {
                let expected = t.entry == starter.entry
                    || (t.granted.contains(&s.id)
                        && t.specs.contains(&s.id)
                        && (t.hero == 0 || t.hero == hero));
                assert_eq!(
                    nodes.iter().filter(|n| n.talent().entry == t.entry).count(),
                    usize::from(expected)
                );
            }
            pairs += 1;
        }
    }
    assert_eq!(pairs, 80);
}

pub mod critical;
pub mod enchants;
pub mod fury;
pub mod mid2;
/// Milliseconds in the static spell and equipment tables.
pub type Ms = u64;
pub mod trinkets;
pub mod zuljan;

/// Compile one modifier for a group only if every attack has the same value.
/// Reject absent effects and changed targeting instead of borrowing the first hit.
pub(crate) fn shared_modifier<T: PartialEq>(
    ids: &[u32],
    modifier: impl Fn(&'static Spell) -> Option<T>,
) -> Result<T, Error> {
    let mut values = ids.iter().map(|&id| spell(id).and_then(&modifier));
    let first = values.next().flatten().ok_or(Error::Entry)?;
    if values.all(|v| v.as_ref() == Some(&first)) {
        Ok(first)
    } else {
        Err(Error::Entry)
    }
}

#[test]
fn shared_modifiers_require_consistent_coverage() {
    let ids = [96103, 85384, 335098, 335100];
    let crit = |s: &Spell| {
        spell(383297)
            .unwrap()
            .effects()
            .find_map(|e| e.critical_chance_delta(s.id))
    };
    assert_eq!(shared_modifier(&ids, crit), Ok(0.05));
    assert!(shared_modifier(&[96103, 23881], crit).is_err());
    assert!(shared_modifier(&ids, |s| Some(s.id)).is_err());
    assert!(shared_modifier(&[], crit).is_err());
}
