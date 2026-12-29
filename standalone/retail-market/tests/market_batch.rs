//! Exercise the real CLI and pinned captures. The same prepared market
//! must bind each job to its own profile, budget and verification.
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    collections::BTreeSet,
    fs,
    path::{Path, PathBuf},
    process::Command,
};

const HERO: &str = "../fury-poc/hero.simc";
const BUILDS: [&str; 4] = [
    HERO,
    "../../docs/gildra-engine/fury-rotation/hybrid/profile/choices/build1.simc",
    "../../docs/gildra-engine/fury-rotation/hybrid/profile/choices/build2.simc",
    "../../docs/gildra-engine/fury-rotation/hybrid/profile/choices/build3.simc",
];
const EU: &str = "eu-20261225-0622/1403/12500000";
const US: &str = "us-20261225/1151/12500000";
const ZERO: &str = "us-20261225/1151/0";
const MIB: u64 = 1 << 20;

struct Scratch(PathBuf);
impl Scratch {
    fn new(name: &str) -> Self {
        let path =
            std::env::temp_dir().join(format!("retail-market-batch-{name}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}
fn read(root: &Path, path: impl AsRef<Path>) -> Value {
    serde_json::from_slice(&fs::read(root.join(path)).unwrap()).unwrap()
}
fn digest(profile: &str) -> String {
    format!("{:x}", Sha256::digest(fs::read(profile).unwrap()))
}
fn run(mode: &str, out: &Path, args: &[&str], ok: bool) {
    let result = Command::new(env!("CARGO_BIN_EXE_retail-market"))
        .args([
            mode,
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
            HERO,
            "8",
            "4",
            "56113",
            "8",
        ])
        .arg(out)
        .args(args)
        .output()
        .unwrap();
    assert_eq!(result.status.success(), ok, "args={args:?}, {result:?}");
    if !ok {
        assert_eq!(result.status.code(), Some(1), "{result:?}");
        assert!(!out.exists(), "preflight left output after {args:?}");
    }
}

#[test]
fn memory_changes_parallelism_without_changing_the_four_build_results() {
    let dir = Scratch::new("memory");
    let narrow = dir.0.join("narrow");
    let wide = dir.0.join("wide");
    let cap = std::thread::available_parallelism()
        .map_or(1, usize::from)
        .min(8);
    for (out, limit) in [(&narrow, 128), (&wide, 256)] {
        run(
            "plate",
            out,
            &[
                "--memory-mib",
                &limit.to_string(),
                "--also",
                BUILDS[1],
                "--also",
                BUILDS[2],
                "--also",
                BUILDS[3],
                EU,
            ],
            true,
        );
        let resources = read(out, "resources.json");
        assert_eq!(resources["profiles"], 4);
        for key in ["captures", "markets", "preparations"] {
            assert_eq!(resources[key], 1, "{key}");
        }
        let total = limit * MIB;
        assert_eq!(resources["limit_bytes"], total);
        let fixed = resources["shared_bytes"].as_u64().unwrap();
        let retained = resources["prepared_bytes"].as_u64().unwrap();
        let reserved = resources["reserved_prepared_bytes"].as_u64().unwrap();
        assert!(0 < retained && retained <= reserved && reserved < fixed);
        assert_eq!(
            resources["request_bytes"],
            serde_json::json!(vec![42 * MIB; 4])
        );
        let lanes = if limit == 128 { 1 } else { 4 };
        assert_eq!(((total - fixed) / (42 * MIB)).min(4), lanes);
        // Keep this test useful on builders pinned to fewer than eight CPUs.
        let mut grants = Vec::new();
        while grants.len() < 4 {
            let count = (lanes as usize).min(cap).min(4 - grants.len());
            grants.extend((0..count).map(|i| cap / count + usize::from(i < cap % count)));
        }
        assert_eq!(resources["workers"], serde_json::json!(grants));
        println!("limit_mib={limit} grants={grants:?} shared_bytes={fixed}");
    }
    let summary = read(&narrow, "complete.json");
    assert_eq!(summary, read(&wide, "complete.json"));
    assert_eq!(summary["jobs"].as_array().unwrap().len(), 4);
    let mut scores = BTreeSet::new();
    for (index, profile) in BUILDS.into_iter().enumerate() {
        let a = narrow.join(index.to_string());
        let b = wide.join(index.to_string());
        for name in ["audit.json", "frozen.json", "checked.json", "refined.json"] {
            if name == "refined.json" && summary["jobs"][index]["stage"] != "refined" {
                assert!(!a.join(name).exists() && !b.join(name).exists());
                continue;
            }
            assert_eq!(
                fs::read(a.join(name)).unwrap(),
                fs::read(b.join(name)).unwrap(),
                "{index} {name}"
            );
        }
        let audit = read(&a, "audit.json");
        assert_eq!(audit["profile_sha256"], digest(profile));
        assert_eq!(audit["audit"], read(&narrow, "0/audit.json")["audit"]);
        let frozen = read(&a, "frozen.json");
        assert_eq!(frozen["unique"], 4301);
        assert_eq!(
            frozen["predictions"][0]["index"],
            [3568, 3570, 3568, 3570][index]
        );
        let check = read(&a, "checked.json");
        let ranks = check["ranking"].as_array().unwrap();
        assert_eq!(ranks.len(), 6);
        for row in ranks {
            assert_eq!(row["vs_pick"]["index"], frozen["predictions"][0]["index"]);
        }
        let base = ranks.iter().find(|r| r["index"] == 0).unwrap();
        assert!(
            scores.insert(base["dps"].as_f64().unwrap().to_bits()),
            "reused scores for build {index}"
        );
    }
}

#[test]
fn exact_repeated_key_is_shared_but_other_budgets_realms_and_captures_are_distinct() {
    let dir = Scratch::new("keys");
    let out = dir.0.join("jobs");
    let jobs = [
        US,
        ZERO,
        "us-20261225/3693/12500000",
        US,
        "us-20261225-0018/1151/12500000",
    ];
    let mut args = vec!["--also", BUILDS[1]];
    args.extend(jobs);
    run("plate", &out, &args, true);
    let r = read(&out, "resources.json");
    assert_eq!(r["profiles"], 2);
    assert_eq!(r["captures"], 2);
    assert_eq!(r["markets"], 4);
    assert_eq!(r["preparations"], 4);
    assert_eq!(r["limit_bytes"], 256 * MIB);
    assert_eq!(r["workers"].as_array().unwrap().len(), 10);
    assert_eq!(r["request_bytes"].as_array().unwrap().len(), 10);
    let summary = read(&out, "complete.json");
    assert_eq!(summary["jobs"].as_array().unwrap().len(), 10);
    for (j, key) in jobs.into_iter().enumerate() {
        for (i, profile) in BUILDS[..2].iter().enumerate() {
            let index = j * 2 + i;
            let path = out.join(index.to_string());
            let audit = read(&path, "audit.json");
            assert_eq!(audit["profile_sha256"], digest(profile));
            let actual = format!(
                "{}/{}/{}",
                audit["snapshot"].as_str().unwrap(),
                audit["realm"],
                audit["budget"]
            );
            assert_eq!(actual, key);
            let frozen = read(&path, "frozen.json");
            assert_eq!(frozen["unique"], [19, 1, 61, 19, 19][j]);
            if key == ZERO {
                assert!(frozen["predictions"].as_array().unwrap().is_empty());
                assert_eq!(summary["jobs"][index]["no_purchase"], true);
            }
            if j == 3 {
                for file in ["frozen.json", "checked.json", "audit.json"] {
                    assert_eq!(read(&path, file), read(&out.join(i.to_string()), file));
                }
            }
        }
    }
}

#[test]
fn audit_records_all_lots_without_populating_a_shared_market() {
    let dir = Scratch::new("trace");
    let out = dir.0.join("jobs");
    run("audit", &out, &[US, US], true);
    let r = read(&out, "resources.json");
    assert_eq!(r["preparations"], 0);
    assert_eq!(r["prepared_bytes"], 0);
    assert_eq!(r["markets"], 1);
    let first = fs::read_to_string(out.join("0/lots.jsonl")).unwrap();
    assert_eq!(first.lines().count(), 10265);
    assert_eq!(first, fs::read_to_string(out.join("1/lots.jsonl")).unwrap());
}

#[test]
fn invalid_options_profiles_and_late_overcommit_fail_before_output() {
    let dir = Scratch::new("reject");
    let out = dir.0.join("jobs");
    let wrong = dir.0.join("wrong.simc");
    fs::write(
        &wrong,
        fs::read_to_string(HERO)
            .unwrap()
            .replace("level=81", "level=90"),
    )
    .unwrap();
    let oversized = dir.0.join("oversized.simc");
    fs::write(
        &oversized,
        format!(
            "{}\n#{}",
            fs::read_to_string(HERO).unwrap(),
            "x".repeat(65536)
        ),
    )
    .unwrap();
    for args in [
        vec!["--also"],
        vec!["--also", oversized.to_str().unwrap(), US],
        vec!["--memory-mib", "128", "--memory-mib", "256", US],
        vec!["--also", BUILDS[1]],
        vec!["--also", BUILDS[1], "--also", wrong.to_str().unwrap(), EU],
        vec!["--memory-mib"],
        vec!["--memory-mib", "bad", US],
        vec!["--memory-mib", "0", US],
        vec!["--memory-mib", "1", US],
        vec!["--memory-mib", "18446744073709551615", US],
        vec!["--bogus", "1", EU],
        vec![US, "--also", BUILDS[1]],
        vec!["--memory-mib", "104", US, EU],
    ] {
        run("plate", &out, &args, false);
    }
}

#[test]
fn reserve_confirmation_stream_before_opening_any_profile() {
    // Even a broken implementation cannot run billions of groups here.
    let dir = Scratch::new("stream");
    for (mode, groups) in [("plate", 858993460u64), ("control", 4294967296)] {
        let out = dir.0.join("jobs");
        let result = Command::new(env!("CARGO_BIN_EXE_retail-market"))
            .args([mode, "data", "absent", "absent", "8", "4", "56113"])
            .arg(groups.to_string())
            .arg(&out)
            .arg(US)
            .output()
            .unwrap();
        let reason = String::from_utf8(result.stderr).unwrap();
        assert_eq!(result.status.code(), Some(1));
        assert!(reason.contains("resident limit or groups"), "{reason}");
        assert!(!out.exists());
    }
}
