use retail_formulas::response::SocketResponse;
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let bad = || io::Error::new(io::ErrorKind::InvalidData, "invalid socket calibration");
    let mut calibration = Vec::new();
    let mut model = None;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        if line == "fit" && model.is_none() {
            model = Some(SocketResponse::fit(calibration.drain(..)).ok_or_else(bad)?);
            continue;
        }
        let mut fields = line.split_whitespace();
        let mut next = || fields.next().ok_or_else(bad);
        let mut ratings = [0; 4];
        for value in &mut ratings {
            *value = next()?.parse().map_err(|_| bad())?;
        }
        let bare = next()?.parse().map_err(|_| bad())?;
        if let Some(model) = &model {
            writeln!(out, "{}", model.estimate(bare, ratings).ok_or_else(bad)?)?;
        } else {
            calibration.push((ratings, bare, next()?.parse().map_err(|_| bad())?));
        }
        if fields.next().is_some() {
            return Err(bad());
        }
    }
    model.ok_or_else(bad)?;
    out.flush()
}
