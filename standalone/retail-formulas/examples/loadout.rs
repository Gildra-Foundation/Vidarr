//! Inspect an imported character offline before choosing a combat model.
use retail_formulas::loadout::from_profile;

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1);
    let id = args
        .next()
        .and_then(|s| s.parse::<u16>().ok())
        .ok_or("Expected specialization ID and profile file")?;
    let path = args.next().ok_or("Expected profile file")?;
    if args.next().is_some() {
        return Err("Supply one profile per call".into());
    }
    let data = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let build = from_profile(id, &data)
        .map_err(|e| format!("Invalid or unsupported talent fields: {e:?}"))?;
    println!("tree\thero\tentry\trank\tspell\tname");
    for selected in build.active {
        let t = selected.talent();
        println!(
            "{}\t{}\t{}\t{}\t{}\t{}",
            t.tree,
            t.hero,
            t.entry,
            selected.rank(),
            t.spell,
            t.name
        );
    }
    Ok(())
}
