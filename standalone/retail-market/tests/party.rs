//! Compare separate, batched and diagnostic paths for all three Fury actors.
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};

const HERO: &str = "../fury-poc/hero.simc";
const MID1: &str = "../fury-poc/inputs/MID1.simc";
const MID2: &str = "../fury-poc/inputs/MID2.simc";
const US: &str = "us-20261225/1151/12500000";
const EU: &str = "eu-20261225-0622/1403/12500000";
const SKIP: &str = "--exclude-omnium";

struct Scratch(PathBuf);
impl Scratch {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("fury-party-{name}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}
fn read(root: &Path, file: &str) -> Value {
    serde_json::from_slice(&fs::read(root.join(file)).unwrap()).unwrap()
}
fn run(mode: &str, out: &Path, hero: &str, workers: &str, args: &[&str], ok: bool) {
    let result = Command::new(env!("CARGO_BIN_EXE_retail-market"))
        .args([
            mode,
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
            hero,
            workers,
            "3",
            "56113",
            "8",
        ])
        .arg(out)
        .args(args)
        .output()
        .unwrap();
    assert_eq!(
        result.status.code(),
        Some(if ok { 0 } else { 1 }),
        "{hero} {args:?} {result:?}"
    );
    assert_eq!(out.exists(), ok);
}
fn check(dir: &Path, actor: usize, sizes: [u64; 3]) {
    let summary = read(dir, "actor.json");
    let file = [HERO, MID1, MID2][actor];
    let digest = format!("{:x}", Sha256::digest(fs::read(file).unwrap()));
    assert_eq!(summary["race"], ["blood_elf", "pandaren", "dwarf"][actor]);
    assert_eq!(summary["level"], [81, 90, 90][actor]);
    assert_eq!(summary["branch"], ["Thane", "Slayer", "Slayer"][actor]);
    assert_eq!(summary["profile_sha256"], digest);
    assert_eq!(summary["gear_effects"], false);
    assert_eq!(summary["preserve_replaced_enhancements"], false);
    assert_eq!(
        summary["excluded_omnium"],
        if actor == 2 {
            json!([
                [136822, 1],
                [136823, 1],
                [136817, 1],
                [136818, 1],
                [136814, 1]
            ])
        } else {
            json!([])
        }
    );
    let stats = [
        [277., 404., 0., 327., 208., 236., 31.],
        [1365., 1865., 27., 585., 1009., 1034., 56.],
        [2101., 2575., 27., 975., 1135., 1018., 262.],
    ];
    assert_eq!(summary["equipped_stats"], json!([stats[actor]]));
    let audit = read(dir, "audit.json");
    assert_eq!(audit["profile_sha256"], digest);
    assert_eq!(audit["complete_market"], false);
    assert_eq!(
        audit["scope"],
        if actor == 0 {
            "elkardia_plain_head_chest"
        } else {
            "fury_plain_head_chest"
        }
    );
    assert_eq!(read(dir, "frozen.json")["unique"], sizes[actor]);
}
#[test]
fn omissions_wrong_profiles_and_mixed_overcommit_are_rejected_before_output() {
    let scratch = Scratch::new("fail");
    let out = scratch.0.join("no");
    for mode in ["audit", "control", "plate"] {
        run(mode, &out, MID2, "3", &[US], false);
        run(mode, &out, HERO, "3", &["--also", MID2, US], false);
    }
    run("plate", &out, MID2, "3", &[SKIP, SKIP, US], false);
    run(
        "plate",
        &out,
        HERO,
        "8",
        &["--memory-mib", "128", "--also", MID1, US, EU],
        false,
    );
    let invalid = scratch.0.join("invalid");
    let raw = fs::read_to_string(MID2).unwrap();
    for change in [
        raw.replace("race=dwarf", "race=pandaren"),
        raw.replace("id=271456", "id=271457"),
        raw.replace("MID2_Warrior_Fury", "unknown"),
        raw.replace("136822:1", "-1:1"),
        format!("{raw}\nwarrior=MID2_Warrior_Fury"),
    ] {
        assert_ne!(raw, change);
        fs::write(&invalid, change).unwrap();
        run(
            "plate",
            &out,
            invalid.to_str().unwrap(),
            "1",
            &[SKIP, US],
            false,
        );
    }
}

#[test]
fn repeated_profile_does_not_duplicate_preparation_or_reuse_another_race() {
    let scratch = Scratch::new("order");
    let mixed = scratch.0.join("mixed");
    run(
        "plate",
        &mixed,
        MID2,
        "8",
        &[SKIP, "--also", HERO, "--also", MID1, "--also", MID2, EU],
        true,
    );
    let r = read(&mixed, "resources.json");
    assert_eq!(r["profiles"], 4);
    assert_eq!(r["wearer_views"], 3);
    assert_eq!(r["preparations"], 1);
    let summary = read(&mixed, "complete.json");
    assert_eq!(summary["scope"], "fury_plain_head_chest");
    assert_eq!(summary["complete_market"], false);
    let serial = scratch.0.join("serial");
    run(
        "plate",
        &serial,
        HERO,
        "1",
        &["--also", MID1, "--also", MID2, SKIP, EU],
        true,
    );
    for (job, i) in [2, 0, 1, 2].into_iter().enumerate() {
        let path = mixed.join(job.to_string());
        check(&path, i, [4301, 5730, 5740]);
        let reference = serial.join(i.to_string());
        let meta = &summary["jobs"][job];
        assert_eq!(*meta, read(&serial, "complete.json")["jobs"][i]);
        for f in [
            "actor.json",
            "audit.json",
            "frozen.json",
            "checked.json",
            "refined.json",
        ] {
            if f == "refined.json" && meta["stage"] != "refined" {
                assert!(!path.join(f).exists());
            } else {
                assert_eq!(
                    fs::read(path.join(f)).unwrap(),
                    fs::read(reference.join(f)).unwrap(),
                    "{f} {job}"
                );
            }
        }
    }
}

#[test]
fn audit_and_exhaustive_use_identical_wearers_and_candidate_ids() {
    let scratch = Scratch::new("control");
    for mode in ["audit", "plate", "control"] {
        let dir = scratch.0.join(mode);
        run(
            mode,
            &dir,
            HERO,
            "4",
            &["--also", MID1, "--also", MID2, SKIP, US],
            true,
        );
        assert_eq!(
            read(&dir, "resources.json")["preparations"],
            usize::from(mode != "audit")
        );
        for i in 0..3 {
            let path = dir.join(i.to_string());
            check(&path, i, [19, 30, 30]);
            if mode == "audit" {
                assert_eq!(
                    fs::read_to_string(path.join("lots.jsonl"))
                        .unwrap()
                        .lines()
                        .count(),
                    10265
                );
                assert!(!path.join("checked.json").exists());
            }
            for f in ["actor.json", "audit.json", "frozen.json"] {
                assert_eq!(
                    read(&path, f),
                    read(&scratch.0.join("audit").join(i.to_string()), f)
                );
            }
            if mode == "control" {
                let full = read(&path, "control.json");
                let rows = full["ranking"].as_array().unwrap();
                assert_eq!(rows.len(), [19, 30, 30][i]);
                let checked = read(&scratch.0.join("plate").join(i.to_string()), "checked.json");
                let finalists = checked["ranking"].as_array().unwrap();
                assert_eq!(finalists.len(), 6);
                for row in finalists {
                    let original = rows.iter().find(|r| r["index"] == row["index"]).unwrap();
                    for key in ["lots", "price", "dps", "se", "gain_pct", "se_pp"] {
                        assert_eq!(original[key], row[key], "{key} {i}");
                    }
                }
            }
        }
    }
}
