//! Inspect an imported character offline before choosing a combat model.
use retail_formulas::loadout::{from_profile, from_simc_profile};

fn main() -> Result<(), String> {
    let mut args = std::env::args().skip(1).peekable();
    let archive = args.peek().is_some_and(|s| s == "--simc-archive");
    if archive {
        args.next();
    }
    let gaps = args.peek().is_some_and(|s| s == "--gaps");
    if gaps {
        args.next();
    }
    let id = args
        .next()
        .and_then(|s| s.parse::<u16>().ok())
        .ok_or("Expected specialization ID and profile file")?;
    let path = args.next().ok_or("Expected profile file")?;
    if args.next().is_some() {
        return Err("Supply one profile per call".into());
    }
    let data = std::fs::read_to_string(path).map_err(|e| e.to_string())?;
    let build = if archive {
        from_simc_profile(id, &data)
    } else {
        from_profile(id, &data)
    }
    .map_err(|e| format!("Invalid or unsupported talent fields: {e:?}"))?;
    if build.padding_delta != 0 {
        eprintln!("Archive padding delta (bits): {}", build.padding_delta);
    }
    if gaps {
        let coverage = match id {
            72 => retail_formulas::fury::controlled::rage::SlayerTalents::coverage(&build),
            254 => retail_formulas::marks::Sentinel::coverage(&build),
            _ => return Err("No node audit for this specialization".into()),
        };
        println!("status\ttree\tentry\trank\tname");
        for id in coverage.missing {
            let t = retail_formulas::talent(id).ok_or("Unknown required entry")?;
            println!("missing\t{}\t{id}\t0\t{}", t.tree, t.name);
        }
        for item in build.active {
            let t = item.talent();
            if coverage.unsupported.contains(&t.entry) {
                println!(
                    "unsupported\t{}\t{}\t{}\t{}",
                    t.tree,
                    t.entry,
                    item.rank(),
                    t.name
                );
            }
        }
        return Ok(());
    }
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
