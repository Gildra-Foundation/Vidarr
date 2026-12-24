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

// slot, item, inventory, subclass, unique, category, limit, locked.
// Validate the final state, not intermediate swaps: replacing both copies
// of a unique ring is legal even when each individual change would fail.
const WIDTH: usize = 8;
fn invalid(rows: &[&[f64]], spec: usize) -> u8 {
    let (mut main, mut off) = (None, None);
    for (i, &item) in rows.iter().enumerate() {
        if rows[..i].iter().any(|row| row[0] == item[0]) {
            return 1;
        }
        match num(item[0]) {
            MAIN => main = Some(item),
            OFF => off = Some(item),
            _ => (),
        }
    }
    for &item in rows {
        if item[4] != 0. && rows.iter().filter(|row| row[1] == item[1]).nth(1).is_some() {
            return 2;
        }
        if item[5] != 0. && rows.iter().filter(|row| row[5] == item[5]).count() as f64 > item[6] {
            return 2;
        }
    }
    if let Some(off) = off {
        if two(num(off[2])) && !titan(spec, num(off[3])) {
            return 3;
        }
        if let Some(main) = main {
            if two(num(main[2]))
                && (!titan(spec, num(main[3])) || !matches!(num(off[2]), 13 | 17 | 22))
            {
                return 4;
            }
        }
    }
    0
}
pub fn loadout(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[mode, spec, split, lock_off] = args else {
        return Err(());
    };
    let (mode, spec, split) = (index(mode)?, num(spec), index(split)?);
    let count = rows.len() / WIDTH;
    if count * WIDTH != rows.len() || split > count || out.len() < 3 + count || mode > 2 {
        return Err(());
    }
    let mut final_set = Vec::with_capacity(count);
    out[..3].fill(0.);
    if mode == 2 {
        // Only a conflict between purchases is a proof against the whole
        // prefix. Owned equipment might still be replaced by a later axis.
        for (i, item) in rows.chunks_exact(WIDTH).enumerate() {
            final_set.push(item);
            let error = invalid(&final_set, spec);
            if error != 0 {
                if error == 1 {
                    out[0] = 1.
                } else {
                    out[1] = (i + 1) as f64
                }
                break;
            }
        }
        return Ok(2);
    }
    let changes = &rows[split * WIDTH..];
    let replacing = |slot| changes.chunks_exact(WIDTH).any(|r| r[0] == slot);
    let mut remove = false;
    if mode == 1 {
        if changes.chunks_exact(WIDTH).any(|row| row[7] != 0.) {
            out[0] = 5.;
            return Ok(1);
        }
        for (i, item) in changes.chunks_exact(WIDTH).enumerate() {
            if changes[..i * WIDTH]
                .chunks_exact(WIDTH)
                .any(|r| r[0] == item[0])
            {
                out[0] = 1.;
                return Ok(1);
            }
            if num(item[0]) == MAIN {
                remove = two(num(item[2])) && !titan(spec, num(item[3]))
            }
        }
        if remove && replacing(OFF as f64) {
            out[0] = 4.;
            return Ok(1);
        }
    }
    out[1] = u8::from(remove) as f64;
    for (i, item) in rows.chunks_exact(WIDTH).enumerate() {
        if mode == 1 && i < split {
            if remove && num(item[0]) == OFF {
                if lock_off != 0. {
                    out[0] = 5.;
                    return Ok(1);
                }
                out[2] = 1.;
                continue;
            }
            if replacing(item[0]) {
                continue;
            }
        }
        out[3 + final_set.len()] = i as f64;
        final_set.push(item);
    }
    out[0] = invalid(&final_set, spec) as f64;
    Ok(3 + final_set.len())
}

// A traversal pins the immutable equipped items and every eligible change.
// Calls transfer only indices. Keep raw armory entries separate: a character
// snapshot can omit an equipped item from its normalized list.
pub fn prepared(data: &[f64], picks: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[spec, base, lock_off, raw_count] = data.get(..4).ok_or(())? else {
        return Err(());
    };
    let (base, raw_count) = (index(base)?, index(raw_count)?);
    let mut data = &data[4..];
    if raw_count > data.len() / 2 || picks.len() > 16 {
        return Err(());
    }
    let raw = &data[..2 * raw_count];
    data = &data[raw.len()..];
    if data.len() % WIDTH != 0 || base > data.len() / WIDTH || out.len() < 3 + base + picks.len() {
        return Err(());
    }
    let mut buffer = [0.; WIDTH * 32];
    let needed = WIDTH * (base + picks.len());
    let mut more;
    let rows = if needed <= buffer.len() {
        &mut buffer[..needed]
    } else {
        more = vec![0.; needed];
        &mut more
    };
    rows[..base * WIDTH].copy_from_slice(&data[..base * WIDTH]);
    for (j, &id) in picks.iter().enumerate() {
        let id = index(id)?;
        if id < base || id >= data.len() / WIDTH {
            return Err(());
        }
        rows[(base + j) * WIDTH..(base + j + 1) * WIDTH]
            .copy_from_slice(&data[id * WIDTH..(id + 1) * WIDTH]);
    }
    let n = loadout(rows, &[1., spec, base as f64, lock_off], out)?;
    if out[0] != 0. {
        return Ok(n);
    }
    let changes = &rows[base * WIDTH..];
    for item in changes.chunks_exact(WIDTH).filter(|r| r[4] != 0.) {
        for entry in raw.chunks_exact(2) {
            if entry[1] == item[1]
                && !(out[1] != 0. && num(entry[0]) == OFF)
                && !changes.chunks_exact(WIDTH).any(|r| r[0] == entry[0])
            {
                out[0] = 2.;
                return Ok(1);
            }
        }
    }
    Ok(n)
}

