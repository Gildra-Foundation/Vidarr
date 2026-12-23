//! Independent Fury event formulas. No simulation, I/O or global combat state.
#[derive(Debug, PartialEq)]
pub enum Error {
    UnknownRule,
    Missing(&'static str),
    Invalid(&'static str),
    InvalidResult,
}

fn read(input: &[(&str, f64)], key: &'static str) -> Result<f64, Error> {
    let mut matching = input.iter().filter(|(k, _)| *k == key);
    let v = matching.next().ok_or(Error::Missing(key))?.1;
    let valid = match key {
        "enraged" | "avatar" | "reck" | "crit" | "first" | "offhand" | "improved" | "raid"
        | "in_range" | "cleave" | "all_plate" | "killed" => v == 0. || v == 1.,
        "n" | "nearby" => v >= 1. && v.fract() == 0.,
        "k" | "index" | "failures" | "counter" | "limit" => v.fract() == 0.,
        "hp" | "speed" | "duration" | "swing" => v > 0.,
        "hand" => v == 1. || v == 0.5,
        "miss" | "base_p" | "target_hp" => v <= 1.,
        _ => true,
    };
    if matching.next().is_some() || !valid || !v.is_finite() || v < 0. {
        return Err(Error::Invalid(key));
    }
    Ok(v)
}
fn min(a: f64, b: f64) -> f64 {
    a.min(b)
}
fn max(a: f64, b: f64) -> f64 {
    a.max(b)
}
fn m(percent: f64) -> f64 {
    1. + percent / 100.
}
fn lt(a: f64, b: f64) -> f64 {
    (a < b) as u8 as f64
}
fn ge(a: f64, b: f64) -> f64 {
    (a >= b) as u8 as f64
}
fn eq(a: f64, b: f64) -> f64 {
    (a == b) as u8 as f64
}
fn round10(x: f64) -> f64 {
    (x * 10.).round() / 10.
}
fn aoe(n: f64, limit: f64) -> f64 {
    min(1., limit / min(n, 20.)).sqrt() * min(1., 20. / n)
}

// Invert E[attempts] = 1/p for linearly increasing proc probability.
// The argument is a literal, so compute it once for the pinned build.
const fn prd_constant(p: f64) -> f64 {
    let (mut lo, mut hi) = (0., 1.);
    let mut step = 0;
    while step < 56 {
        let c = (lo + hi) * 0.5;
        let (mut survival, mut expected, mut attempt) = (1., 0., 1.);
        while survival > 0. {
            expected += survival;
            survival *= 1. - attempt * c;
            attempt += 1.;
        }
        if expected > 1. / p {
            lo = c;
        } else {
            hi = c;
        }
        step += 1;
    }
    hi
}
include!("generated.rs");
