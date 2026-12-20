//! Native projections are valid only for the audited item parser. Keep raw
//! evidence on unsupported or ambiguous inputs; do not infer missing proofs.
use super::{index, integer, Result};
pub(crate) fn known(data: &[f64]) -> bool {
    if data.len() > 48 {
        return false;
    }
    let mut seen = 0u128;
    for m in data.chunks_exact(2) {
        let (Ok(t), Ok(v)) = (index(m[0]), integer(m[1])) else {
            return false;
        };
        if t > 64 || v > 10_000_000 || seen & (1u128 << t) != 0 {
            return false;
        }
        let allowed = match t {
            9 => (1..=90).contains(&v),
            28 | 64 => v > 0,
            29 | 30 => matches!(v, 32 | 36 | 40 | 49),
            38..=51 => true,
            _ => false,
        };
        if !allowed {
            return false;
        }
        seen |= 1u128 << t;
    }
    true
}
fn verifies(data: &[f64], proof: &[f64]) -> bool {
    let &[drop, tuning, level] = proof else {
        return false;
    };
    integer(level).is_ok_and(|n| (1..=2147483647).contains(&n))
        && data.chunks_exact(2).any(|m| m[0] == 9. && m[1] == drop)
        && data
            .chunks_exact(2)
            .find(|m| m[0] == 28.)
            .map_or(0., |m| m[1])
            == tuning
}

pub fn run(data: &[f64], args: &[f64], out: &mut [f64]) -> Result<usize> {
    if out.is_empty() || data.len() % 2 != 0 {
        return Err(());
    }
    let (&op, args) = args.split_first().ok_or(())?;
    match index(op)? {
        0 => {
            out[0] = u8::from(known(data)) as f64;
            Ok(1)
        }
        1 => {
            if !verifies(data, args) {
                return Ok(0);
            }
            out[0] = args[2];
            Ok(1)
        }
        2 => {
            let &[bare, tuning, max, a, b, level] = args else {
                return Err(());
            };
            if !known(data) {
                return Ok(0);
            }
            if out.len() < 2 + data.len() / 2 {
                return Err(());
            }
            let drop = verifies(data, &[a, b, level]);
            let cap = !drop
                && bare == 0.
                && integer(max).is_ok_and(|n| n <= 2147483647)
                && data.chunks_exact(2).any(|m| m[0] == 28. && m[1] == tuning);
            out[0] = if cap { max } else { -1. };
            out[1] = if drop { level } else { -1. };
            let mut n = 2;
            for (i, m) in data.chunks_exact(2).enumerate() {
                match index(m[0])? {
                    38..=51 => continue,
                    9 | 28 if bare != 0. || drop => continue,
                    28 if cap => continue,
                    _ => {
                        out[n] = i as f64;
                        n += 1
                    }
                }
            }
            Ok(n)
        }
        3 => {
            let (&jewelry, bonuses) = args.split_first().ok_or(())?;
            if !known(data)
                || bonuses.len() > 20
                || !bonuses.iter().any(|&v| (8790.0..=8795.).contains(&v))
            {
                return Ok(0);
            }
            if out.len() < 1 + bonuses.len() + data.len() / 2 {
                return Err(());
            }
            out[0] = bonuses.len() as f64;
            for (i, &id) in bonuses.iter().enumerate() {
                if !integer(id).is_ok_and(|x| (1..=1_000_000).contains(&x)) {
                    return Ok(0);
                }
                let marker = if jewelry != 0. && (id == 10395. || id == 10833.) {
                    id - 1.
                } else {
                    id
                };
                if out[1..i + 1].contains(&marker) {
                    return Ok(0);
                }
                out[i + 1] = marker;
            }
            let mut n = bonuses.len() + 1;
            for (i, m) in data.chunks_exact(2).enumerate() {
                if !matches!(index(m[0])?, 29 | 30) {
                    out[n] = i as f64;
                    n += 1
                }
            }
            Ok(n)
        }
        _ => Err(()),
    }
}
