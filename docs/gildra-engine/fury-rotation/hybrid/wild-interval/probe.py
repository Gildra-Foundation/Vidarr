"""Generate a private copy of the M70 ratings probe, or time a built copy."""

import json
from pathlib import Path
import sys
from measure_hybrid_scaling import measure


def prepare():
    text = Path("examples/fury_slayer_static.rs").read_text()
    for before, after in [
        (
            "    // The follow-up",
            """    let hands = [0, 1].map(|_| Weapon {
        speed: args.next().unwrap().parse::<f64>().unwrap(),
        ..HAND
    });
    let groups = args.next().unwrap().parse().unwrap();
    // The follow-up""",
        ),
        ("let groups = if wild { GROUPS * 4 } else { GROUPS };", ""),
        ("const GROUPS: usize = 16384;", ""),
        ("c.weapons = [&HAND; 2];", "c.weapons = [&hands[0], &hands[1]];"),
    ]:
        if text.count(before) != 1:
            raise ValueError(before)
        text = text.replace(before, after)
    with Path("examples/wild_interval.rs").open("x") as stream:
        stream.write(text)


def run(exe, folder, workers):
    folder = Path(folder)
    folder.mkdir()
    with (folder / "times.jsonl").open("x") as stream:
        for main, off, groups in [(36, 26, 8192), (26, 36, 8192), (36, 36, 65536)]:
            raw, measured = measure(
                [exe, workers, str(main / 10), str(off / 10), str(groups), "wild"]
            )
            with (folder / f"{main}-{off}.csv").open("xb") as output:
                output.write(raw)
            print(
                json.dumps(
                    dict(
                        main=main,
                        off=off,
                        groups=groups,
                        workers=int(workers),
                        **measured,
                    )
                ),
                file=stream,
                flush=True,
            )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        prepare()
    else:
        run(*sys.argv[1:])