// DB2 stores arbitrarily long signed decimals. Only 64 low bits are needed
// per race word. Track exact zero separately for an unrestricted class mask.
fn mask(codes: &[f64]) -> Option<(u64, bool)> {
    let negative = codes.first() == Some(&45.);
    let digits = &codes[usize::from(negative)..];
    if digits.is_empty() {
        return None;
    }
    let mut value = 0u64;
    let mut zero = true;
    for &code in digits {
        let d = super::integer(code).ok()?.checked_sub(48)?;
        if d > 9 {
            return None;
        }
        zero &= d == 0;
        value = value.wrapping_mul(10).wrapping_add(d);
    }
    Some((
        if negative {
            value.wrapping_neg()
        } else {
            value
        },
        zero,
    ))
}
pub fn restrictions(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[n, m, class, race, skill, rank, present, complete, known, current, ability, faction, holiday, flags, side, level, player] =
        args
    else {
        return Err(());
    };
    let (n, m) = (index(n)?, index(m)?);
    if n > data.len() || m > data.len() - n || out.len() < 6 {
        return Err(());
    }
    let (a, b) = data.split_at(n);
    let (b, c) = b.split_at(m);
    let class = num(class);
    let race = num(race);
    let mut count = 0;
    let mut reject = |code: f64| {
        out[count] = code;
        count += 1
    };
    if !mask(a).is_some_and(|(bits, zero)| {
        zero || ((1..=64).contains(&class) && bits & (1 << (class - 1)) != 0)
    }) {
        reject(1.)
    }
    if (b != [48.] || c != [48.])
        && (race == 0
            || race == usize::MAX
            || !mask(if race > 64 { c } else { b })
                .is_some_and(|(bits, _)| bits & (1 << ((race - 1) % 64)) != 0))
    {
        reject(2.)
    }
    if skill > 0. {
        if index(skill).is_err() || super::integer(rank).is_err() || present == 0. {
            reject(3.)
        } else if known == 0. {
            reject(if complete != 0. { 4. } else { 3. })
        } else if known == 1. {
            if rank > 0. {
                reject(3.)
            }
        } else if super::integer(current).is_err() {
            reject(3.)
        } else if current < rank {
            reject(4.)
        }
    }
    if ability > 0. || faction > 0. || holiday > 0. {
        reject(3.)
    }
    let bits = flags.trunc().rem_euclid(4.) as u8;
    if (bits & 1 != 0 && side != 1.) || (bits & 2 != 0 && side != 2.) {
        reject(5.)
    }
    if level > player {
        reject(6.)
    }
    Ok(count)
}

// Generate two legal market-finalization proposals without trimming the
// exhaustive pool. The shared loadout validator handles unique categories
// and locked slots after every tentative addition.
pub fn armor_seeds(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[spec, base, budget, lock_off] = args else {
        return Err(());
    };
    let split = index(base)?.checked_mul(WIDTH).ok_or(())?;
    if split > data.len() || (data.len() - split) % (WIDTH + 3) != 0 || out.len() < 20 {
        return Err(());
    }
    let n = (data.len() - split) / (WIDTH + 3);
    let (gear, meta) = data.split_at(split + WIDTH * n);
    let option = |i: usize| &gear[split + i * WIDTH..split + (i + 1) * WIDTH];
    let price = |i: usize| meta[3 * i];
    let gain = |i: usize| meta[3 * i + 1] - meta[3 * i + 2];
    let mut pool: Vec<_> = (0..n)
        .filter(|&i| matches!(num(option(i)[0]), 0 | 2..=8 | 13) && gain(i) > 0. && price(i) > 0.)
        .collect();
    let mut trial = Vec::with_capacity(split + WIDTH * 9);
    let mut checked = vec![0.; split / WIDTH + 12];
    let mut size = 0;
    for economy in [false, true] {
        let score = |i| {
            if economy {
                gain(i) / price(i).sqrt()
            } else {
                gain(i)
            }
        };
        pool.sort_by(|&a, &b| {
            score(b)
                .total_cmp(&score(a))
                .then_with(|| price(a).total_cmp(&price(b)))
        });
        trial.clear();
        trial.extend_from_slice(&gear[..split]);
        let mut used = 0u32;
        let mut left = budget;
        let start = size;
        size += 1;
        for &i in &pool {
            let bit = 1 << num(option(i)[0]);
            if used & bit != 0 || price(i) > left {
                continue;
            }
            trial.extend_from_slice(option(i));
            loadout(&trial, &[1., spec, base, lock_off], &mut checked)?;
            if checked[0] != 0. {
                trial.truncate(trial.len() - WIDTH);
                continue;
            }
            left -= price(i);
            used |= bit;
            out[size] = i as f64;
            size += 1;
        }
        out[start] = (size - start - 1) as f64;
    }
    Ok(size)
}

