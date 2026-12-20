//! DB2 proficiency and slot constraints for Retail. The wire slot order is
//! HEAD through BACK, followed by main and off hand (14 and 15).
use super::{index, Result};
const ARMOR: [usize; 13] = [4, 4, 3, 2, 1, 4, 3, 1, 1, 2, 2, 2, 3];
const WEAPONS: [&[usize]; 13] = [
    &[0, 1, 2, 3, 4, 5, 6, 7, 8, 10, 13, 15, 18],
    &[0, 1, 4, 5, 6, 7, 8],
    &[0, 1, 2, 3, 6, 7, 8, 10, 13, 15, 18],
    &[0, 2, 3, 4, 7, 13, 15, 18],
    &[4, 10, 15, 19],
    &[0, 1, 4, 5, 6, 7, 8],
    &[0, 1, 4, 5, 10, 13, 15],
    &[7, 10, 15, 19],
    &[7, 10, 15, 19],
    &[0, 4, 6, 7, 10, 13],
    &[4, 5, 6, 10, 13, 15],
    &[0, 7, 9, 13],
    &[0, 4, 7, 10, 13, 15],
];
const SPECS: [&[usize]; 13] = [
    &[71, 72, 73],
    &[65, 66, 70],
    &[253, 254, 255],
    &[259, 260, 261],
    &[256, 257, 258],
    &[250, 251, 252],
    &[262, 263, 264],
    &[62, 63, 64],
    &[265, 266, 267],
    &[268, 269, 270],
    &[102, 103, 104, 105],
    &[577, 581, 1480],
    &[1467, 1468, 1473],
];
const SLOTS: [&[usize]; 16] = [
    &[1],
    &[2],
    &[3],
    &[5, 20],
    &[6],
    &[7],
    &[8],
    &[9],
    &[10],
    &[11],
    &[11],
    &[12],
    &[12],
    &[16],
    &[13, 15, 17, 21, 26],
    &[13, 14, 17, 22, 23],
];
const MAIN: usize = 14;
const OFF: usize = 15;
fn two(inv: usize) -> bool {
    matches!(inv, 15 | 17)
}
fn titan(spec: usize, sub: usize) -> bool {
    spec == 72 && matches!(sub, 1 | 5 | 6 | 8 | 10)
}
fn num(x: f64) -> usize {
    index(x).unwrap_or(usize::MAX)
}
fn rejection(class: usize, spec: usize, slot: usize, kind: usize, sub: usize, inv: usize) -> u8 {
    let Some(c) = class.checked_sub(1) else {
        return 1;
    };
    if !SPECS.get(c).is_some_and(|s| s.contains(&spec)) {
        return 1;
    }
    if !SLOTS.get(slot).is_some_and(|s| s.contains(&inv)) {
        return 2;
    }
    let hand = matches!(slot, MAIN | OFF);
    let ranged = matches!(spec, 253 | 254);
    let heavy = matches!(spec, 71 | 70 | 250 | 252 | 255 | 103 | 104);
    let dual = matches!(
        spec,
        72 | 251 | 259 | 260 | 261 | 263 | 268 | 269 | 577 | 581 | 1480
    );
    if kind == 4 {
        if hand && !matches!(inv, 14 | 23) {
            return 3;
        }
        if matches!(inv, 1 | 3 | 5..=10 | 20) && sub != ARMOR[c] {
            return 4;
        }
        if inv == 14 && !matches!(spec, 65 | 66 | 73 | 262 | 264) {
            return 5;
        }
        if inv == 23 && (dual || heavy || ranged || matches!(spec, 66 | 73)) {
            return 6;
        }
        return 0;
    }
    if kind != 2 || !WEAPONS[c].contains(&sub) {
        return 3;
    }
    if !hand {
        return 2;
    }
    if ranged != matches!(sub, 2 | 3 | 18) {
        return 7;
    }
    if heavy && !two(inv) {
        return 8;
    }
    if matches!(spec, 66 | 73 | 259 | 260 | 261 | 263 | 577 | 581 | 1480) && two(inv) {
        return 9;
    }
    if spec == 72 && two(inv) && !titan(spec, sub) {
        return 7;
    }
    if (spec == 259 || (spec == 261 && slot == MAIN)) && sub != 15 {
        return 10;
    }
    if spec == 260 && slot == MAIN && sub == 15 {
        return 7;
    }
    if slot == OFF && (!dual || (two(inv) && !titan(spec, sub))) {
        return 11;
    }
    0
}
pub fn admit(args: &[f64], out: &mut [f64]) -> Result<usize> {
    let out = out.first_mut().ok_or(())?;
    *out = match args {
        &[class, spec, slot, kind, sub, inv] => rejection(
            num(class),
            num(spec),
            num(slot),
            num(kind),
            num(sub),
            num(inv),
        ) as f64,
        &[inv] => u8::from(two(num(inv))) as f64,
        &[spec, sub] => u8::from(titan(num(spec), num(sub))) as f64,
        _ => return Err(()),
    };
    Ok(1)
}
pub fn inventory(slots: &[f64], out: &mut [f64]) -> Result<usize> {
    if out.len() < 29 {
        return Err(());
    }
    for (inv, v) in out[..29].iter_mut().enumerate() {
        *v = if !SLOTS.iter().any(|choices| choices.contains(&inv)) {
            -1.
        } else if slots
            .iter()
            .any(|&slot| SLOTS.get(num(slot)).is_some_and(|s| s.contains(&inv)))
        {
            1.
        } else {
            0.
        };
    }
    Ok(29)
}
