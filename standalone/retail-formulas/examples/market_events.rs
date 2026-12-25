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
        let mut t = Timers::default();
        let mut target = TargetTimers::default();
        for event in [
            Event::DispersionUsed,
            Event::CrusaderStrikeHit,
            Event::SnaredOrRooted,
        ] {
            m.apply(&mut t, &mut target, 0, event).unwrap();
        }
        let speed = m.movement_factor(&t);
        let strength = m.strength_bonus(&t);
        let power = m
            .apply(&mut t, &mut target, 5000, Event::DirectDamageTaken)
            .unwrap();
        write!(
            out,
            "{} {} {} {} {} {}",
            ids.len(),
            unknown.len(),
            speed,
            strength,
            power.holy_power,
            power.runic_power
        )?;
        for id in unknown {
            write!(out, " {id}")?;
        }
        writeln!(out)?;
    }
    Ok(())
}
