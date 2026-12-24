//! Static contributions after spec-specific hybrid stat resolution.
//! Class effects, set activations, weapon legality and procs remain separate.
use crate::{ratings::Ratings, Error, STOCK};
#[derive(Debug)]
pub struct Weapon {
    pub min: f64,
    pub max: f64,
    pub speed: f64,
    pub dps: f64,
}

#[derive(Debug)]
pub struct Item {
    pub spec: u16,
    pub slot: usize,
    pub id: u32,
    pub level: u16,
    pub class: u8,
    pub subclass: u8,
    pub set: u32,
    pub effects: bool,
    pub unique: bool,
    pub tuning_known: bool,
    pub weapon: Option<Weapon>,
    pub encoded: &'static str,
    pub(crate) stats: [i32; 46],
}

pub struct Profile {
    pub name: &'static str,
    pub spec: u16,
    pub items: &'static [Item],
}

pub fn profile(name: &str) -> Option<&'static Profile> {
    STOCK
        .binary_search_by_key(&name, |p| p.name)
        .ok()
        .map(|i| &STOCK[i])
}

#[derive(Debug, Clone)]
pub struct Gear {
    slots: [Option<&'static Item>; 16],
    totals: [i32; 46],
}

impl Profile {
    pub fn gear(&self) -> Result<Gear, Error> {
        let mut gear = Gear {
            slots: [None; 16],
            totals: [0; 46],
        };
        for (i, item) in self.items.iter().enumerate() {
            if i >= 16 || item.slot != i || item.spec != self.spec || !item.tuning_known {
                return Err(Error::Entry);
            }
            gear.slots[i] = Some(item);
            for (dst, v) in gear.totals.iter_mut().zip(item.stats) {
                *dst = dst.checked_add(v).ok_or(Error::Overflow)?;
            }
        }
        if self.items.len() < 15 {
            return Err(Error::Entry);
        }
        Ok(gear)
    }
}

impl Gear {
    pub fn items(&self) -> impl Iterator<Item = &'static Item> + '_ {
        self.slots.iter().flatten().copied()
    }
    pub fn totals(&self) -> &[i32; 46] {
        &self.totals
    }
    pub fn ratings(&self) -> Ratings {
        let v = |i: usize| f64::from(self.totals[i]);
        Ratings {
            crit: v(27),
            haste: v(28),
            mastery: v(29),
            versatility: v(30),
            leech: v(31),
            speed: v(32),
            avoidance: v(33),
        }
    }
    /// Same-slot deltas only. Does not approve a combination for combat.
    pub fn replaced(&self, item: &'static Item) -> Result<Self, Error> {
        let old = self
            .slots
            .get(item.slot)
            .copied()
            .flatten()
            .ok_or(Error::Entry)?;
        if old.spec != item.spec
            || !item.tuning_known
            || self
                .items()
                .any(|x| x.slot != item.slot && x.id == item.id && (x.unique || item.unique))
        {
            return Err(Error::Entry);
        }
        let mut next = self.clone();
        next.slots[item.slot] = Some(item);
        for ((dst, x), y) in next.totals.iter_mut().zip(old.stats).zip(item.stats) {
            *dst = dst
                .checked_sub(x)
                .and_then(|v| v.checked_add(y))
                .ok_or(Error::Overflow)?;
        }
        Ok(next)
    }
}
