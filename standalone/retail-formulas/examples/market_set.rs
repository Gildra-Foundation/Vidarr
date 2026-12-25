//! Stream one line per receipt. Only the gained bonuses are projected.
use retail_formulas::market_set::{pve, Contribution, Stat};
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut fields = line.split_whitespace();
        let level = fields.next().unwrap().parse().unwrap();
        let mut active = 0;
        let mut inactive = 0;
        let mut missing = 0;
        let mut contributions = [0.; Stat::COUNT];
        for field in fields {
            match pve(field.parse().unwrap(), level).unwrap() {
                Contribution::Average(stat, x) => {
                    contributions[stat as usize] += x;
                    active += 1;
                }
                Contribution::InactivePvp => inactive += 1,
                Contribution::Unresolved => missing += 1,
            }
        }
        assert!(active + inactive + missing > 0);
        write!(out, "{active} {inactive} {missing}")?;
        for x in contributions {
            write!(out, " {x}")?;
        }
        writeln!(out)?;
    }
    Ok(())
}
