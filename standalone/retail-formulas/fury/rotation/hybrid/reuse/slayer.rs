use super::*;
use crate::{
    armor::Armor,
    fury::rotation::hybrid::{Candidate, SlayerTiming},
};

const WEAPON: Weapon = Weapon {
    min: 300.,
    max: 420.,
    speed: 3.6,
    dps: 100.,
};

fn build(extra: &[u32]) -> Fury {
    let entries: Vec<_> = [112261, 112265, 112277, 117411]
        .iter()
        .chain(extra)
        .map(|&id| (id, 1))
        .collect();
    Fury::new(&entries).unwrap()
}

fn candidate(build: &Fury) -> Candidate<'_> {
    Candidate {
        build,
        race: "pandaren",
        items: &[],
        full_plate: false,
        weapons: [&WEAPON; 2],
        target: Armor::RAID_90.into(),
        resolution: Resolution {
            rage: Grid::Exact,
            weapon_bins: 1,
        },
    }
}

fn key(ids: &[u32]) -> Key {
    let b = build(ids);
    let c = candidate(&b);
    Key::new(
        &b,
        c.race,
        c.items,
        c.full_plate,
        c.weapons,
        c.target,
        c.resolution,
        false,
    )
    .unwrap()
    .slayer()
}

#[test]
fn later_clocks_can_share_without_changing_the_first_representative() {
    let mut groups = Representatives::default();
    let keys = [key(&[]), key(&[117383]), key(&[112224]), key(&[137472])];
    let a = SlayerTiming::default();
    let b = SlayerTiming::M70;
    let mut clocks = Vec::new();
    for (k, timing, expected) in [
        (0, a, None),
        (1, b, None),
        (2, b, None),
        (3, b, Some(1)),
        (1, a, Some(0)),
    ] {
        let matched = groups.find_or_insert(&keys[k], clocks.len(), |j| {
            (clocks[j] == timing).then_some(1.)
        });
        assert_eq!(matched.map(|(i, _)| i), expected);
        if matched.is_none() {
            clocks.push(timing);
        }
    }
    assert_eq!(clocks.len(), 3);
}
