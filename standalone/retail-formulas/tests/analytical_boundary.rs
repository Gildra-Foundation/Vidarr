//! Regression checks for the dependency boundary specified in AGENTS.md.
//! The mathematical identities in fury_analytical.rs cover the computation.
use std::process::Command;

#[test]
fn runtime_graph_excludes_the_archived_engine_and_sampling_libraries() {
    // Limit this to normal dependencies. Randomized test fixture generation
    // and external reference checks are outside the scoring path.
    let tree = Command::new(env!("CARGO"))
        .args([
            "tree",
            "--locked",
            "--offline",
            "--edges",
            "normal",
            "--prefix",
            "none",
            "--format",
            "{p}",
        ])
        .output()
        .unwrap();
    assert!(
        tree.status.success(),
        "{}",
        String::from_utf8_lossy(&tree.stderr)
    );
    let graph = String::from_utf8(tree.stdout).unwrap();
    assert!(graph
        .lines()
        .any(|line| line.starts_with("retail-formulas ")));
    for name in graph
        .lines()
        .filter_map(|line| line.split_whitespace().next())
    {
        assert!(
            !matches!(
                name,
                "retail-combat" | "rand" | "rand_distr" | "rand_chacha" | "fastrand" | "simc"
            ),
            "unexpected dependency in analytical scoring: {name}"
        );
    }
}
