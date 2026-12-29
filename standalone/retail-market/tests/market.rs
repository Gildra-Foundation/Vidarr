use serde_json::{json, Value};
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
    if result.status.success() {
        let grants = read(&out.join("resources.json"));
        let batches = grants["verification_batches"].as_array().unwrap();
        let stage = match mode {
            "plate" if batches.is_empty() => "checked",
            "plate" => "frozen",
            _ => mode,
        };
        let mut expected = Vec::new();
        let refinements = grants["refinement_batches"].as_array().unwrap();
        for (slot, group) in refinements.iter().enumerate() {
            if group["jobs"].as_array().unwrap().len() > 1 {
                expected.push(format!("batch {slot} refined workers {}", group["workers"]));
            }
        }
        for (i, share) in grants["workers"].as_array().unwrap().iter().enumerate() {
            expected.push(format!("job {i} {stage} workers {share}"));
            let extra = &grants["refinement_workers"][i];
            if extra != 0 && refinements.iter().any(|b| b["jobs"] == json!([i])) {
                expected.push(format!("job {i} refined workers {extra}"));
            }
        }
        for (i, batch) in batches.iter().enumerate() {
            expected.push(format!("batch {i} checked workers {}", batch["workers"]));
        }
        let mut actual = String::from_utf8_lossy(&result.stderr)
            .lines()
            .map(|line| {
                let (name, ms) = line.split_once(" elapsed_ms ").unwrap();
                let ms: f64 = ms.parse().unwrap();
                assert!(ms.is_finite() && ms >= 0.);
                name.to_owned()
            })
            .collect::<Vec<_>>();
        expected.sort();
        actual.sort();
        assert_eq!(actual, expected);
    } else {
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

fn check_grants(out: &Path, checks: &[usize], confirmations: &[usize]) {
    let resources = read(&out.join("resources.json"));
    assert_eq!(resources["workers"], json!(checks), "{out:?}");
    assert_eq!(
        resources["refinement_workers"],
        json!(confirmations),
        "{out:?}"
    );
}

fn same_job(serial: &Path, source: usize, batch: &Path, index: usize) {
    let summary = read(&serial.join("complete.json"));
    let expected = &summary["jobs"][source];
    assert_eq!(expected, &read(&batch.join("complete.json"))["jobs"][index]);
    for file in ["audit.json", "frozen.json", "checked.json", "refined.json"] {
        let actual = batch.join(index.to_string()).join(file);
        if file == "refined.json" && expected["stage"] != "refined" {
            assert!(!serial.join(source.to_string()).join(file).exists());
            assert!(!actual.exists());
        } else {
            assert_eq!(
                fs::read(serial.join(source.to_string()).join(file)).unwrap(),
                fs::read(&actual).unwrap(),
                "{actual:?}"
            );
        }
    }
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
        &[US, "us-20261225/1403/0", ZERO]
    ));
    // Never start joint verification until every market has frozen.
    assert!(out.join("0/frozen.json").is_file());
    assert!(!out.join("0/checked.json").exists());
    assert!(!out.join("0/refined.json").exists());
    assert!(!out.join("complete.json").exists());
    assert!(!out.join("resources.json").exists());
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
    let cap = std::thread::available_parallelism()
        .map_or(1, usize::from)
        .min(4);
    let pair = [cap.div_ceil(2), (cap / 2).max(1)];
    check_grants(&serial, &[1, 1], &[1, 0]);
    check_grants(&parallel, &pair, &[cap, 0]);
    assert_eq!(
        fs::read(serial.join("complete.json")).unwrap(),
        fs::read(parallel.join("complete.json")).unwrap()
    );
    for i in 0..2 {
        same_job(&serial, i, &parallel, i);
    }

    // The middle job has no alternative. The two confirmations reuse
    // one calculation, preserving their original result indices.
    let wide = work.0.join("wide");
    let narrow = work.0.join("narrow");
    assert!(run("plate", HERO, "4", "3", &wide, &[US, ZERO, US]));
    assert!(run(
        "plate",
        HERO,
        "4",
        "3",
        &narrow,
        &["--memory-mib", "104", US, ZERO, US],
    ));
    let triple = match cap {
        4 => [2, 1, 1],
        2 => [1, 1, 2],
        _ => [1, 1, 1],
    };
    check_grants(&wide, &triple, &[cap, 0, cap]);
    check_grants(&narrow, &[cap; 3], &[cap, 0, cap]);
    for out in [&wide, &narrow] {
        let resources = read(&out.join("resources.json"));
        assert_eq!(resources["preparations"], 2);
        assert_eq!(
            resources["refinement_batches"],
            json!([{
                "jobs":[0,2], "workers":cap, "before":12, "candidates":6,
                "vector_groups":6 * 128,
                "reserved_bytes":resources["request_bytes"][0]
            }])
        );
        for (i, source) in [0, 1, 0].into_iter().enumerate() {
            same_job(&serial, source, out, i);
        }
    }

    // A prepared market may be shared across profiles. An intervening
    // build must not change either copy of the original profile's results.
    let profiles = work.0.join("profiles");
    // Change the Enrage choice in the known level-81 profile.
    let other = work.0.join("frenzied.simc");
    fs::write(
        &other,
        fs::read_to_string(HERO)
            .unwrap()
            .replace("ZmZmZ2GGMz", "ZmZmZWGGMz"),
    )
    .unwrap();
    let other = other.to_str().unwrap();
    assert!(run(
        "plate",
        HERO,
        "4",
        "3",
        &profiles,
        &["--also", other, "--also", HERO, US],
    ));
    assert_eq!(read(&profiles.join("resources.json"))["preparations"], 1);
    assert_ne!(
        read(&profiles.join("0/audit.json"))["profile_sha256"],
        read(&profiles.join("1/audit.json"))["profile_sha256"]
    );
    assert_ne!(
        read(&profiles.join("0/checked.json"))["ranking"],
        read(&profiles.join("1/checked.json"))["ranking"]
    );
    for i in [0, 2] {
        same_job(&serial, 0, &profiles, i);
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
        let diagnostics = &rows["contrasts"];
        assert_eq!(diagnostics["width_se"], 3.2);
        assert_eq!(diagnostics["pair_count"], 15);
        assert!(diagnostics["fixed_reference_unresolved"].is_boolean());
        let ranking = rows["ranking"].as_array().unwrap();
        let top = &ranking[0];
        let mut close = false;
        for (i, entry) in ranking.iter().enumerate() {
            let comparison = &entry["vs_leader"];
            assert_eq!(comparison["index"], top["index"]);
            let difference = entry["dps"].as_f64().unwrap() - top["dps"].as_f64().unwrap();
            assert!((comparison["delta_dps"].as_f64().unwrap() - difference).abs() < 1e-8);
            let error = comparison["se_dps"].as_f64().unwrap();
            assert!(error.is_finite() && error >= 0.);
            if i == 0 {
                assert_eq!(error, 0.);
            } else {
                close |= difference + 3.2 * error >= 0.;
            }
        }
        assert_eq!(diagnostics["unresolved"], close);
        if rows == &first {
            assert!(close);
        } else {
            assert_eq!(summary["jobs"][0]["unresolved"], close);
        }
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
    for out in [&audit, &control] {
        assert_eq!(
            read(&out.join("resources.json"))["refinement_workers"],
            json!([0])
        );
    }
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
