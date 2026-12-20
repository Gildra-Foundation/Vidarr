//! Applicability is separate from availability. A valid socket with an
//! incomplete catalog remains visible to the caller as an explicit gap.
use super::{index, integer, Result};

fn matches(mask: f64, bit: f64) -> bool {
    mask == 0.
        || (bit >= 0.
            && bit < 32.
            && bit.fract() == 0.
            && (mask as i64 as u32 & (1u32 << bit as u32)) != 0)
}

pub fn item(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[class, sub, inv, level, native] = args else {
        return Err(());
    };
    let native = index(native)?;
    if rows.len() % 5 != 0 || native > rows.len() / 5 || out.len() <= rows.len() / 5 - native {
        return Err(());
    }
    let mut n = 1;
    out[0] = 0.;
    for (i, row) in rows.chunks_exact(5).enumerate() {
        let &[kind, inventory, subclass, min, max] = row else {
            return Err(());
        };
        if class != kind || !matches(inventory, inv) || !matches(subclass, sub) {
            continue;
        }
        if i < native && (integer(min).is_err() || integer(max).is_err() || (max > 0. && max < min))
        {
            return Ok(0);
        }
        if level >= min && (max == 0. || level <= max) {
            if i < native {
                out[0] = 1.
            } else {
                out[n] = (i - native) as f64;
                n += 1;
            }
        }
    }
    Ok(n)
}

// Skills use -1 for missing, -2 for known membership without a rank,
// NaN for malformed. An incomplete list can never disprove membership.
pub fn character(rows: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[level, item, faction, on_use, complete, ref skills @ ..] = args else {
        return Err(());
    };
    if rows.len() % 7 != 0 || skills.len() % 2 != 0 || out.len() < rows.len() / 7 + 3 {
        return Err(());
    }
    let mut gaps = 0;
    let mut n = 3;
    out[..3].fill(0.);
    for (i, row) in rows.chunks_exact(7).enumerate() {
        let &[minimum, maximum, required, side, passive, profession, rank] = row else {
            return Err(());
        };
        if !(level >= required && item >= minimum && (maximum == 0. || item <= maximum))
            || (side != 0. && faction != 0. && faction != side)
            || (passive != 0. && on_use == 1.)
        {
            continue;
        }
        let mut unknown = false;
        if profession != 0. {
            let actual = skills
                .chunks_exact(2)
                .find(|s| s[0] == profession)
                .map_or(-1., |s| s[1]);
            if integer(rank).is_err() || integer(profession).is_err() {
                unknown = true
            } else if actual == -1. {
                if complete == 1. {
                    continue;
                }
                unknown = true
            } else if actual == -2. {
                unknown = rank != 0.
            } else if integer(actual).is_err() {
                unknown = true
            } else if actual < rank {
                continue;
            }
        }
        let missing = [
            unknown,
            side != 0. && faction == 0.,
            passive != 0. && on_use < 0.,
        ];
        if missing.iter().any(|&v| v) {
            for (j, &gap) in missing.iter().enumerate() {
                if gap && !out[..gaps].contains(&((j + 1) as f64)) {
                    out[gaps] = (j + 1) as f64;
                    gaps += 1;
                }
            }
        } else {
            out[n] = i as f64;
            n += 1
        }
    }
    Ok(n)
}

pub fn direct(data: &[f64], out: &mut [f64]) -> Result<usize> {
    let &[class, condition, max, ref effects @ ..] = data else {
        return Err(());
    };
    if effects.len() != 9 || out.len() < 4 {
        return Err(());
    }
    if class != -7. || condition != 0. {
        return Ok(0);
    }
    let budget = match max {
        60. => 23.93562857,
        70. => 29.95500085,
        80. => 33.63146077,
        _ => return Ok(0),
    };
    out[..4].fill(0.);
    for effect in effects.chunks_exact(3) {
        if effect[0] != 5. {
            continue;
        }
        if let Some(axis) = [32., 36., 49., 40.].iter().position(|&id| id == effect[1]) {
            let x = budget * effect[2];
            // JS Math.round ties go toward positive infinity, even below zero.
            let amount = if x - x.floor() < 0.5 {
                x.floor()
            } else {
                x.ceil()
            };
            if integer(amount).is_err() {
                return Ok(0);
            }
            out[axis] += amount;
        }
    }
    Ok(if out[..4].iter().any(|&v| v > 0.) {
        4
    } else {
        0
    })
}
