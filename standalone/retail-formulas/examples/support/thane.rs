//! Full Thane profile with one target and no gear effects.
#[path = "elkardia.rs"]
pub(crate) mod elkardia;
pub use elkardia::control;
use retail_formulas::{
    armor::Armor,
    fury::{
        rotation::{hybrid::Candidate, Grid, Resolution},
        Fury,
    },
};

pub fn selected() -> Vec<(u32, u8)> {
    elkardia::entries(
        true,
        &[
            112281, 119139, 134032, 137004, 137003, 137002, 136451, 136735,
        ],
    )
}

pub fn candidate(build: &Fury) -> Candidate<'_> {
    Candidate {
        build,
        race: elkardia::RACE,
        items: &elkardia::GEAR,
        full_plate: true,
        weapons: [&elkardia::MAIN, &elkardia::OFF],
        target: Armor::RAID_81.into(),
        resolution: Resolution {
            rage: Grid::Exact,
            weapon_bins: 1,
        },
    }
}
