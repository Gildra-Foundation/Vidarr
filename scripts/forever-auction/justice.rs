// Fixed level-60 raid target (no Dwarf family). WoWSims Forever spell
// 15600 has a 3% chance against Dwarves and one third of that otherwise.
// Do not use the legacy +20 AP / 2% description or the compiled paladin row.
use crate::config::ItemProc;

pub const ID: i64 = 11815;
pub const NAME: &str = "Hand of Justice";
pub const POWER: f64 = 12.0;
pub const ICD: f64 = 2.0;

pub fn proc() -> ItemProc {
    ItemProc {
        name: NAME.into(),
        trigger: "melee".into(),
        chance: Some(0.01),
        icd: ICD,
        kind: "extra_attack".into(),
        count: 1,
        ..Default::default()
    }
}
