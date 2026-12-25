//! Optional event modifiers for M62 gained spells, before eligibility checks.
use retail_formulas::market_set::{action_term, pve, ActionBonuses, Contribution};
use std::io::{self, BufRead, Write};

fn main() -> io::Result<()> {
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut fields = line.split_whitespace();
        let level = fields.next().unwrap().parse().unwrap();
        let mut missing = 0;
        let mut conditional = 0;
        let mut b = ActionBonuses::default();
        for field in fields {
            let spell = field.parse().unwrap();
            if let Some(term) = action_term(spell) {
                b.add(term);
                conditional += 1;
            } else if pve(spell, level).unwrap() == Contribution::Unresolved {
                missing += 1;
            }
        }
        writeln!(
            out,
            "{conditional} {missing} {} {} {} {} {} {}",
            b.energy_cap(100.),
            b.haste_multiplier(),
            b.damage_multiplier(42, 1),
            b.damage_multiplier(25912, 2),
            b.healing_multiplier(25914),
            b.ally_gateway_lockout(90.)
        )?;
    }
    Ok(())
}
