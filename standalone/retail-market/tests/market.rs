use serde_json::Value;
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};

struct Scratch(PathBuf);
impl Scratch {
    fn new(name: &str) -> Self {
        let path =
            std::env::temp_dir().join(format!("retail-market-{name}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
}
impl Drop for Scratch {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}
fn read(path: &Path) -> Value {
    serde_json::from_slice(&fs::read(path).unwrap()).unwrap()
}
const HERO: &str = "../fury-poc/hero.simc";
const US: &str = "us-20261225-0018/3676/10000000";
const ZERO: &str = "us-20261225/1151/0";
fn run(
    mode: &str,
    profile: &str,
    workers: &str,
    resident: &str,
    out: &Path,
    jobs: &[&str],
) -> bool {
    let result = Command::new(env!("CARGO_BIN_EXE_retail-market"))
        .args([
            mode,
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
            profile,
            workers,
            resident,
            "56113",
            "32",
        ])
        .arg(out)
        .args(jobs)
        .output()
        .unwrap();
    if !result.status.success() {
        assert!(
            String::from_utf8_lossy(&result.stderr)
                .lines()
                .any(|line| line.starts_with("Error: ")),
            "{:?}",
            result
        );
    }
    result.status.success()
}

#[test]
fn invalid_requests_cannot_publish_or_overwrite_a_batch() {
    let work = Scratch::new("fail");
    let out = work.0.join("out");
    for (mode, workers, resident, job) in [
        ("all", "2", "2", US),
        ("plate", "0", "2", US),
        ("plate", "2", "0", US),
        ("plate", "2", "2", "us-20261225/1151/12500001"),
        ("plate", "1", "1", "us-20261225/1151/0/1"),
    ] {
        assert!(!run(mode, HERO, workers, resident, &out, &[job]));
        assert!(!out.exists());
    }
    let bad = work.0.join("bad.txt");
    fs::write(
        &bad,
        fs::read_to_string(HERO)
            .unwrap()
            .replace("level=81", "level=90"),
    )
    .unwrap();
    assert!(!run("plate", bad.to_str().unwrap(), "1", "1", &out, &[US]));
    assert!(!out.exists());
    assert!(!run(
        "plate",
        HERO,
        "2",
        "1",
        &out,
        &[ZERO, "us-20261225/1403/0", US]
    ));
    assert!(out.join("0/checked.json").is_file());
    assert!(!out.join("complete.json").exists());
    assert!(!out.join("2").exists());
    assert!(!run("audit", HERO, "1", "1", &out, &[ZERO]));
    assert!(!out.join("complete.json").exists());
}

#[test]
fn parallel_and_serial_rankings_match_including_the_independent_refinement() {
    let work = Scratch::new("batch");
    let serial = work.0.join("serial");
    let parallel = work.0.join("parallel");
    assert!(run("plate", HERO, "1", "1", &serial, &[US, ZERO]));
    assert!(run("plate", HERO, "4", "2", &parallel, &[US, ZERO]));
    for file in [
        "complete.json",
        "0/audit.json",
        "0/frozen.json",
        "0/checked.json",
        "0/refined.json",
        "1/audit.json",
        "1/frozen.json",
        "1/checked.json",
    ] {
        assert_eq!(
            fs::read(serial.join(file)).unwrap(),
            fs::read(parallel.join(file)).unwrap(),
            "{file}"
        );
    }
    let summary = read(&serial.join("complete.json"));
    assert_eq!(summary["complete_market"], false);
    assert_eq!(summary["jobs"][0]["stage"], "refined");
    assert_eq!(summary["jobs"][1]["no_purchase"], true);
    let freeze = read(&serial.join("0/frozen.json"));
    assert_eq!(freeze["feasible"], 1555);
    assert_eq!(freeze["unique"], 465);
    let mut ids = freeze["predictions"]
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["index"].as_u64().unwrap())
        .collect::<Vec<_>>();
    assert_eq!(ids.len(), 5);
    ids.push(0);
    ids.sort_unstable();
    ids.dedup();
    assert_eq!(ids.len(), 6);
    let first = read(&serial.join("0/checked.json"));
    let last = read(&serial.join("0/refined.json"));
    assert_eq!(first["groups"], 32);
    assert_eq!(first["seed"], 56113);
    assert_eq!(last["groups"], 128);
    assert_ne!(first["seed"], last["seed"]);
    for rows in [&first, &last] {
        let mut actual = rows["ranking"]
            .as_array()
            .unwrap()
            .iter()
            .map(|r| {
                assert_eq!(r["vs_pick"]["index"], freeze["predictions"][0]["index"]);
                r["index"].as_u64().unwrap()
            })
            .collect::<Vec<_>>();
        actual.sort_unstable();
        assert_eq!(actual, ids);
    }
}

#[test]
fn trace_only_mode_and_exhaustive_control_agree_on_the_frozen_screen() {
    let work = Scratch::new("audit");
    let audit = work.0.join("audit");
    let control = work.0.join("control");
    let jobs = ["us-20261225/1151/12500000"];
    assert!(run("audit", HERO, "2", "1", &audit, &jobs));
    assert!(run("control", HERO, "2", "1", &control, &jobs));
    assert!(!audit.join("0/checked.json").exists());
    assert!(!audit.join("0/control.json").exists());
    assert_eq!(
        fs::read_to_string(audit.join("0/lots.jsonl"))
            .unwrap()
            .lines()
            .count(),
        10265
    );
    assert_eq!(
        read(&audit.join("0/frozen.json")),
        read(&control.join("0/frozen.json"))
    );
    assert_eq!(
        read(&control.join("0/control.json"))["ranking"]
            .as_array()
            .unwrap()
            .len(),
        19
    );
}
