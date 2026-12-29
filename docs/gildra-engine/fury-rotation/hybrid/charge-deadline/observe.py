"""Count queued blows cut at their nominal recharge in an isolated copy of the input crate."""

import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile

root, out = (Path(arg).resolve() for arg in sys.argv[1:])
with tempfile.TemporaryDirectory() as work:
    crate = Path(work) / root.name
    shutil.copytree(
        root,
        crate,
        ignore=shutil.ignore_patterns("target", "__pycache__", "tests", "examples"),
    )
    with (crate / "lib.rs").open("a") as stream:
        print(
            """
pub static AT_RECHARGE: [std::sync::atomic::AtomicUsize; 2] =
    [const {std::sync::atomic::AtomicUsize::new(0)}; 2];
""",
            file=stream,
        )
    queue = crate / "fury/rotation/hybrid/horizon/slayer/dynamic/queue.rs"
    src = queue.read_text()
    guard = "let cutoff = self.law.timing.ready_debt(ready, self.law.recharge, speed);"
    if src.count(guard) != 1:
        raise ValueError("unexpected debt conversion")
    queue.write_text(
        src.replace(
            guard,
            guard + """
        if x.last_charge && x.s.debt == cutoff {
            if let Some(a @ (Action::RagingBlow | Action::CrushingBlow)) = x.queued {
                let i = usize::from(a == Action::CrushingBlow);
                crate::AT_RECHARGE[i].fetch_add(1, std::sync::atomic::Ordering::Relaxed);
            }
        }
""",
        )
    )
    target = Path(work) / "target"
    sp.run(
        ["cargo", "build", "--locked", "--offline", "--lib", "--release"],
        cwd=crate,
        env={**os.environ, "CARGO_TARGET_DIR": str(target)},
        check=True,
    )
    sp.run(
        [
            "rustc",
            "-O",
            "--edition",
            "2021",
            "--extern",
            f"retail_formulas={target}/release/libretail_formulas.rlib",
            str(Path(__file__).with_name("probe.rs")),
            "-o",
            str(out),
        ],
        check=True,
    )
