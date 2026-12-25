use retail_formulas::{loadout, market_rank::Profile};
use std::io::{self, BufRead, Write};

fn main() {
    let mut profile = None;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut fields = line.split_whitespace();
        let tag = fields.next().unwrap();
        if tag == "profile" {
            let id = fields.next().unwrap().parse().unwrap();
            let race = fields.next().unwrap().parse().unwrap();
            let talents = loadout::decode_simc(id, fields.next().unwrap()).expect("invalid actor");
            profile = Some(Profile::new(id, race, &talents).expect("unsupported actor"));
            continue;
        }
        let p = profile.expect("missing profile");
        if tag == "trial" {
            let totals = std::array::from_fn(|_| fields.next().unwrap().parse().unwrap());
            assert!(fields.next().is_none());
            writeln!(out, "{}", p.priority(&totals).unwrap()).unwrap();
        } else {
            let mut row: Vec<_> = line.split_whitespace().map(str::to_owned).collect();
            if row[7] == "2" && matches!(row[2].as_str(), "MAIN_HAND" | "OFF_HAND") {
                let mut stats = std::array::from_fn(|i| row[11 + i].parse().unwrap());
                p.apply_oil(row[2] == "OFF_HAND", &mut stats);
                for (dst, v) in row[11..57].iter_mut().zip(stats) {
                    *dst = v.to_string();
                }
            }
            writeln!(out, "{}", row.join(" ")).unwrap();
        }
    }
}
