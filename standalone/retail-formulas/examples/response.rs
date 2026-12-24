use retail_formulas::response::Response;
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let invalid = || io::Error::new(io::ErrorKind::InvalidData, "invalid response measurement");
    let mut lines = io::stdin().lock().lines();
    let reference = lines.next().ok_or_else(invalid)??;
    let model = Response::new(reference.parse().map_err(|_| invalid())?).ok_or_else(invalid)?;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in lines {
        let line = line?;
        let mut fields = line.split_whitespace();
        let mut value = || {
            fields
                .next()
                .and_then(|v| v.parse().ok())
                .ok_or_else(invalid)
        };
        let score = model
            .estimate(value()?, value()?, value()?)
            .ok_or_else(invalid)?;
        if fields.next().is_some() {
            return Err(invalid());
        }
        writeln!(out, "{score}")?;
    }
    out.flush()
}
