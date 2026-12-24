//! Offline direct damage for one repeated spell. No full rotation.
use retail_formulas::{caster::Series, ratings::Ratings};

fn main() -> Result<(), String> {
    let usage = "caster SPEC BONUS_INT CRIT HASTE MASTERY VERS YARDS DURATION_MS";
    let args = std::env::args()
        .skip(1)
        .map(|s| s.parse::<u32>().map_err(|_| usage))
        .collect::<Result<Vec<_>, _>>()?;
    let [spec, int, crit, haste, mastery, vers, yards, duration] = args[..] else {
        return Err(usage.into());
    };
    if duration == 0 {
        return Err(usage.into());
    }
    let ratings = Ratings::secondary([crit.into(), haste.into(), mastery.into(), vers.into()]);
    let series = Series::dwarf(spec.try_into().map_err(|_| usage)?, int, ratings, yards, 1)
        .map_err(|e| format!("{e:?}"))?;
    let cast = series.cast();
    let dps = series.stationary_damage(duration.into()) * 1000. / f64::from(duration);
    println!("spec\tspell\tcast_ms\tflight_ms\texpected_direct_dps");
    println!(
        "{spec}\t{}\t{}\t{}\t{dps:.6}",
        cast.spell, cast.cast, cast.flight
    );
    Ok(())
}
