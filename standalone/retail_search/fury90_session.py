"""Own the auction intake process and exchange physical market data."""

from contextlib import contextmanager
import selectors
import subprocess

from .fury90_gems_probe import WEB


def exchange(proc, stage, timeout=180):
    if stage != "intake":
        print(stage, file=proc.stdin, flush=True)
    with selectors.DefaultSelector() as selector:
        selector.register(proc.stdout, selectors.EVENT_READ)
        if not selector.select(timeout):
            raise TimeoutError(f"auction session stalled at {stage}")
    answer = proc.stdout.readline()
    if answer != stage + "\n":
        raise RuntimeError(f"expected auction stage {stage}, received {answer!r}")


@contextmanager
def auctions(out, parallel=0):
    command = [
        "node",
        "--experimental-transform-types",
        "--no-warnings",
        "--import",
        "./tests/auction/resolve.mjs",
        "scripts/session-auction-fury90.mjs",
        out,
    ]
    if parallel:
        command.extend(["--parallel", str(parallel)])
    with subprocess.Popen(
        command, text=True, cwd=WEB, stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        try:
            exchange(proc, "intake")
            yield proc
            proc.stdin.close()
            if proc.wait(timeout=30):
                raise RuntimeError("auction session failed")
        finally:
            if proc.poll() is None:
                proc.kill()
