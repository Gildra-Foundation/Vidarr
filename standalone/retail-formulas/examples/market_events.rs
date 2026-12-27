use retail_formulas::{
    market_events::*,
    market_set::{action_term, pve, Contribution},
};
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut fields = line.split_whitespace();
        let level = fields.next().unwrap().parse().unwrap();
        let mut ids = Vec::new();
        let mut unknown = Vec::new();
        for field in fields {
            let id = field.parse().unwrap();
            if !terms(id).is_empty() {
                ids.push(id)
            } else if action_term(id).is_none()
                && pve(id, level).unwrap() == Contribution::Unresolved
            {
                unknown.push(id);
            }
        }
        let m = Modifiers::compile(&ids, level).unwrap();
        let speed = m.movement_factor(0);
        let strength = m.strength_bonus(0);
        write!(
            out,
            "{} {} {} {} {} {}",
            ids.len(),
            unknown.len(),
            speed,
            strength,
            m.holy_power(None),
            m.runic_power(5000)
        )?;
        for id in unknown {
            write!(out, " {id}")?;
        }
        writeln!(out)?;
    }
    Ok(())
}
