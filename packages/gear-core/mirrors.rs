//! Bare local rings may swap only when each side has the exact same physical
//! inventory and an independent price winner. No inference from summed DPS.
use super::{index, integer, Result};
use std::collections::{HashMap, HashSet};
type Inventory = Vec<(u64, usize)>;
type Witness = (usize, Inventory);

fn verified(row: &[f64]) -> bool {
    let [_, _, identity, item, inventory, class, subclass, plain, base_program, effectless, sockets, bonus, stat_only, profession, a, b, c] =
        *row
    else {
        return false;
    };
    if identity == 0. || inventory != 11. || class != 4. || subclass != 0. || profession != 0. {
        return false;
    }
    let colors = [a, b, c];
    if colors.iter().any(|&v| v != 0. && v != 14.)
        || sockets != colors.iter().filter(|&&v| v == 14.).count() as f64
    {
        return false;
    }
    if bonus != 0. && (sockets == 0. || stat_only != 1.) {
        return false;
    }
    // Unmodified Bronze Band of Force's 26596 driver has no proc flags or
    // initializer. A bonus list or extra effect invalidates that exception.
    plain == 1.
        || (item == 30804.
            && base_program == 1.
            && effectless == 1.
            && sockets == 0.
            && bonus == 0.)
}

fn inventory(mut data: &[f64], blocked: &HashSet<u64>) -> Result<HashMap<u64, Witness>> {
    let mut groups = Vec::new();
    let mut seen = HashSet::new();
    let mut duplicate = HashSet::new();
    while let Some((&width, tail)) = data.split_first() {
        let n = index(width)?.checked_mul(17).ok_or(())?;
        let rows = tail.get(..n).ok_or(())?;
        data = &tail[n..];
        groups.push(rows);
        for row in rows.chunks_exact(17) {
            if let Ok(id) = integer(row[0]) {
                if !seen.insert(id) {
                    duplicate.insert(id);
                }
            }
        }
    }
    let mut choices = HashMap::new();
    for (i, rows) in groups.into_iter().enumerate() {
        let mut lots = Vec::new();
        let mut cheapest = None;
        for row in rows.chunks_exact(17) {
            let Ok(lot) = integer(row[0]) else {
                cheapest = None;
                break;
            };
            if !verified(row) || blocked.contains(&lot) || duplicate.contains(&lot) {
                cheapest = None;
                break;
            }
            lots.push((lot, index(row[2])?));
            // Include the colon: 10: sorts before 1: even though 1 < 10.
            let receipt = (integer(row[1])?, format!("{lot}:"), lot);
            if cheapest.as_ref().is_none_or(|old| receipt < *old) {
                cheapest = Some(receipt)
            }
        }
        if let Some((_, _, best)) = cheapest {
            lots.sort_unstable();
            choices.insert(best, (i + 1, lots));
        }
    }
    Ok(choices)
}

pub fn pairs(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[spec, pinned, split, ref shared @ ..] = args else {
        return Err(());
    };
    // Frost is enabled only for the measured shortlist proof. The
    // unmeasured equipment traversal remains exclusive to Fury.
    if (spec != 72. && spec != 251.) || pinned != 1. {
        return Ok(0);
    }
    let blocked = shared
        .iter()
        .filter_map(|&lot| integer(lot).ok())
        .collect::<HashSet<_>>();
    let (a, b) = data.split_at_checked(index(split)?).ok_or(())?;
    let left = inventory(a, &blocked)?;
    let right = inventory(b, &blocked)?;
    let mut pairs = Vec::new();
    for (id, (x, items)) in left {
        if let Some((y, other)) = right.get(&id) {
            if items == *other {
                pairs.push((format!("{id}:"), x, *y, id))
            }
        }
    }
    pairs.sort_unstable();
    if out.len() < pairs.len() * 3 {
        return Err(());
    }
    for (dest, (_, a, b, id)) in out.chunks_exact_mut(3).zip(&pairs) {
        dest.copy_from_slice(&[*a as f64, *b as f64, *id as f64]);
    }
    Ok(pairs.len() * 3)
}

pub fn skip(args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[a, b] = args else { return Err(()) };
    *out.first_mut().ok_or(())? = u8::from(a > b && b > 0.) as f64;
    Ok(1)
}
