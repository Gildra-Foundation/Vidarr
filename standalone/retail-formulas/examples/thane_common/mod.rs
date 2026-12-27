use retail_formulas::fury::thane::{Equipment, Hand};
pub fn equipment(mut fields: std::str::SplitWhitespace<'_>) -> Equipment {
    let gear = Equipment {
        strength: fields.next().unwrap().parse().unwrap(),
        armor: fields.next().unwrap().parse().unwrap(),
        full_plate: fields.next().unwrap().parse().unwrap(),
        ratings: std::array::from_fn(|_| fields.next().unwrap().parse().unwrap()),
        hands: std::array::from_fn(|_| Hand {
            min: fields.next().unwrap().parse().unwrap(),
            max: fields.next().unwrap().parse().unwrap(),
            dps: fields.next().unwrap().parse().unwrap(),
            speed_ms: fields.next().unwrap().parse().unwrap(),
        }),
    };
    assert!(fields.next().is_none());
    gear
}
