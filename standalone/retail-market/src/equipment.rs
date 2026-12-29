//! Resolve existing, independently owned copies of ordinary variants. An
//! archive reference identifies the exact physical item, not an instruction
//! to purchase a lot. Resolve all changes before scoring or writing output.
use crate::{
    catalog::{Catalog, Decision, Wearer},
    dbc::Tables,
    intake::{self, Plain, SLOT_NAMES},
    levels::Levels,
    reservations::Plan,
    snapshot::{Auction, Item},
};
use retail_formulas::{
    fury::profile::{Control, Piece, ProfileInput, StaticProfile},
    hybrid::NativeConversion,
    stock::Weapon,
};
use serde::Serialize;
use std::{
    collections::{BTreeMap, BTreeSet},
    path::Path,
};

#[derive(Clone, Debug, Serialize)]
struct Key {
    snapshot: String,
    realm: u32,
    lot: u64,
}

impl Key {
    fn parse(text: &str) -> Result<Self, &'static str> {
        let mut parts = text.split('/');
        if parts.next() != Some("variant") {
            return Err("unsupported equipped item, expected variant/capture/realm/lot");
        }
        let name = parts.next().ok_or("missing capture")?;
        let realm = parts
            .next()
            .and_then(|v| v.parse().ok())
            .ok_or("invalid realm")?;
        let lot = parts
            .next()
            .and_then(|v| v.parse().ok())
            .ok_or("invalid lot")?;
        if name.is_empty()
            || name.len() > 64
            || !name.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'-')
            || realm == 0
            || lot == 0
            || format!("variant/{name}/{realm}/{lot}") != text
        {
            return Err("invalid equipped variant");
        }
        Ok(Self {
            snapshot: name.to_owned(),
            realm,
            lot,
        })
    }
}

pub struct Request {
    input: ProfileInput,
    independent: bool,
    wearer: Wearer,
    keys: BTreeMap<&'static str, Key>,
}

impl Request {
    pub fn parse(source: &str, exclude_omnium: bool) -> Result<Self, String> {
        // A named control may retain verified export rows. An independent
        // profile must authenticate every nonempty slot against an archive.
        // Never retry a rejected control as a new profile.
        let control = Control::identify(source);
        let input = match control {
            Some(control) => control.prepare_profile(source),
            None => ProfileInput::parse_independent(source),
        }
        .map_err(|why| format!("{why:?}"))?;
        if !input.excluded_omnium().is_empty() && !exclude_omnium {
            return Err(
                "unsupported Omnium effects, use --exclude-omnium for a stat-only comparison"
                    .into(),
            );
        }
        let (race, level) = input.identity();
        let wearer = Wearer::for_identity(race, level)?;
        let mut keys = BTreeMap::new();
        for (slot, text) in input.changes() {
            keys.insert(
                slot,
                Key::parse(text).map_err(|why| format!("{slot}: {why}"))?,
            );
        }
        Ok(Self {
            input,
            independent: control.is_none(),
            wearer,
            keys,
        })
    }

    pub fn wearer(&self) -> Wearer {
        self.wearer
    }
    pub fn changed(&self) -> bool {
        !self.keys.is_empty()
    }
}

#[derive(Serialize)]
pub struct Source {
    slot: &'static str,
    key: Key,
    region: String,
    digest: String,
    item: Item,
    plain: Plain,
}

impl Source {
    pub fn slot(&self) -> &'static str {
        self.slot
    }

    fn piece(&self) -> Piece {
        Piece {
            stats: self.plain.stats,
            weapon: self.plain.weapon.map(|(min, max, speed, dps)| Weapon {
                min: min.into(),
                max: max.into(),
                speed,
                dps,
            }),
        }
    }
}

pub struct Resolved {
    pub independent: bool,
    pub actor: StaticProfile,
    pub sources: Vec<Source>,
}

fn check(
    auction: &Auction,
    rule: Decision,
    wearer: Wearer,
    slot: &str,
    db: &Tables,
    levels: &Levels,
) -> Result<Plain, &'static str> {
    let rule = rule?;
    let bit = SLOT_NAMES
        .iter()
        .position(|&s| s == slot)
        .ok_or("unknown slot")?;
    if rule.slots & (1 << bit) == 0 {
        return Err("wrong slot");
    }
    if auction.quantity != 1 {
        return Err("unverified quantity");
    }
    let conversion = NativeConversion::for_spec(72).ok_or("unknown spec")?;
    intake::resolve(db, levels, &auction.item, rule, conversion, wearer.level())
}

