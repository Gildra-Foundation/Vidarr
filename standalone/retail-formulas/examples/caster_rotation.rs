use retail_formulas::caster_rotation::Rotation;
fn main() -> Result<(), retail_formulas::Error> {
    println!("spec\tprofile\tremoved\tdps\tperiodic\tpet\tfallback");
    for spec in [63, 64, 258, 265, 266] {
        let plan = Rotation::stock(spec)?;
        for removed in [false, true] {
            let result = plan.estimate(32768, 610000000 + 10000 * spec as u64, removed)?;
            let (mut ticks, mut pets) = (0., 0.);
            for (src, dps) in plan.sources.iter().zip(&result.per_source) {
                if src.periodic {
                    ticks += dps
                }
                if src.pet.is_some() {
                    pets += dps
                }
            }
            println!(
                "{spec}\t{}\t{}\t{:.6}\t{ticks:.6}\t{pets:.6}\t{:.6}",
                plan.profile_hash, removed as u8, result.dps, result.extrapolated_fraction
            );
        }
    }
    Ok(())
}
