"""Count cancelled queued actions in an isolated copy of the input crate."""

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
pub static CANCELLED: [std::sync::atomic::AtomicUsize; 4] =
    [const {std::sync::atomic::AtomicUsize::new(0)}; 4];
""",
            file=stream,
        )
    queue = crate / "fury/rotation/hybrid/horizon/slayer/dynamic/queue.rs"
    src = queue.read_text()
    guard = "if !self.valid(x, a) {"
    if src.count(guard) != 1:
        raise ValueError("unexpected cancellation logic")
    queue.write_text(
        src.replace(
            guard,
            guard + """
                let index = match a {
                    Action::Bloodbath => 0,
                    Action::CrushingBlow => 1,
                    Action::Execute => 2,
                    _ => 3,
                };
                crate::CANCELLED[index].fetch_add(1, std::sync::atomic::Ordering::Relaxed);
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