/// Plan for the same ordered set of requests with Plan::for_equipment.
/// Each distinct source file is read once in a serial preflight, before
/// the normal market queue. Only the requested variants survive a scan.
pub fn resolve_all(
    requests: Vec<Request>,
    fixtures: &Path,
    db: &Tables,
    levels: &Levels,
    plan: &Plan,
) -> Result<Vec<Resolved>, String> {
    plan.check_equipment(requests.iter().map(|r| (r.wearer(), r.changed())))?;
    let mut scans = BTreeMap::new();
    for (i, request) in requests.iter().enumerate() {
        for (&slot, key) in &request.keys {
            plan.check_source(&key.snapshot, key.realm)?;
            scans
                .entry((key.snapshot.as_str(), key.realm))
                .or_insert_with(BTreeMap::new)
                .entry(key.lot)
                .or_insert_with(Vec::new)
                .push((i, slot));
        }
    }
    let mut batches = Vec::new();
    for ((snapshot, realm), mut wanted) in scans {
        let catalog = Catalog::load(fixtures, snapshot)?;
        let (receipt, matches) =
            catalog.collect_owned(realm, Vec::new(), |matched, auction, rules| {
                if let Some(targets) = wanted.remove(&auction.id) {
                    let decisions = targets
                        .into_iter()
                        .map(|(i, slot)| (i, slot, rules.decision(requests[i].wearer)))
                        .collect::<Vec<_>>();
                    matched.push((auction, decisions));
                }
            })?;
        if let Some((id, _)) = wanted.first_key_value() {
            return Err(format!("missing equipped variant {snapshot}/{realm}/{id}"));
        }
        batches.push((snapshot, realm, receipt, matches));
    }
    // Hold only requested lots (at most 16 per profile). The optional extra
    // level table shares the serial source scratch space with archive decoding.
    let mut resolved: Vec<_> = (0..requests.len()).map(|_| BTreeMap::new()).collect();
    let mut extra = None;
    for (snapshot, realm, receipt, matches) in batches {
        for (auction, targets) in matches {
            for (i, slot, rule) in targets {
                let wearer = requests[i].wearer;
                let resolve = |table: &Levels| check(&auction, rule, wearer, slot, db, table);
                let plain = match resolve(levels) {
                    // A veto or an unsupported variant must never be retried.
                    Err("level_unknown") => resolve(match &extra {
                        Some(table) => table,
                        None => extra.insert(levels.owned()?),
                    }),
                    result => result,
                }
                .map_err(|why| {
                    format!(
                        "profile {i} {slot} {snapshot}/{realm}/{}: {why}",
                        auction.id
                    )
                })?;
                resolved[i].insert(
                    slot,
                    Source {
                        slot,
                        key: requests[i].keys[slot].clone(),
                        region: receipt.region.clone(),
                        digest: receipt.digest.clone(),
                        item: auction.item.clone(),
                        plain,
                    },
                );
            }
        }
    }
    requests
        .into_iter()
        .zip(resolved)
        .map(|(request, by_slot)| {
            let mut seen = BTreeSet::new();
            for source in by_slot.values() {
                if !seen.insert((&source.region, source.key.realm, source.key.lot)) {
                    return Err("one source lot cannot supply two equipped slots".into());
                }
            }
            let actor = request
                .input
                .resolve(|slot, _| by_slot.get(slot).map(Source::piece))
                .map_err(|why| format!("{why:?}"))?;
            if Wearer::from_profile(&actor)? != request.wearer {
                return Err("equipped wearer changed".into());
            }
            Ok(Resolved {
                independent: request.independent,
                actor,
                sources: by_slot.into_values().collect(),
            })
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{dbc, levels};
    use std::sync::OnceLock;
    const FILES: [&str; 3] = [
        include_str!("../../fury-poc/hero.simc"),
        include_str!("../../fury-poc/inputs/MID1.simc"),
        include_str!("../../fury-poc/inputs/MID2.simc"),
    ];
    const US: &str = "us-20261225/1151";
    fn change(text: &str, slot: &str, key: &str) -> String {
        let old = text
            .lines()
            .find(|line| line.split_once('=').unwrap().0 == slot)
            .unwrap();
        text.replace(old, &format!("{slot}=variant/{key}"))
    }
    fn resolve(rows: &[&str]) -> Result<Vec<Resolved>, String> {
        static TABLES: OnceLock<(Tables, Levels)> = OnceLock::new();
        let data = Path::new("data");
        let (db, levels) =
            TABLES.get_or_init(|| (dbc::load(data).unwrap(), levels::load(data).unwrap()));
        let requests = rows
            .iter()
            .map(|text| Request::parse(text, true))
            .collect::<Result<Vec<_>, _>>()?;
        let wearers = requests.iter().map(Request::wearer).collect::<Vec<_>>();
        let flags = requests.iter().map(Request::changed).collect::<Vec<_>>();
        let plan = Plan::for_equipment(
            &vec![("us-20261225", 1151, 0); rows.len()],
            &wearers,
            &flags,
            false,
            2,
            160 << 20,
        )?;
        resolve_all(
            requests,
            Path::new("../../apps/web/tests/auction/completion/fixtures"),
            db,
            levels,
            &plan,
        )
    }

    #[test]
    fn canonical_references_only_and_no_implicit_effect_exclusion() {
        for value in [
            "variant/x/1/1/",
            "variant/../1/2",
            "variant//1/2",
            "variant/x/1/0",
            "variant/x/0/1",
            "variant/x/1/-1",
            "variant/x/1/01",
            "variant/x/+1/1",
            "variant/x/1/1/2",
            "variant/x/1/1,enchant_id=12",
            "head/x/1/1",
            "variant/x/4294967296/1",
            "variant/x/1/18446744073709551616",
        ] {
            assert!(Key::parse(value).is_err(), "{value}");
        }
        let p = change(FILES[2], "head", "us-20261225/1151/1859362742");
        assert!(Request::parse(&p, false).is_err());
        let r = Request::parse(&p, true).unwrap();
        assert_eq!(r.wearer(), Wearer::Dwarf90);
        assert!(r.changed());
        assert!(!Request::parse(FILES[0], false).unwrap().changed());
        assert!(Request::parse(&p.replace("variant/", ""), true).is_err());
    }

    #[test]
    fn every_resolved_row_and_wearer_must_pass() {
        for (slot, reference, reason) in [
            (
                "head",
                "missing/1151/1859362742",
                "unknown equipment source",
            ),
            (
                "head",
                "us-20261225/1151/999999999",
                "missing equipped variant",
            ),
            ("chest", "us-20261225/1151/1859362742", "wrong slot"),
            ("head", "us-20261225/1151/1861338029", "required_level"),
            (
                "chest",
                "us-20261225/1151/1861089309",
                "effect_or_constraint",
            ),
            ("head", "us-20261225/1151/1858251959", "level_disagreement"),
        ] {
            let bad = change(FILES[0], slot, reference);
            let e = resolve(&[FILES[1], &bad]).err().unwrap();
            assert!(e.contains(reason), "{reference} {e}");
        }
        let high = change(FILES[1], "head", "us-20261225/1151/1861338029");
        let low = change(FILES[0], "head", "us-20261225/1151/1861338029");
        assert!(resolve(&[&high]).is_ok());
        assert!(resolve(&[&high, &low])
            .err()
            .unwrap()
            .contains("required_level"));
        let finger = change(FILES[0], "finger1", "us-20261225/1151/1860010139");
        for name in ["us-20261225", "us-20261225-0018"] {
            let duplicate = change(&finger, "finger2", &format!("{name}/1151/1860010139"));
            let e = resolve(&[&duplicate]).err().unwrap();
            assert!(e.contains("two equipped slots"), "{name} {e}");
        }
    }

    #[test]
    fn all_sixteen_slots_and_both_hands_survive_two_source_scans() {
        // Gear wire order. Each expected contribution comes from the
        // earlier lot-level audit, before this profile importer existed.
        let us = [
            (1859362742, [17, 42, 0, 0, 21, 12]),
            (1288352045, [3, 0, 3, 3, 0, 0]),
            (1858294846, [0, 112, 0, 0, 0, 0]),
            (1860918173, [9, 32, 0, 10, 8, 0]),
            (1860761290, [12, 30, 10, 0, 0, 13]),
            (1861371922, [11, 33, 0, 14, 8, 0]),
            (1858284465, [0, 102, 0, 0, 0, 0]),
            (1858291300, [0, 82, 0, 0, 0, 0]),
            (1861931176, [22, 32, 0, 0, 0, 0]),
            (1860010139, [9, 0, 7, 12, 0, 0]),
            (1860761347, [4, 0, 0, 5, 0, 3]),
            (1290558940, [0, 0, 6, 0, 0, 0]),
            (1290741420, [4, 0, 3, 0, 0, 4]),
            (1858283337, [0, 29, 0, 0, 0, 0]),
            (1861116089, [17, 0, 19, 14, 0, 0]),
            (1858989463, [6, 0, 0, 0, 0, 0]),
        ];
        let files = FILES.map(|s| {
            let mut input = s.to_owned();
            for (slot, (id, _)) in SLOT_NAMES.into_iter().zip(us) {
                let name = if id < 1500000000 {
                    "eu-20261224/1403"
                } else {
                    US
                };
                input = change(&input, slot, &format!("{name}/{id}"));
            }
            input
        });
        let result = resolve(&[&files[0], &files[1], &files[2], FILES[0]]).unwrap();
        assert_eq!(result.len(), 4);
        assert!(result[3].sources.is_empty());
        assert_eq!(result[3].actor.candidate().items[0].strength, 277.);
        for (i, p) in result[..3].iter().enumerate() {
            assert_eq!(p.sources.len(), 16);
            let c = p.actor.candidate();
            assert_eq!(c.race, ["blood_elf", "pandaren", "dwarf"][i]);
            let mut total = [0u32; 6];
            for (name, (lot, row)) in SLOT_NAMES.into_iter().zip(us) {
                let source = p.sources.iter().find(|s| s.slot == name).unwrap();
                assert_eq!(source.key.lot, lot as u64);
                assert_eq!(source.plain.stats, row);
                assert_eq!(source.digest.len(), 64);
                for (v, n) in total.iter_mut().zip(row) {
                    *v += n;
                }
            }
            let s = c.items[0];
            assert_eq!(s.bonus_armor, 0.);
            let [crit, h, m, v] = s.ratings;
            assert_eq!([s.strength, s.armor, crit, h, m, v], total.map(f64::from));
            assert_eq!(
                c.weapons.map(|w| [w.min, w.max, w.speed, w.dps]),
                [
                    [39., 51., 3.6, 12.569640159606934],
                    [8., 11., 2.6, 3.6013100147247314]
                ]
            );
        }
    }
}

#[cfg(test)]
mod contract {
    use super::*;
    use crate::{dbc, levels};
    use Wearer::{BloodElf81, Dwarf90, Pandaren90};

    const JOB: (&str, u32, u64) = ("us-20261225", 1151, 0);
    const LIMIT: usize = 160 << 20;
    const HERO: &str = include_str!("../../fury-poc/hero.simc");
    const MID: &str = include_str!("../../fury-poc/inputs/MID1.simc");

    #[test]
    fn every_funded_order_rejects_all_single_position_changes_and_wrong_lengths() {
        let entry = |n: usize| (Wearer::ALL[n / 2], n % 2 == 1);
        let mut totals = [0; 3];
        for n in 1..=4 {
            let jobs = vec![JOB; 2 * n];
            for mut key in 0..6usize.pow(n as u32) {
                let mut shape = (0..n)
                    .map(|_| {
                        let row = entry(key % 6);
                        key /= 6;
                        row
                    })
                    .collect::<Vec<_>>();
                let (party, flags): (Vec<_>, Vec<_>) = shape.iter().copied().unzip();
                let plan = Plan::for_equipment(&jobs, &party, &flags, true, 2, LIMIT).unwrap();
                let accepted =
                    |r: &[(Wearer, bool)]| plan.check_equipment(r.iter().copied()).is_ok();
                assert!(accepted(&shape));
                totals[0] += 1;
                for i in 0..n {
                    let before = shape[i];
                    for replacement in (0..6).map(entry).filter(|x| *x != before) {
                        shape[i] = replacement;
                        assert!(!accepted(&shape));
                        totals[1] += 1;
                    }
                    shape[i] = before;
                }
                assert!(!accepted(&shape[1..]));
                shape.push(shape[0]);
                assert!(!accepted(&shape));
                totals[2] += 2;
            }
        }
        assert_eq!(totals, [1554, 29550, 3108]);
    }

    #[test]
    fn legacy_reservations_support_only_the_funded_unchanged_profiles() {
        let elf = (BloodElf81, false);
        let legacy = Plan::new(&[JOB; 4], 2, false, 1, LIMIT).unwrap();
        legacy.check_equipment([elf, elf].into_iter()).unwrap();
        assert!(legacy.check_equipment([elf; 4].into_iter()).is_err());
        assert!(legacy
            .check_equipment([elf, (BloodElf81, true)].into_iter())
            .is_err());
        let party = Plan::for_party(&[JOB; 4], &[Dwarf90, Pandaren90], true, 1, LIMIT).unwrap();
        let dwarf = (Dwarf90, false);
        let panda = (Pandaren90, false);
        party.check_equipment([dwarf, panda].into_iter()).unwrap();
        assert!(party.check_equipment([panda, dwarf].into_iter()).is_err());
        assert!(party
            .check_equipment([dwarf, (Pandaren90, true)].into_iter())
            .is_err());
    }

    #[test]
    fn mismatches_stop_before_source_checks_and_fixture_access() {
        let data = Path::new("data");
        let db = dbc::load(data).unwrap();
        let levels = levels::load(data).unwrap();
        let run = |plan: &Plan, rows: &[&str]| {
            let requests = rows
                .iter()
                .map(|s| Request::parse(s, false).unwrap())
                .collect();
            resolve_all(requests, Path::new("missing-fixtures"), &db, &levels, plan)
                .map(|v| v.len())
        };
        let plan = |wearers: &[Wearer], flags: &[bool]| {
            Plan::for_equipment(&[JOB; 2], wearers, flags, true, 1, LIMIT).unwrap()
        };
        let base = plan(&[BloodElf81], &[false]);
        let changed = plan(&[BloodElf81], &[true]);
        let both = plan(&[BloodElf81; 2], &[true, false]);
        let old = HERO.lines().find(|line| line.starts_with("head=")).unwrap();
        let alternate = HERO.replace(old, "head=variant/unknown/1151/1859362742");
        let mismatch = Err("equipment requests do not match reserved profiles".to_owned());
        assert_eq!(run(&base, &[HERO]), Ok(1));
        assert_eq!(run(&base, &[]), mismatch);
        assert_eq!(run(&base, &[HERO, HERO]), mismatch);
        assert_eq!(run(&base, &[MID]), mismatch);
        assert_eq!(run(&base, &[&alternate]), mismatch);
        assert_eq!(run(&changed, &[HERO]), mismatch);
        assert_eq!(run(&both, &[HERO, &alternate]), mismatch);
        assert_eq!(
            run(&both, &[&alternate, HERO]),
            Err("unknown equipment source unknown/1151".into())
        );
    }
}

#[cfg(test)]
mod coverage {
    use super::*;
    use crate::{dbc, levels};

    #[test]
    #[ignore = "read all pinned captures twice"]
    fn owned_and_purchase_decisions_for_every_row() {
        let data = Path::new("data");
        let db = dbc::load(data).unwrap();
        let base = levels::load(data).unwrap();
        let extra = base.owned().unwrap();
        let root = Path::new("../../apps/web/tests/auction/completion/fixtures");
        let pins: BTreeMap<String, serde_json::Value> =
            serde_json::from_str(include_str!("../captures.json")).unwrap();
        let mut total = 0;
        for name in pins.keys() {
            let catalog = Catalog::load(root, name).unwrap();
            let manifest: serde_json::Value = serde_json::from_slice(
                &std::fs::read(root.join(name).join("manifest.json")).unwrap(),
            )
            .unwrap();
            for entry in manifest["files"].as_array().unwrap() {
                let Some(id) = entry["id"].as_u64() else {
                    continue;
                };
                let realm = u32::try_from(id).unwrap();
                let (receipt, rows) = catalog
                    .collect_all(realm, intake::MAX_COPPER, Vec::new(), |v, a, r| {
                        v.push((a.id, r))
                    })
                    .unwrap();
                let mut purchases = rows.into_iter();
                let mut counts = [[0usize; 5]; 3];
                let mut reasons: [BTreeMap<&str, usize>; 3] =
                    std::array::from_fn(|_| BTreeMap::new());
                let mut samples = BTreeSet::new();
                let (owned, ()) = catalog.collect_owned(realm, (), |_, a, rules| {
                    let rules = rules.all();
                    let (lot, offers) = purchases.next().unwrap();
                    assert_eq!(a.id, lot);
                    let expensive = a.buyout.is_some_and(|p| p > intake::MAX_COPPER);
                    let expected = match a.buyout {
                        _ if a.item.is_pet() => [Err("pet"); 3],
                        None => [Err("bid_only"); 3],
                        Some(_) if expensive => [Err("over_budget"); 3],
                        _ => rules,
                    };
                    assert_eq!(offers, expected);
                    for w in Wearer::ALL {
                        let j = w.index();
                        let r = rules[j];
                        let slot = r.map(|rule| SLOT_NAMES[rule.slots.trailing_zeros() as usize]).unwrap_or("");
                        let result = check(&a, r, w, slot, &db, &base);
                        let supplemental = matches!(result, Err("level_unknown"));
                        let resolved = if supplemental {
                            check(&a, r, w, slot, &db, &extra)
                        } else { result };
                        counts[j][0]+=1;
                        counts[j][1]+=usize::from(expensive);
                        let key = match resolved {
                            Ok(plain) => {
                                counts[j][if !expensive {2} else if supplemental {4} else {3}]+=1;
                                if expensive && j==0 && samples.insert((slot,supplemental)) {
                                    println!("EXAMPLE {name} {realm} {} {} {} {slot} {supplemental} {plain:?}",a.id,a.item.id,a.buyout.unwrap());
                                }
                                "accepted"
                            }
                            Err(why) => why
                        };
                        if expensive {
                            *reasons[j].entry(key).or_default()+=1;
                        }
                    }
                }).unwrap();
                assert_eq!(owned, receipt);
                assert_eq!(purchases.len(), 0);
                total += owned.rows;
                for (j, [rows, high, regular, known, added]) in counts.into_iter().enumerate() {
                    assert_eq!(rows, owned.rows);
                    assert_eq!(reasons[j].values().sum::<usize>(), high);
                    let wearer = Wearer::ALL[j];
                    println!(
                        "OWNED {name},{realm},{wearer:?},{rows},{high},{regular},{known},{added}"
                    );
                    for (why, n) in &reasons[j] {
                        println!("REASON {name},{realm},{wearer:?},{why},{n}");
                    }
                }
            }
        }
        assert_eq!(total, 428_022);
    }
}

#[cfg(test)]
mod owned_price {
    use super::*;
    use crate::{dbc, levels};

    #[test]
    fn zero_budget_accepts_owned_armor_and_weapon_and_keeps_real_stock() {
        let data = Path::new("data");
        let db = dbc::load(data).unwrap();
        let levels = levels::load(data).unwrap();
        let fixtures = Path::new("../../apps/web/tests/auction/completion/fixtures");
        let job = ("us-20261225", 1151, 0);
        let files = [
            include_str!("../../fury-poc/hero.simc"),
            include_str!("../../fury-poc/inputs/MID1.simc"),
            include_str!("../../fury-poc/inputs/MID2.simc"),
        ];
        let requests = files.map(|text| {
            let mut profile = text.to_owned();
            for (slot, lot) in [
                ("head", 1857941967),
                ("chest", 1859348342),
                ("main_hand", 1857938920),
            ] {
                let prior = text
                    .lines()
                    .find(|line| line.split_once('=').unwrap().0 == slot)
                    .unwrap();
                profile = profile.replace(prior, &format!("{slot}=variant/us-20261225/1151/{lot}"));
            }
            Request::parse(&profile, true).unwrap()
        });
        let plan =
            Plan::for_equipment(&[job; 3], &Wearer::ALL, &[true; 3], false, 1, 160 << 20).unwrap();
        let result = resolve_all(Vec::from(requests), fixtures, &db, &levels, &plan).unwrap();
        assert_eq!(result.len(), 3);
        for actor in result {
            assert_eq!(actor.sources.len(), 3);
            let source = |name| actor.sources.iter().find(|s| s.slot == name).unwrap();
            let head = source("head");
            let chest = source("chest");
            assert_eq!(head.plain.stats, [5, 14, 5, 4, 0, 0]);
            assert_eq!(chest.plain.stats, [3, 16, 5, 5, 0, 0]);
            assert_eq!(levels.check(&head.item, 16), Err("level_unknown"));
            assert!(levels.check(&chest.item, 13).is_ok());
            let w = actor.actor.candidate().weapons[0];
            assert_eq!(
                [w.min, w.max, w.speed, w.dps],
                [9., 20., 3.6, 4.17126989364624]
            );
        }
        let catalog = Catalog::load(fixtures, job.0).unwrap();
        for cap in [0, intake::MAX_COPPER] {
            let (_, n) = catalog
                .collect_all(job.1, cap, 0, |n, a, r| {
                    if matches!(a.id, 1857941967 | 1859348342 | 1857938920) {
                        assert!(a.buyout.unwrap() > intake::MAX_COPPER);
                        assert_eq!(r, [Err("over_budget"); 3]);
                        *n += 1;
                    }
                })
                .unwrap();
            assert_eq!(n, 3);
        }
    }
}
