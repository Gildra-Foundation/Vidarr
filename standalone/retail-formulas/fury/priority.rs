//! Stateless choice inside one of the four Fury hero lists in apl.tsv.
//! The caller supplies the branch, buff state and legal actions. This does
//! not evaluate precombat, the outer list, racial abilities or items.
use crate::{apl::Policy, expression::Error};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Branch {
    Slayer,
    Thane,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum Action {
    Avatar,
    Bladestorm,
    Bloodbath,
    Bloodthirst,
    CrushingBlow,
    Execute,
    OdynsFury,
    RagingBlow,
    Rampage,
    Recklessness,
    StormBolt,
    ThunderBlast,
    ThunderClap,
    Whirlwind,
}

impl Action {
    fn bind(name: &str, options: &[(&str, &str)]) -> Option<Self> {
        // Policy has already compiled the "if" guard. Never ignore a new option.
        if !options.is_empty() {
            return None;
        }
        Some(match name {
            "avatar" => Self::Avatar,
            "bladestorm" => Self::Bladestorm,
            "bloodbath" => Self::Bloodbath,
            "bloodthirst" => Self::Bloodthirst,
            "crushing_blow" => Self::CrushingBlow,
            "execute" => Self::Execute,
            "odyns_fury" => Self::OdynsFury,
            "raging_blow" => Self::RagingBlow,
            "rampage" => Self::Rampage,
            "recklessness" => Self::Recklessness,
            "storm_bolt" => Self::StormBolt,
            "thunder_blast" => Self::ThunderBlast,
            "thunder_clap" => Self::ThunderClap,
            "whirlwind" => Self::Whirlwind,
            _ => return None,
        })
    }
}

/// All durations are in seconds. A positive remainder means the buff is up.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Conditions {
    pub rage: f64,
    pub gcd: f64,
    pub enrage_remains: f64,
    pub target_time_to_die: f64,
    pub active_enemies: u16,
    pub recklessness: bool,
    pub hack_and_slash: bool,
    pub sudden_death: bool,
    pub bladestorm: bool,
    /// Cooldown readiness, independent of whether the cast itself is legal.
    pub bladestorm_ready: bool,
    pub avatar_remains: f64,
    pub thunder_blast_remains: f64,
    pub thunder_blast_stacks: u8,
    pub whirlwind_stacks: u8,
    pub fury_mid2_4pc_crit_stacks: u8,
    pub deep_wounds: bool,
    pub improved_whirlwind: bool,
    pub wrath_and_fury: bool,
}

impl Default for Conditions {
    fn default() -> Self {
        Self {
            rage: 0.,
            gcd: 1.5,
            enrage_remains: 0.,
            target_time_to_die: f64::MAX,
            active_enemies: 1,
            recklessness: false,
            hack_and_slash: false,
            sudden_death: false,
            bladestorm: false,
            bladestorm_ready: false,
            avatar_remains: 0.,
            thunder_blast_remains: 0.,
            thunder_blast_stacks: 0,
            whirlwind_stacks: 0,
            fury_mid2_4pc_crit_stacks: 0,
            deep_wounds: false,
            improved_whirlwind: false,
            wrath_and_fury: false,
        }
    }
}

