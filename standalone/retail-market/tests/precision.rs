//! Both predeclared lengths, an empty market and a shared equipped row.
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};

struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn read(root: &Path, file: &str) -> Value {
    serde_json::from_slice(&fs::read(root.join(file)).unwrap()).unwrap()
}

fn run(root: &Path, jobs: &[&str], workers: &str) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_retail-market"))
        .args([
            "plate",
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
            "../fury-poc/hero.simc",
            workers,
            "2",
            "56113",
            "8",
        ])
        .arg(root)
        .args(["--memory-mib", "160"])
        .args(jobs)
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    read(root, "complete.json")
}

#[test]
fn full_short_and_no_confirmation_match_separate_jobs() {
    let tmp = Scratch(std::env::temp_dir().join(format!("fury-depth-{}", std::process::id())));
    fs::create_dir(&tmp.0).unwrap();
    let jobs = [
        "us-20261225-0018/3676/10000000",
        "us-20261225/1151/0",
        "us-20261225/1151/12500000",
        "eu-20261225-0622/1403/12500000",
    ];
    let root = tmp.0.join("all");
    let complete = run(&root, &jobs, "3");
    let resources = read(&root, "resources.json");
    let first = &resources["verification_batches"][0];
    assert_eq!(first["vector_groups"], 13 * 8);
    let queues = resources["refinement_batches"].as_array().unwrap();
    assert_eq!(queues.len(), 1);
    let batch = &queues[0];
    assert_eq!(batch["before"], 18);
    assert_eq!(batch["jobs"], json!([0, 2, 3]));
    assert_eq!(batch["candidates"], 13);
    // Eight vectors including equipped are shared with a long list or
    // requested only there. Five more belong only to the 16-group list.
    assert_eq!(batch["vector_groups"], 8 * 32 + 5 * 16);

    for (i, n) in [Some(32), None, Some(16), Some(32)].into_iter().enumerate() {
        let local = root.join(i.to_string());
        let pilot = read(&local, "checked.json");
        assert_eq!(pilot["groups"], 8);
        assert_eq!(pilot["contrasts"].get("next_groups"), Some(&json!(n)));
        let solo = tmp.0.join(i.to_string());
        let expected = run(&solo, &jobs[i..=i], "1");
        let summary = &complete["jobs"][i];
        assert_eq!(summary, &expected["jobs"][0]);
        for file in ["frozen.json", "checked.json", "refined.json"] {
            if n.is_none() && file == "refined.json" {
                assert!(!local.join(file).exists());
                continue;
            }
            assert_eq!(
                fs::read(local.join(file)).unwrap(),
                fs::read(solo.join("0").join(file)).unwrap()
            );
        }
        let Some(n) = n else {
            assert_eq!(summary["stage"], "checked");
            assert_eq!(summary["unresolved"], false);
            continue;
        };
        let refined = read(&local, "refined.json");
        assert_eq!(refined["groups"], n);
        assert_ne!(refined["seed"], pilot["seed"]);
        assert!(refined["contrasts"].get("next_groups").is_none());
        assert_eq!(summary["stage"], "refined");
        let rivals = refined["ranking"].as_array().unwrap();
        assert_eq!(rivals.len(), 6);
        let close = rivals.iter().skip(1).any(|r| {
            let g = &r["vs_leader"];
            g["delta_dps"].as_f64().unwrap() + 3.2 * g["se_dps"].as_f64().unwrap() >= 0.
        });
        assert!(close);
        assert_eq!(summary["unresolved"], close);
        assert_eq!(refined["contrasts"]["unresolved"], close);
    }
}
