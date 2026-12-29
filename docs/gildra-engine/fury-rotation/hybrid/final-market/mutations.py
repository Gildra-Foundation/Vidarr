"""One freshly compiled market CLI per mutation. Keep the final window optional."""

from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
run = runpy.run_path(str(HERE.parent / "equipped-cli/mutations.py"))["run"]
EDITS = [
    (
        "accept_audit",
        "if mode == Mode::Plate && final_groups.is_none()",
        "if final_groups.is_none()",
    ),
    (
        "duplicate",
        "if mode == Mode::Plate && final_groups.is_none()",
        "if mode == Mode::Plate",
    ),
    ("plan_change", "Plan::new(groups, final_groups)", "Plan::new(groups, None)"),
    ("slide_window", "5 * plan.initial()", "3 * plan.initial()"),
    ("lost_limit", 'frozen["final_groups"] = json!(plan.final_groups());', ""),
    ("after_peek", 'frozen["direct_width_se"] = json!(plan.width());', ""),
    (
        "wrong_width",
        "checked_details(m, &check, plan.width())",
        "checked_details(m, &check, 3.2)",
    ),
    (
        "stale_next",
        'report["contrasts"]["next_groups"] = json!(decision.next_groups);',
        "",
    ),
    (
        "ignored_depth",
        "self.pending.push((check, next));",
        "self.pending.push((check, 32));",
    ),
    ("repeat_refinement", 'Round::Final => "final"', 'Round::Final => "refined"'),
    (
        "false_resolution",
        "summary(m, &check, stage, close)",
        "summary(m, &check, stage, false)",
    ),
    ("unbounded", "if plan.final_groups().is_some() {", "if false {"),
    (
        "idle_grants",
        "let mut final_workers = vec![0; n];",
        "let mut final_workers = vec![1; n];",
    ),
    (
        "wrong_batches",
        'resources["final_batches"] = json!(batches);',
        'resources["final_batches"] = json!([]);',
    ),
    ("missed_reuse", '"vector_groups":work', '"vector_groups":before * 64'),
]

if __name__ == "__main__":
    run("tests/final.rs", EDITS, 3)