impl Conditions {
    // One layout for compile-time name binding and runtime stack values.
    #[inline]
    fn operands<T>(self, slot: impl Fn(&'static str, f64) -> T) -> [T; 20] {
        let flag = |x: bool| if x { 1. } else { 0. };
        [
            slot("rage", self.rage),
            slot("gcd", self.gcd),
            slot("active_enemies", self.active_enemies.into()),
            slot("target.time_to_die", self.target_time_to_die),
            slot("buff.enrage.remains", self.enrage_remains),
            slot("buff.enrage.up", flag(self.enrage_remains > 0.)),
            slot("buff.recklessness.up", flag(self.recklessness)),
            slot("buff.hack_and_slash.up", flag(self.hack_and_slash)),
            slot("buff.sudden_death.up", flag(self.sudden_death)),
            slot("buff.bladestorm.up", flag(self.bladestorm)),
            slot("cooldown.bladestorm.ready", flag(self.bladestorm_ready)),
            slot("buff.avatar.remains", self.avatar_remains),
            slot("buff.avatar.up", flag(self.avatar_remains > 0.)),
            slot("buff.thunder_blast.remains", self.thunder_blast_remains),
            slot("buff.thunder_blast.stack", self.thunder_blast_stacks.into()),
            slot("buff.whirlwind.stack", self.whirlwind_stacks.into()),
            slot(
                "buff.fury_mid2_4pc_crit.stack",
                self.fury_mid2_4pc_crit_stacks.into(),
            ),
            slot("talent.deep_wounds", flag(self.deep_wounds)),
            slot("talent.improved_whirlwind", flag(self.improved_whirlwind)),
            slot("talent.wrath_and_fury", flag(self.wrath_and_fury)),
        ]
    }
}

#[derive(Debug)]
pub struct Priority {
    single: Policy<Action>,
    multiple: Policy<Action>,
}

impl Priority {
    // The branch and embedded APL determine all instructions. Combat
    // state, profile and readiness live entirely in choose()'s arguments.
    pub(super) fn shared(branch: Branch) -> Result<&'static Self, Error> {
        use std::sync::OnceLock;
        static SLAYER: OnceLock<Result<Priority, Error>> = OnceLock::new();
        static THANE: OnceLock<Result<Priority, Error>> = OnceLock::new();
        let cache = match branch {
            Branch::Slayer => &SLAYER,
            Branch::Thane => &THANE,
        };
        cache
            .get_or_init(|| Self::prepare(branch))
            .as_ref()
            .map_err(Clone::clone)
    }

    /// Resolve all symbols once, including the multiple-target branch.
    pub fn prepare(branch: Branch) -> Result<Self, Error> {
        let (single, multiple) = match branch {
            Branch::Slayer => ("slayer", "slayer_aoe"),
            Branch::Thane => ("thane", "thane_aoe"),
        };
        let names = Conditions::default().operands(|name, _| name);
        let compile = |root| {
            Policy::prepare(
                72,
                root,
                |_, key| names.iter().position(|&s| s == key),
                Action::bind,
            )
        };
        Ok(Self {
            single: compile(single)?,
            multiple: compile(multiple)?,
        })
    }

    /// The readiness predicate may be queried repeatedly for one spell.
    /// It must not consume resources, charges or procs.
    pub fn choose(
        &self,
        conditions: Conditions,
        ready: impl FnMut(Action) -> bool,
    ) -> Result<Option<Action>, Error> {
        let mut slots = conditions.operands(|_, value| value);
        if conditions.gcd <= 0.
            || conditions.active_enemies == 0
            || slots.iter().any(|x| !x.is_finite() || *x < 0.)
        {
            return Err(Error::InvalidValue);
        }
        let list = if conditions.active_enemies == 1 {
            &self.single
        } else {
            &self.multiple
        };
        list.choose(&mut slots, ready)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ptr;

    #[test]
    fn simultaneous_requests_share_only_the_compiled_list() {
        let lists = std::thread::scope(|s| {
            let workers = [Branch::Thane, Branch::Slayer, Branch::Thane, Branch::Slayer]
                .map(|branch| s.spawn(move || Priority::shared(branch).unwrap()));
            workers.map(|w| w.join().unwrap())
        });
        assert!(ptr::eq(lists[0], lists[2]));
        assert!(ptr::eq(lists[1], lists[3]));
        assert!(!ptr::eq(lists[0], lists[1]));
        let empty = Conditions::default();
        for list in lists {
            assert_eq!(list.choose(empty, |_| false).unwrap(), None);
            assert_eq!(
                list.choose(empty, |a| a == Action::Bloodthirst).unwrap(),
                Some(Action::Bloodthirst)
            );
            assert_eq!(list.choose(empty, |_| false).unwrap(), None);
        }
    }
}