// Op 91 shares the packed equipment and price columns of op 81. Keep at
// most one offer per missing slot, even on a large market. A seed is only
// an extra SimC probe. Other offers remain in the exhaustive cursor.
pub fn tier_seeds(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[spec, base, budget, lock_off] = args else {
        return Err(());
    };
    let split = index(base)?.checked_mul(WIDTH).ok_or(())?;
    if split > data.len() || (data.len() - split) % (WIDTH + 3) != 0 || out.len() < 8 {
        return Err(());
    }
    let Some((_, ids)) = super::mid2_sets::SETS.iter().find(|r| r.0 as f64 == spec) else {
        return Ok(0);
    };
    let n = (data.len() - split) / (WIDTH + 3);
    let (gear, meta) = data.split_at(split + WIDTH * n);
    let tier_slot = |row: &[f64]| {
        let k = match row[0] {
            0. => 0,
            2. => 1,
            3. => 2,
            5. => 3,
            8. => 4,
            _ => return None,
        };
        (row[1] == ids[k] as f64).then_some(k)
    };
    let mut equipped = [false; 5];
    for slot in gear[..split].chunks_exact(WIDTH).filter_map(tier_slot) {
        equipped[slot] = true;
    }
    let count = equipped.iter().filter(|&&b| b).count();
    if count >= 4 {
        return Ok(0);
    }
    let mut cheapest = [None; 5];
    let price = |i: usize| meta[3 * i];
    let level = |i: usize| meta[3 * i + 1];
    let better = |a, b| {
        price(a)
            .total_cmp(&price(b))
            .then_with(|| level(b).total_cmp(&level(a)))
            .then(a.cmp(&b))
    };
    for (i, row) in gear[split..].chunks_exact(WIDTH).enumerate() {
        let Some(k) = tier_slot(row) else { continue };
        if equipped[k] || row[7] != 0. || !(price(i) > 0. && price(i) <= budget && level(i) > 0.) {
            continue;
        }
        if cheapest[k].map_or(true, |j| better(i, j).is_lt()) {
            cheapest[k] = Some(i)
        }
    }
    let mut choices: Vec<_> = cheapest.into_iter().flatten().collect();
    if choices.is_empty() {
        return Ok(0);
    }
    choices.sort_unstable_by(|&a, &b| better(a, b));
    let mut trial = gear[..split].to_vec();
    let mut checked = vec![0.; split / WIDTH + 12];
    let mut picked = Vec::with_capacity(4);
    let mut left = budget;
    let mut size = 0;
    for i in choices {
        if price(i) > left {
            break;
        }
        let at = split + WIDTH * i;
        trial.extend_from_slice(&gear[at..at + WIDTH]);
        loadout(&trial, &[1., spec, base, lock_off], &mut checked)?;
        if checked[0] != 0. {
            trial.truncate(trial.len() - WIDTH);
            continue;
        }
        left -= price(i);
        picked.push(i as f64);
        if matches!(count + picked.len(), 2 | 4) {
            out[size] = picked.len() as f64;
            size += 1;
            out[size..size + picked.len()].copy_from_slice(&picked);
            size += picked.len();
        }
        if count + picked.len() == 4 {
            break;
        }
    }
    Ok(size)
}

#[test]
fn tier_thresholds() {
    for (spec, ids) in super::mid2_sets::SETS {
        let mut data = Vec::new();
        for (k, slot) in [0., 2., 3., 5., 8.].into_iter().enumerate() {
            data.extend([
                slot,
                ids[k] as f64,
                [1., 3., 5., 7., 10.][k],
                0.,
                0.,
                0.,
                1.,
                0.,
            ]);
        }
        data.extend([10., 330., 340.].repeat(5));
        let check = |data: &[f64], budget| {
            let mut out = [0.; 8];
            let n = tier_seeds(data, &[spec as f64, 0., budget, 0.], &mut out).unwrap();
            out[..n].to_vec()
        };
        assert_eq!(check(&data, 40.), [2., 0., 1., 4., 0., 1., 2., 3.]);
        assert_eq!(check(&data, 39.), [2., 0., 1.]);
        data[7] = 1.;
        data[9] = data[1];
        assert_eq!(check(&data, 50.), [2., 2., 3.]);
        assert!(check(&data, 19.).is_empty());
    }
}
