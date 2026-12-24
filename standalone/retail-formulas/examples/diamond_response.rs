//! Offline local interpolation for a single socket at a fixed gear snapshot.
//! Only the bare, primary-only and powerful probes are supplied per profile.
//! No feedback loop for Protection and no mana or crowd-control predictions.
use retail_formulas::{loadout::decode_simc, sockets::{gem, Composition, SocketPolicy}};
use std::io::{self, BufRead};

fn main() -> Result<(), String> {
    for line in io::stdin().lock().lines() {
        let line = line.map_err(|e| e.to_string())?;
        let mut fields = line.split_whitespace();
        let mut next = || fields.next().ok_or("missing field");
        let spec = next()?.parse().map_err(|_| "invalid spec")?;
        let talents = next()?;
        let policy = match spec {
            72 => {
                let build = decode_simc(spec, talents).map_err(|_| "unsupported Fury talents")?;
                SocketPolicy::new(spec, &build.active)
            }
            63 | 251 => SocketPolicy::new(spec, &[]),
            _ => return Err("unsupported armor conversion".into()),
        }.map_err(|_| "invalid socket policy")?;
        let mut colors = Composition::default();
        for token in next()?.split('/') {
            let id = token.parse().map_err(|_| "invalid gem")?;
            if id != 0 && !matches!(id, 240855..=240918) {
                return Err("unsupported companion gem".into());
            }
            colors.add(id).map_err(|_| "unknown gem")?;
        }
        let mut score = || -> Result<f64, String> {
            let dps: f64 = next()?.parse().map_err(|_| "invalid probe")?;
            if !dps.is_finite() || dps <= 0.0 {
                return Err("invalid score".into());
            }
            Ok(dps)
        };
        let bare = score()?;
        let slope = (score()? - bare) / f64::from(gem(240983).unwrap().primary);
        let crit = if colors.colors() == 0 {
            0.0
        } else {
            score()? - bare - slope * f64::from(gem(240967).unwrap().primary)
        };
        if fields.next().is_some() {
            return Err("unexpected probe".into());
        }
        for id in [240966, 240967, 240970, 240971, 240982] {
            if id == 240967 && colors.colors() != 0 {
                continue;
            }
            let row = gem(id).unwrap();
            let armor = f64::from(policy.bonus_armor(row));
            let primary = policy.primary_delta(row, armor).map_err(|_| "invalid armor")?;
            let prediction = bare + primary * slope + if row.driver == 1258209 { crit } else { 0.0 };
            if !prediction.is_finite() || prediction <= 0.0 {
                return Err("invalid estimate".into());
            }
            println!("{id} {prediction}");
        }
    }
    Ok(())
}
