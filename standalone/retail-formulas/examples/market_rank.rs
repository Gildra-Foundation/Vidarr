use retail_formulas::{
    loadout,
    market_rank::{PotionResponse, Profile},
};
use std::io::{self, BufRead, Write};

fn main() {
    let mut profile = None;
    let mut baseline = None;
    let mut response: Option<PotionResponse> = None;
    let mut out = io::BufWriter::new(io::stdout().lock());
    for line in io::stdin().lock().lines() {
        let line = line.unwrap();
        let mut fields = line.split_whitespace();
        let tag = fields.next().unwrap();
        if tag == "profile" {
            let id = fields.next().unwrap().parse().unwrap();
            let race = fields.next().unwrap().parse().unwrap();
            let talents = loadout::decode_simc(id, fields.next().unwrap()).expect("invalid actor");
            baseline = None;
            response = None;
            profile = Some(Profile::new(id, race, &talents).expect("unsupported actor"));
            continue;
        }
        let p = profile.expect("missing profile");
        if tag == "potion" {
            let mut ratings = || std::array::from_fn(|_| fields.next().unwrap().parse().unwrap());
            let (base, before, after) = (ratings(), ratings(), ratings());
            let factor = fields.next().unwrap().parse().unwrap();
            assert!(fields.next().is_none() && response.is_none());
            response = Some(
                PotionResponse::new(
                    baseline.as_ref().expect("missing gear"),
                    base,
                    before,
                    after,
                    factor,
                )
                .unwrap(),
            );
        } else if tag == "trial" {
            let totals = std::array::from_fn(|_| fields.next().unwrap().parse().unwrap());
            assert!(fields.next().is_none());
            baseline.get_or_insert(totals);
            let multiplier = response.and_then(|r| r.multiplier(&totals)).unwrap_or(1.);
            writeln!(out, "{}", p.priority(&totals).unwrap() * multiplier).unwrap();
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
