use super::*;
use crate::{
    armor::Armor,
    fury::rotation::hybrid::{Candidate, Horizon, Pull, SlayerTiming},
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
fn neutral_talents_preserve_the_key_only_when_their_guards_hold() {
    let plain = key(&[]);
    for id in [
        112188, 112263, 117392, 123408, 117410, 112183, 112198, 118850,
    ] {
        assert!(plain == key(&[id]), "{id}");
    }
    assert!(key(&[112182]) == key(&[112182, 114644]));
    assert!(plain != key(&[114644]));
    for id in [112198, 118850] {
        assert!(key(&[112284, 117417]) != key(&[112284, 117417, id]));
    }
    for id in [112271, 112224, 136453, 137487] {
        assert!(plain != key(&[id]), "{id}");
    }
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

#[test]
fn variable_slayer_reuse_is_bit_exact_across_clocks_and_workers() {
    let plain = build(&[112182, 112224]);
    let guarded = build(&[
        112182, 112224, 114644, 112188, 117392, 112263, 112198, 118850,
    ]);
    let mut models = Horizon::prepare_slayer_variable_pull(
        &[candidate(&plain), candidate(&plain), candidate(&guarded)],
        Pull::default(),
        1,
    )
    .unwrap();
    for m in &mut models[1..] {
        m.set_slayer_timing(SlayerTiming::M70).unwrap();
    }
    let run = |batch: &[Horizon], workers| {
        Horizon::compare(batch, 37_000_000, 419, 32, workers)
            .unwrap()
            .0
    };
    let solo: Vec<_> = models
        .iter()
        .map(|m| run(std::slice::from_ref(m), 1)[0])
        .collect();
    assert_ne!(solo[0], solo[1]);
    assert_eq!(solo[1], solo[2]);
    assert_eq!(run(&models, 3), solo);
    models.reverse();
    assert_eq!(run(&models, 1), [solo[2], solo[1], solo[0]]);
}
