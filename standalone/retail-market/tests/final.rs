//! An opt-in last look keeps the same original finalists and spends only
//! the declared fresh groups. No ranking is allowed to retry indefinitely.
use serde_json::{json, Value};
use std::{
    collections::BTreeSet,
    fs,
    path::{Path, PathBuf},
    process::Command,
};

const JOBS: [&str; 4] = [
    "us-20261225-0018/3676/10000000",
    "us-20261225/1151/0",
    "us-20261225/1151/12500000",
    "eu-20261225-0622/1403/12500000",
];
const SEED: u64 = 56113;

struct Work(PathBuf);
impl Work {
    fn new(name: &str) -> Self {
        let path = std::env::temp_dir().join(format!("fury-final-{name}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn command(&self, name: &str, mode: &str, workers: u32, seed: u64, n: usize) -> Command {
        let mut cmd = Command::new(env!("CARGO_BIN_EXE_retail-market"));
        cmd.args([
            mode,
            "data",
            "../../apps/web/tests/auction/completion/fixtures",
            "../fury-poc/hero.simc",
        ])
        .arg(workers.to_string())
        .arg("2")
        .arg(seed.to_string())
        .arg(n.to_string())
        .arg(self.0.join(name))
        .args(["--memory-mib", "160"]);
        cmd
    }

    fn run(&self, name: &str, workers: u32, jobs: &[&str]) -> PathBuf {
        let p = self
            .command(name, "plate", workers, SEED, 8)
            .args(["--final-groups", "64"])
            .args(jobs)
            .output()
            .unwrap();
        assert!(p.status.success(), "{p:?}");
        self.0.join(name)
    }
}
impl Drop for Work {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

fn read(root: &Path, file: &str) -> Value {
    serde_json::from_slice(&fs::read(root.join(file)).unwrap()).unwrap()
}
fn seed(offset: u64) -> u64 {
    SEED.wrapping_add(offset.wrapping_mul(0x9e3779b97f4a7c15u64 << 32))
}
fn ids(rows: &Value) -> BTreeSet<u64> {
    rows.as_array()
        .unwrap()
        .iter()
        .map(|r| r["index"].as_u64().unwrap())
        .collect()
}

#[test]
fn align_short_and_long_histories_and_keep_unresolved_results() {
    let root = Work::new("batch");
    let run = root.run("combined", 4, &JOBS);
    let complete = read(&run, "complete.json");
    let costs = read(&run, "resources.json");
    let batches = costs["final_batches"].as_array().unwrap();
    assert_eq!(batches.len(), 1);
    let b = &batches[0];
    assert_eq!(b["jobs"], json!([0, 2, 3]));
    assert_eq!(b["before"], 18);
    assert_eq!(b["candidates"], 13);
    assert_eq!(b["vector_groups"], 13 * 64);
    assert_eq!(costs["final_workers"], json!([4, 0, 4, 4]));
    assert_eq!(b["workers"], 4);
    assert!(
        b["reserved_bytes"].as_u64().unwrap() + costs["shared_bytes"].as_u64().unwrap()
            <= costs["limit_bytes"].as_u64().unwrap()
    );
    for (i, n) in [32, 0, 16, 32].into_iter().enumerate() {
        let folder = run.join(i.to_string());
        let meta = &complete["jobs"][i];
        let f = read(&folder, "frozen.json");
        assert_eq!(f["groups"], 8);
        assert_eq!(f["final_groups"], 64);
        assert_eq!(f["final_offset"], 40);
        assert_eq!(f["direct_width_se"], 3.3);
        let mut initial = ids(&f["predictions"]);
        initial.insert(0);
        let first = read(&folder, "checked.json");
        assert_eq!(first["seed"], SEED);
        assert_eq!(first["contrasts"]["width_se"], 3.3);
        assert_eq!(ids(&first["ranking"]), initial);
        if n == 0 {
            assert_eq!(meta["stage"], "checked");
            assert!(!folder.join("refined.json").exists());
            assert!(!folder.join("final.json").exists());
            continue;
        }
        let middle = read(&folder, "refined.json");
        assert_eq!(middle["seed"], seed(8));
        assert_eq!(middle["groups"], n);
        assert_eq!(middle["contrasts"]["width_se"], 3.3);
        assert_eq!(middle["contrasts"]["next_groups"], 64);
        assert_eq!(ids(&middle["ranking"]), initial);
        let last = read(&folder, "final.json");
        assert_eq!(last["seed"], seed(40));
        assert_eq!(last["groups"], 64);
        assert_eq!(ids(&last["ranking"]), initial);
        assert_eq!(last["contrasts"]["width_se"], 3.3);
        assert!(last["contrasts"].get("next_groups").is_none());
        let winner = last["ranking"][0]["index"].as_u64().unwrap();
        if i != 2 {
            assert_ne!(middle["ranking"][0]["index"], winner);
        }
        let close = last["ranking"].as_array().unwrap().iter().skip(1).any(|r| {
            let g = &r["vs_leader"];
            g["delta_dps"].as_f64().unwrap() + 3.3 * g["se_dps"].as_f64().unwrap() >= 0.
        });
        assert_eq!(close, i != 2);
        assert_eq!(
            meta,
            &json!({"stage":"final","leader":winner,"no_purchase":winner==0,"unresolved":close})
        );
        assert_eq!(last["contrasts"]["unresolved"], close);
    }
    // Same second-round short request isolated. Its final window must not
    // slide earlier when the longer siblings disappear.
    let solo = root.run("single", 1, &JOBS[2..3]);
    for file in ["frozen.json", "checked.json", "refined.json", "final.json"] {
        assert_eq!(
            fs::read(solo.join("0").join(file)).unwrap(),
            fs::read(run.join("2").join(file)).unwrap()
        );
    }
}

#[test]
fn no_close_request_never_creates_a_final_batch() {
    let root = Work::new("zero");
    let run = root.run("alone", 1, &JOBS[1..2]);
    let costs = read(&run, "resources.json");
    assert_eq!(costs["final_batches"], json!([]));
    assert_eq!(costs["final_workers"], json!([0]));
    assert!(!run.join("0/final.json").exists());
}

#[test]
fn reject_ambiguous_or_unfunded_final_windows_before_output() {
    let root = Work::new("invalid");
    for (mode, options) in [
        ("audit", vec!["64"]),
        ("control", vec!["64"]),
        ("plate", vec!["0"]),
        ("plate", vec!["32"]),
        ("plate", vec!["4294967256"]),
        ("plate", vec!["64", "--final-groups", "64"]),
    ] {
        let p = root
            .command("bad", mode, 1, SEED, 8)
            .arg("--final-groups")
            .args(options)
            .arg(JOBS[1])
            .output()
            .unwrap();
        assert_eq!(p.status.code(), Some(1), "{p:?}");
        assert!(!root.0.join("bad").exists());
    }
}
