"""Build the Rust payload probe beside an offline release of retail-market."""

from pathlib import Path
import json
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RAW = Path("../../apps/web/tests/auction/completion/fixtures")


def compile_probe(exe):
    messages = subprocess.check_output(
        "cargo build --offline --locked --release --lib --message-format=json".split(),
        text=True,
    )
    paths = {}
    for message in map(json.loads, messages.splitlines()):
        if message["reason"] == "compiler-artifact":
            for name in message["filenames"]:
                if name.endswith((".rlib", ".so")):
                    paths[message["target"]["name"]] = Path(name)
    cmd = ["rustc", "--edition=2021", "-O", str(HERE / "probe.rs"), "-o", str(exe)]
    for name in ("retail_market", "retail_formulas"):
        cmd += ["--extern", f"{name}={paths[name]}"]
    for folder in sorted({p.parent for p in paths.values()}):
        cmd += ["-L", f"dependency={folder}"]
    subprocess.run(cmd, check=True)


def jobs():
    for capture in sorted(json.load(open("captures.json"))):
        manifest = json.loads((RAW / capture / "manifest.json").read_text())
        for row in manifest["files"]:
            if row["id"]:
                yield f"{capture}/{row['id']}"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "probe"
        compile_probe(exe)
        cases = sys.argv[4:] or list(jobs())
        workers, groups, profile = sys.argv[1:4]
        subprocess.run([exe, workers, groups, profile, *cases], check=True)
