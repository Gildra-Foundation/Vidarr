//! Evaluate already verified market rows. Line one is always the equipped profile.
use retail_formulas::fury::expected::Slayer;
use std::io::{self, BufRead, BufWriter, Write};
fn main() -> Result<(), String> {
    let actor = std::fs::read_to_string(std::env::args_os().nth(1).ok_or("missing profile")?)
        .map_err(|e| e.to_string())?;
    let mut model = None;
    let mut out = BufWriter::new(io::stdout().lock());
    for (i, line) in io::stdin().lock().lines().enumerate() {
        let line = line.map_err(|e| e.to_string())?;
        let row: Vec<f64> = line
            .split_whitespace()
            .map(|s| s.parse().map_err(|_| format!("bad field at {i}")))
            .collect::<Result<_, _>>()?;
        if i == 0 {
            model = Some(Slayer::from_profile(&actor, &row).map_err(|e| format!("profile {e:?}"))?);
        }
        let dps = model
            .as_ref()
            .unwrap()
            .dps(&row)
            .map_err(|e| format!("row {i}: {e:?}"))?;
        writeln!(out, "{dps:.9}").map_err(|e| e.to_string())?;
    }
    if model.is_none() {
        return Err("missing equipped row".into());
    }
    out.flush().map_err(|e| e.to_string())
}
