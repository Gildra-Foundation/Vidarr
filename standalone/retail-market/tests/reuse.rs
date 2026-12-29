//! Compare the grouped plate verifier to independent one-market runs.
use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};

const US: &str = "us-20261225/1151/12500000";
const ZERO: &str = "us-20261225/1151/0";
const EU: &str = "eu-20261225-0622/1403/12500000";

struct Scratch(PathBuf);
impl Drop for Scratch {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn read(path: &Path, file: &str) -> Value {
    serde_json::from_slice(&fs::read(path.join(file)).unwrap()).unwrap()
}

fn run(out: &Path, jobs: &[&str], workers: &str, memory: &str) -> Value {
    let output = Command::new(env!("CARGO_BIN_EXE_retail-market"))
        .args([
            "plate",
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
            "../fury-poc/hero.simc",
            workers,
            "3",
            "56113",
            "8",
        ])
        .arg(out)
        .args([
            "--exclude-omnium",
            "--also",
            "../fury-poc/inputs/MID1.simc",
            "--also",
            "../fury-poc/inputs/MID2.simc",
            "--memory-mib",
            memory,
        ])
        .args(jobs)
        .output()
        .unwrap();
    assert!(output.status.success(), "{output:?}");
    read(out, "resources.json")
}

#[test]
fn shared_checks_preserve_every_local_decision_and_grant() {
    let work = Scratch(std::env::temp_dir().join(format!("fury-reuse-{}", std::process::id())));
    fs::create_dir(&work.0).unwrap();
    let cases = [US, ZERO, EU];
    let order = [0, 0, 1, 2, 1, 0, 2, 2];
    let jobs = order.map(|i| cases[i]);
    for (i, key) in cases.into_iter().enumerate() {
        let single = work.0.join(i.to_string());
        assert_eq!(
            run(&single, &[key], "1", "160")["verification_batches"],
            json!([])
        );
    }
    for memory in ["160", "300"] {
        let out = work.0.join(memory);
        let resources = run(&out, &jobs, "8", memory);
        let complete = read(&out, "complete.json");
        let batches = resources["verification_batches"].as_array().unwrap();
        assert_eq!(batches.len(), 6);
        for (i, batch) in batches.iter().enumerate() {
            let actor = i % 3;
            let ids: Vec<_> = if i < 3 {
                (0..6).map(|j| 3 * j + actor).collect()
            } else {
                vec![18 + actor, 21 + actor]
            };
            assert_eq!(batch["jobs"], json!(ids));
            assert_eq!(batch["before"], if i < 3 { 26 } else { 12 });
            assert_eq!(
                batch["candidates"],
                if i < 3 { [11, 10, 10][actor] } else { 6 }
            );
            let cost = ids
                .iter()
                .map(|&id| resources["request_bytes"][id].as_u64().unwrap())
                .max()
                .unwrap();
            assert_eq!(batch["reserved_bytes"], cost);
            let cap = std::thread::available_parallelism()
                .map_or(1, usize::from)
                .min(8);
            let share = batch["workers"].as_u64().unwrap() as usize;
            assert!((1..=cap).contains(&share));
            if memory == "160" {
                assert_eq!(share, cap);
            }
            if memory == "300" && cap == 8 {
                assert_eq!(share, [3, 3, 2][actor]);
            }
        }
        let summaries = complete["jobs"].as_array().unwrap();
        assert_eq!(summaries.len(), 24);
        // Pending rows from nonconsecutive requests (including rows
        // across the six-list boundary) must share only within an actor.
        let mut expected = Vec::new();
        for actor in 0..3 {
            let jobs: Vec<_> = (actor..summaries.len())
                .step_by(3)
                .filter(|&j| summaries[j]["stage"] == "refined")
                .collect();
            expected.extend(jobs.chunks(6).map(|p| p.to_vec()));
        }
        expected.sort_by_key(|jobs| jobs[0]);
        let confirmations = resources["refinement_batches"].as_array().unwrap();
        assert_eq!(confirmations.len(), expected.len());
        let mut grants = vec![0; summaries.len()];
        for (batch, ids) in confirmations.iter().zip(expected) {
            assert_eq!(batch["jobs"], json!(ids));
            assert_eq!(
                batch["reserved_bytes"],
                ids.iter()
                    .map(|&j| resources["request_bytes"][j].as_u64().unwrap())
                    .max()
                    .unwrap()
            );
            assert_eq!(batch["before"], ids.len() * 6);
            let worker = batch["workers"].as_u64().unwrap();
            assert!((1..=8).contains(&worker));
            for j in ids {
                grants[j] = worker;
            }
        }
        assert_eq!(json!(grants), resources["refinement_workers"]);
        for (i, meta) in summaries.iter().enumerate() {
            let single = work.0.join(order[i / 3].to_string());
            let reference = single.join((i % 3).to_string());
            assert_eq!(*meta, read(&single, "complete.json")["jobs"][i % 3]);
            let current = out.join(i.to_string());
            for file in ["actor", "audit", "frozen", "checked", "refined"] {
                let name = format!("{file}.json");
                let path = current.join(&name);
                if file == "refined" && meta["stage"] != "refined" {
                    assert!(!path.exists());
                } else {
                    assert_eq!(
                        fs::read(path).unwrap(),
                        fs::read(reference.join(name)).unwrap(),
                        "{i} {file}"
                    );
                }
            }
        }
    }
}
