//! Both prefilters consume the same independent inventory and raw market.
use serde_json::{json, Value};
use std::{fs, path::PathBuf, process::Command};

struct Work(PathBuf);
impl Drop for Work {
    fn drop(&mut self) {
        fs::remove_dir_all(&self.0).unwrap();
    }
}

impl Work {
    fn new(tag: &str) -> Self {
        let path = std::env::temp_dir().join(format!("fury-priority-{tag}-{}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }
    fn run(&self, name: &str, mode: &str, workers: &str, flags: &[&str], valid: bool) -> PathBuf {
        let out = self.0.join(name);
        let result=Command::new(env!("CARGO_BIN_EXE_retail-market")).args([
            mode,"data","../../apps/web/tests/auction/completion/fixtures",
            "../../docs/gildra-engine/fury-rotation/hybrid/independent-market/inputs/Independent-81-blood_elf.simc",
            workers,"1","66615331","4",
        ]).arg(&out).args(flags).arg("eu-20261224/1925/12500000").output().unwrap();
        assert_eq!(result.status.success(), valid, "{result:?}");
        assert_eq!(out.join("complete.json").exists(), valid);
        out.join("0")
    }
}

fn read(root: &std::path::Path, name: &str) -> Value {
    serde_json::from_slice(&fs::read(root.join(format!("{name}.json"))).unwrap()).unwrap()
}

fn ids(value: &Value) -> Vec<usize> {
    value
        .as_array()
        .unwrap()
        .iter()
        .map(|r| r["index"].as_u64().unwrap() as usize)
        .collect()
}

#[test]
fn timer_model_keeps_the_sixth_purchase_and_reuses_the_original_scores() {
    let dir = Work::new("expiry");
    let chain = ["--priority", "enrage"];
    let audit = dir.run("audit", "audit", "1", &chain, true);
    let plate = dir.run("plate", "plate", "4", &chain, true);
    let fixed = dir.run("fixed", "audit", "1", &["--priority", "fixed"], true);
    let default = dir.run("default", "plate", "1", &[], true);
    for f in ["actor", "audit"] {
        assert_eq!(read(&plate, f), read(&fixed, f));
        assert_eq!(read(&audit, f), read(&default, f));
    }
    let old = read(&fixed, "frozen");
    assert_eq!(old, read(&default, "frozen"));
    assert!(old.get("priority_model").is_none());
    assert_eq!(ids(&old["predictions"]), [104, 91, 105, 106, 92]);
    let new = read(&plate, "frozen");
    assert_eq!(new, read(&audit, "frozen"));
    assert_eq!(new["priority_model"], "enrage");
    assert_eq!(ids(&new["predictions"]), [106, 93, 104, 91, 105]);
    assert_eq!(new["predictions"][1]["price"], json!(5503000));
    // Independent exhaustive sort on these exact inputs, recorded in
    // enrage-priority/orders. A common shift of all scores preserves IDs.
    for (frozen, scores) in [
        (
            &old,
            [
                5508.10902518,
                5503.56454612,
                5499.79358271,
                5490.32660137,
                5488.50506974,
            ],
        ),
        (
            &new,
            [
                5095.09524093,
                5090.68357725,
                5086.78643315,
                5083.62509849,
                5059.98531013,
            ],
        ),
    ] {
        for (row, expected) in frozen["predictions"].as_array().unwrap().iter().zip(scores) {
            assert!((row["priority"].as_f64().unwrap() - expected).abs() < 1e-8);
        }
    }
    for (run, first, expected) in [
        (&plate, 106, [0, 91, 93, 104, 105, 106]),
        (&default, 104, [0, 91, 92, 104, 105, 106]),
    ] {
        let rows = read(run, "checked");
        let mut actual = ids(&rows["ranking"]);
        actual.sort_unstable();
        assert_eq!(actual, expected);
        for row in rows["ranking"].as_array().unwrap() {
            assert_eq!(row["vs_pick"]["index"], first);
        }
    }
}

#[test]
fn no_silent_fallback_for_invalid_or_inapplicable_models() {
    let dir = Work::new("invalid");
    for (name, mode, args) in [
        ("unknown", "plate", vec!["--priority", "automatic"]),
        ("missing", "plate", vec!["--priority"]),
        (
            "twice",
            "audit",
            vec!["--priority", "fixed", "--priority", "enrage"],
        ),
        ("control", "control", vec!["--priority", "enrage"]),
    ] {
        dir.run(name, mode, "1", &args, false);
        assert!(!dir.0.join(name).exists());
    }
}
