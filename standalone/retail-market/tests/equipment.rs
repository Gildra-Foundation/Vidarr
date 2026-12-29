//! A purchased variant on one pass must have exactly the same absolute
//! estimate when used as equipped on the next, even with no buying power.
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};

struct Work(PathBuf);
impl Work {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("fury-owned-{name}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Work {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

const FULL: &str = "us-20261225/1151/12500000";
const ZERO: &str = "us-20261225/1151/0";
const PROFILES: [&str; 3] = [
    "../fury-poc/hero.simc",
    "../fury-poc/inputs/MID1.simc",
    "../fury-poc/inputs/MID2.simc",
];
const HEAD: u64 = 1859362742;
const CHEST: u64 = 1860918173;

fn row(path: &Path, name: &str) -> Value {
    serde_json::from_slice(&fs::read(path.join(name)).unwrap()).unwrap()
}
fn run(out: &Path, mode: &str, profiles: &[PathBuf], jobs: &[&str], ok: bool) {
    let mut cmd = Command::new(env!("CARGO_BIN_EXE_retail-market"));
    cmd.args([
        mode,
        "data",
        "../../apps/web/tests/auction/completion/fixtures",
    ])
    .arg(&profiles[0])
    .args(["4", "2", "131131", "8"])
    .arg(out)
    .arg("--exclude-omnium");
    for p in &profiles[1..] {
        cmd.arg("--also").arg(p);
    }
    let result = cmd.args(jobs).output().unwrap();
    assert_eq!(
        result.status.code(),
        Some(if ok { 0 } else { 1 }),
        "{result:?}"
    );
    assert_eq!(out.exists(), ok);
}
fn edit(text: &str, slot: &str, id: u64) -> String {
    let old = text
        .lines()
        .find(|line| line.starts_with(&format!("{slot}=")))
        .unwrap();
    text.replace(old, &format!("{slot}=variant/us-20261225/1151/{id}"))
}

#[test]
fn original_purchase_and_reequipped_variant_match_for_every_wearer() {
    let root = Work::new("roundtrip");
    let market = root.0.join("original");
    run(
        &market,
        "control",
        &PROFILES.map(PathBuf::from),
        &[FULL],
        true,
    );
    let lots = [[HEAD, 0], [0, CHEST], [HEAD, CHEST]];
    let mut profiles = Vec::new();
    for input in PROFILES {
        for [head, chest] in lots {
            let path = root.0.join(format!("p{}", profiles.len()));
            let mut s = fs::read_to_string(input).unwrap();
            if head != 0 {
                s = edit(&s, "head", head);
            }
            if chest != 0 {
                s = edit(&s, "chest", chest);
            }
            fs::write(&path, s).unwrap();
            profiles.push(path);
        }
    }
    let out = root.0.join("changed");
    run(&out, "plate", &profiles, &[ZERO, FULL], true);
    let r = row(&out, "resources.json");
    assert_eq!(r["preparations"], 2);
    assert_eq!(r["wearer_views"], 6);
    let result = row(&out, "complete.json");
    assert_eq!(result["jobs"].as_array().unwrap().len(), 18);
    for (i, p) in profiles.iter().enumerate() {
        let old = market.join((i / 3).to_string());
        let target = lots[i % 3];
        let full = row(&old, "control.json");
        let purchase = full["ranking"]
            .as_array()
            .unwrap()
            .iter()
            .find(|r| r["lots"] == json!(target))
            .unwrap();
        let zero = out.join(i.to_string());
        let resumed = out.join((i + 9).to_string());
        let actor = row(&zero, "actor.json");
        assert_eq!(actor, row(&resumed, "actor.json"));
        assert_eq!(
            actor["profile_sha256"],
            format!("{:x}", Sha256::digest(fs::read(p).unwrap()))
        );
        assert_eq!(actor["consumes_market_stock"], false);
        let sources = actor["owned_variants"].as_array().unwrap();
        assert_eq!(sources.len(), target.iter().filter(|&&id| id != 0).count());
        for source in sources {
            let slot = if source["slot"] == "head" { 0 } else { 1 };
            assert_eq!(source["key"]["lot"], target[slot]);
            assert_eq!(source["digest"], row(&old, "audit.json")["digest"]);
        }
        assert_eq!(row(&zero, "frozen.json")["feasible"], 1);
        assert_eq!(result["jobs"][i]["no_purchase"], true);
        assert_eq!(
            row(&resumed, "frozen.json")["feasible"],
            row(&old, "frozen.json")["feasible"]
        );
        for job in [&zero, &resumed] {
            let actual = row(job, "checked.json");
            let equipped = actual["ranking"]
                .as_array()
                .unwrap()
                .iter()
                .find(|r| r["index"] == 0)
                .unwrap();
            assert_eq!(equipped["lots"], json!([0, 0]));
            assert_eq!(equipped["price"], 0);
            for k in ["dps", "se"] {
                assert_eq!(equipped[k], purchase[k], "{k} {i}");
            }
        }
    }
}

#[test]
fn unresolved_equipment_prevents_publication_even_after_a_valid_profile() {
    let root = Work::new("reject");
    let hero = PathBuf::from(PROFILES[0]);
    let input = fs::read_to_string(&hero).unwrap();
    let tmp = root.0.join("profile");
    let invalid = edit(&input, "head", HEAD);
    for bad in [
        invalid.replace("us-20261225/1151", "us-20261225/9999"),
        invalid.replace("us-20261225", "../capture"),
        edit(&input, "head", CHEST),
        edit(&input, "chest", 1861089309),
        edit(&input, "head", 1861338029),
        edit(&input, "head", 999999999),
    ] {
        fs::write(&tmp, bad).unwrap();
        run(
            &root.0.join("out"),
            "plate",
            &[hero.clone(), tmp.clone()],
            &[FULL],
            false,
        );
    }
}
