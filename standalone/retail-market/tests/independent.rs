//! An independent input must never inherit any part of a named control.
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    fs,
    path::{Path, PathBuf},
    process::Command,
};

const INPUTS: &str = "../../docs/gildra-engine/fury-rotation/hybrid/independent-market/inputs";
const KITS: &str =
    include_str!("../../../docs/gildra-engine/fury-rotation/hybrid/independent-gear/kits.json");
const MARKET: &str = "us-20261225-0018/1151/12500000";
const PINNED: &str = "../fury-poc/hero.simc";

struct Work(PathBuf);
impl Work {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("fury-import-{name}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn run(
        &self,
        name: &str,
        profiles: &[PathBuf],
        workers: &str,
        failure: Option<&str>,
    ) -> PathBuf {
        let out = self.0.join(name);
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_retail-market"));
        cmd.args([
            "plate",
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
        ])
        .arg(&profiles[0])
        .args([workers, "3", "634577", "8"])
        .arg(&out)
        .args(["--memory-mib", "192"]);
        for p in &profiles[1..] {
            cmd.arg("--also").arg(p);
        }
        let result = cmd.arg(MARKET).output().unwrap();
        assert_eq!(
            result.status.code(),
            Some(if failure.is_none() { 0 } else { 1 }),
            "{name} {result:?}"
        );
        assert_eq!(out.exists(), failure.is_none(), "{name}");
        if let Some(reason) = failure {
            assert!(
                String::from_utf8_lossy(&result.stderr).contains(reason),
                "{name} {result:?}"
            );
        }
        out
    }
}
impl Drop for Work {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn base() -> PathBuf {
    Path::new(INPUTS).join("Independent-81-human.simc")
}

fn read(out: &Path, file: &str) -> Value {
    serde_json::from_slice(&fs::read(out.join(file)).unwrap()).unwrap()
}

fn expect_stats(actor: &Value, stats: &[Value]) {
    let mut total = stats
        .iter()
        .map(|s| s.as_f64().unwrap())
        .collect::<Vec<_>>();
    total.insert(2, 0.);
    assert_eq!(actor["equipped_stats"], json!([total]));
}

#[test]
fn all_races_and_levels_keep_their_own_slots_weapons_and_predictions() {
    let root = Work::new("matrix");
    let cases = fs::read_to_string(base().with_file_name("cases.csv")).unwrap();
    let mut rows = cases
        .lines()
        .skip(1)
        .map(|row| row.split(',').map(str::to_owned).collect::<Vec<_>>())
        .collect::<Vec<_>>();
    assert_eq!(rows.len(), 16);
    let mut files = rows
        .iter()
        .map(|r| base().with_file_name(&r[0]))
        .collect::<Vec<_>>();
    // Change only name and race in a complete independent source. Keep
    // both factions on identical gear and talents to isolate their effects.
    for level in ["81", "90"] {
        // With the EU level-90 kit, one head makes Mag'har ranks two and
        // three equal. The joint success case uses the US kit at that level.
        let allied_source = if level == "81" { "human" } else { "tauren" };
        for (race, id, source) in [
            ("draenei", 11, "human"),
            ("dracthyr_horde", 16, "tauren"),
            ("dracthyr_alliance", 17, "tauren"),
            ("pandaren_alliance", 25, "pandaren"),
            ("pandaren_horde", 26, "pandaren"),
            ("kul_tiran", 32, "highmountain_tauren"),
            ("gnome", 7, "human"),
            ("orc", 2, "human"),
            ("troll", 8, "human"),
            ("dark_iron_dwarf", 12, allied_source),
            ("maghar_orc", 14, allied_source),
            ("nightborne", 27, "human"),
            ("haranir_horde", 20, "human"),
            ("haranir_alliance", 21, "human"),
            ("night_elf_day", 4, "human"),
            ("night_elf_night", 4, "human"),
        ] {
            assert_eq!(retail_formulas::fury::profile::race_id(race), Some(id));
            let mut row = rows
                .iter()
                .find(|r| r[1] == source && r[2] == level)
                .unwrap()
                .clone();
            let original = fs::read_to_string(base().with_file_name(&row[0])).unwrap();
            let identity = match race {
                "night_elf_day" => "night_elf\ntime_of_day=day",
                "night_elf_night" => "night_elf\ntime_of_day=night",
                _ => race,
            };
            let generated = original
                .replace(&format!("-{source}\""), &format!("-{race}\""))
                .replace(&format!("race={source}\n"), &format!("race={identity}\n"));
            row[0] = row[0].replace(source, race);
            row[1] = race.to_owned();
            row[5] = format!("{:x}", Sha256::digest(generated.as_bytes()));
            let file = root.0.join(&row[0]);
            fs::write(&file, generated).unwrap();
            files.push(file);
            rows.push(row);
        }
    }
    let kits: Value = serde_json::from_str(KITS).unwrap();
    let out = root.run("result", &files, "8", None);
    let summary = read(&out, "complete.json");
    let view_count = retail_market::catalog::Wearer::SUPPORTED.len();
    assert_eq!(summary["jobs"].as_array().unwrap().len(), view_count + 2);
    assert_eq!(summary["scope"], "fury_plain_head_chest");
    assert_eq!(summary["complete_market"], false);
    let allocation = read(&out, "resources.json");
    assert_eq!(allocation["preparations"], 1);
    assert_eq!(allocation["wearer_views"], view_count);
    let mut identities = BTreeMap::new();
    for (i, r) in rows.iter().enumerate() {
        let dir = out.join(i.to_string());
        let a = read(&dir, "actor.json");
        let kit = &kits[r[3].as_str()];
        let level = r[2].parse::<u8>().unwrap();
        assert!(identities
            .insert((r[1].as_str(), level), dir.clone())
            .is_none());
        assert_eq!(a["profile_sha256"], r[5]);
        assert_eq!(
            format!("{:x}", Sha256::digest(fs::read(&files[i]).unwrap())),
            r[5]
        );
        assert_eq!(a["level"], level);
        assert_eq!(a["race"], r[1]);
        assert_eq!(a["independent_profile"], true);
        assert_eq!(a["consumes_market_stock"], false);
        assert_eq!(a["empty_slots"], json!([]));
        assert_eq!(a["full_plate"], true);
        assert_eq!(a["gear_effects"], false);
        assert_eq!(a["excluded_omnium"], json!([]));
        expect_stats(&a, kit["stats"].as_array().unwrap());
        for hand in 0..2 {
            for j in 0..4 {
                assert_eq!(
                    a["weapons"][hand][j].as_f64(),
                    kit["weapons"][hand][j].as_f64()
                );
            }
            assert_eq!(a["weapon_dps"][hand], a["weapons"][hand][3]);
        }
        let mut slots = json!({});
        for item in a["owned_variants"].as_array().unwrap() {
            let k = &item["key"];
            slots[item["slot"].as_str().unwrap()] = json!(format!(
                "variant/{}/{}/{}",
                k["snapshot"].as_str().unwrap(),
                k["realm"],
                k["lot"]
            ));
        }
        assert_eq!(slots, kit["slots"]);
        let audit = read(&dir, "audit.json");
        assert_eq!(audit["scope"], "fury_plain_head_chest");
        let scores = read(&dir, "checked.json");
        let mut frozen = read(&dir, "frozen.json")["predictions"]
            .as_array()
            .unwrap()
            .iter()
            .map(|x| x["index"].as_u64().unwrap())
            .collect::<BTreeSet<_>>();
        frozen.insert(0);
        let ranked = scores["ranking"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v["index"].as_u64().unwrap())
            .collect::<BTreeSet<_>>();
        assert_eq!(frozen, ranked);
    }
    for level in [81, 90] {
        let scores = |race| read(&identities[&(race, level)], "checked.json");
        // On this budget no faction-locked lot can be purchased. Identical
        // passive effects must give identical paired rankings on equal input.
        assert_eq!(scores("dracthyr_alliance"), scores("dracthyr_horde"));
        assert_eq!(scores("pandaren_alliance"), scores("pandaren"));
        assert_eq!(scores("pandaren_horde"), scores("pandaren"));
        assert_eq!(scores("kul_tiran"), scores("highmountain_tauren"));
        assert_ne!(scores("draenei"), scores("human"));
        assert_ne!(scores("orc"), scores("troll"));
        assert_ne!(scores("maghar_orc"), scores("orc"));
        assert_ne!(scores("dark_iron_dwarf"), scores("maghar_orc"));
        assert_ne!(scores("nightborne"), scores("human"));
        assert_eq!(scores("haranir_horde"), scores("haranir_alliance"));
        assert_ne!(scores("haranir_horde"), scores("human"));
        assert_ne!(scores("troll"), scores("draenei"));
        assert_ne!(scores("night_elf_day"), scores("night_elf_night"));
        assert_ne!(scores("dracthyr_horde"), scores("tauren"));
    }
    for wearer in retail_market::catalog::Wearer::SUPPORTED {
        assert!(identities.keys().any(|&(race, level)| {
            retail_formulas::fury::profile::equipment_race(race) == wearer.race()
                && level == wearer.level()
        }));
    }
}

#[test]
fn optional_slots_and_swapped_hands_are_derived_from_the_remaining_receipts() {
    let root = Work::new("holes");
    let empty = ["back", "neck", "trinket1", "trinket2", "finger1", "finger2"];
    let file = root.0.join("partial.simc");
    let mut text = String::new();
    for line in fs::read_to_string(base()).unwrap().lines() {
        let (key, value) = line.split_once('=').unwrap();
        let k = match key {
            "main_hand" => "off_hand",
            "off_hand" => "main_hand",
            _ => key,
        };
        let v = if empty.contains(&key) { "empty" } else { value };
        text.push_str(&format!("{k}={v}\n"));
    }
    fs::write(&file, text).unwrap();
    let out = root.run("run", &[base(), file], "4", None);
    let a = read(&out, "0/actor.json");
    let b = read(&out, "1/actor.json");
    assert_eq!(read(&out, "resources.json")["wearer_views"], 1);
    assert_eq!(
        b["empty_slots"]
            .as_array()
            .unwrap()
            .iter()
            .map(|v| v.as_str().unwrap())
            .collect::<BTreeSet<_>>(),
        BTreeSet::from(empty)
    );
    assert_eq!(b["weapons"], json!([a["weapons"][1], a["weapons"][0]]));
    assert_eq!(b["owned_variants"].as_array().unwrap().len(), 10);
    let mut stats = [0; 6];
    for item in a["owned_variants"].as_array().unwrap() {
        if !empty.contains(&item["slot"].as_str().unwrap()) {
            for (i, s) in stats.iter_mut().enumerate() {
                *s += item["plain"]["stats"][i].as_i64().unwrap();
            }
        }
    }
    expect_stats(&b, json!(stats).as_array().unwrap());
}

#[test]
fn controls_and_independent_blood_elves_share_only_the_catalog_across_worker_counts() {
    let root = Work::new("mixed");
    let profiles = [
        PathBuf::from(PINNED),
        base().with_file_name("Independent-81-blood_elf.simc"),
    ];
    let a = root.run("single", &profiles, "1", None);
    let b = root.run("many", &profiles, "8", None);
    let summary = read(&a, "complete.json");
    assert_eq!(summary["scope"], "fury_plain_head_chest");
    assert_eq!(summary, read(&b, "complete.json"));
    assert_eq!(read(&a, "resources.json")["wearer_views"], 1);
    assert!(read(&a, "0/actor.json")
        .get("independent_profile")
        .is_none());
    assert_eq!(
        read(&a, "0/audit.json")["scope"],
        "elkardia_plain_head_chest"
    );
    assert_eq!(read(&a, "1/audit.json")["scope"], "fury_plain_head_chest");
    for i in ["0", "1"] {
        for entry in fs::read_dir(a.join(i)).unwrap() {
            let name = Path::new(i).join(entry.unwrap().file_name());
            assert_eq!(
                fs::read(a.join(&name)).unwrap(),
                fs::read(b.join(name)).unwrap()
            );
        }
    }
}

#[test]
fn incomplete_or_unverified_gear_rejects_the_whole_batch_before_output() {
    let root = Work::new("invalid");
    let s = fs::read_to_string(base()).unwrap();
    let row = |slot: &str| s.lines().find(|line| line.starts_with(slot)).unwrap();
    for (i, case) in [
        s.replace(row("head="), "head=empty"),
        s.replace(row("back="), ""),
        s.replace(row("head="), "head=variant/eu-20261224/1403/1"),
        s.replace(row("head="), &row("chest=").replace("chest=", "head=")),
        s.replace(
            row("finger1="),
            &row("finger2=").replace("finger2=", "finger1="),
        ),
        s.replace("race=human", "race=orcish"),
        s.replace("race=human", "race=orc\ntime_of_day=day"),
        s.replace("race=human", "race=troll\ntime_of_day=night"),
        s.replace("race=human", "race=dark_iron_dwarf\ntime_of_day=day"),
        s.replace("race=human", "race=maghar_orc\ntime_of_day=night"),
        s.replace("race=human", "race=nightborne\ntime_of_day=day"),
        s.replace("race=human", "race=haranir_horde\ntime_of_day=day"),
        s.replace("race=human", "race=haranir_alliance\ntime_of_day=day"),
        s.replace("race=human", "race=night_elf"),
        s.replace("race=human", "race=night_elf\ntime_of_day=dawn"),
        s.replace("race=human", "race=night_elf_day"),
        s.replace("race=human", "race=dracthyr"),
        s.replace("race=human", "race=pandaren_neutral"),
        s.replace("race=human", "race=lightforged_draenei"),
        s.replace("race=human", "race=kul_tiran")
            .replace("level=81", "level=80"),
        s.replace("level=81", "level=82"),
        s.replace("Independent-81-human", "Fury81"),
        fs::read_to_string(PINNED)
            .unwrap()
            .replace("Fury81", "Independent"),
    ]
    .into_iter()
    .enumerate()
    {
        let file = root.0.join(format!("{i}.simc"));
        assert_ne!(case, s);
        fs::write(&file, case).unwrap();
        root.run(&format!("reject{i}"), &[base(), file], "2", Some("Error:"));
    }

    // Real faction-locked chest lots have no supported stat conversion.
    // Only the matching faction may reach conversion. Opposite and
    // unspecified factions must stop at the racial mask first.
    for (lot, permitted, forbidden, horde_check, alliance_check) in [
        (
            "us-20261225-0018/1151/1860690583",
            "dracthyr_alliance",
            "dracthyr_horde",
            "race",
            "stat_conversion",
        ),
        (
            "eu-20261224/1403/1288355815",
            "pandaren_horde",
            "pandaren_alliance",
            "stat_conversion",
            "race",
        ),
    ] {
        for (race, reason) in [
            (permitted, "stat_conversion"),
            (forbidden, "race"),
            ("orc", horde_check),
            ("troll", horde_check),
            ("maghar_orc", horde_check),
            ("dark_iron_dwarf", alliance_check),
            ("nightborne", horde_check),
            ("haranir_horde", horde_check),
            ("haranir_alliance", alliance_check),
            ("pandaren", "race"),
        ] {
            let file = root.0.join(format!("{race}.simc"));
            fs::write(
                &file,
                s.replace("race=human", &format!("race={race}"))
                    .replace(row("chest="), &format!("chest=variant/{lot}")),
            )
            .unwrap();
            root.run(
                "restricted",
                &[base(), file],
                "2",
                Some(&format!("profile 1 chest {lot}: {reason}")),
            );
        }
    }
}
