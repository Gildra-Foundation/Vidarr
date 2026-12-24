"""Fresh SimC comparisons of all finalists across variable-haste searches."""

import json
import argparse
import mixed_search as x
from paired_confirm import SIZE, run, report


def layout(build):
    ref, model = [x.finish(build, method) for method in ("reference", "model")]
    return dict(
        keys=sorted(set(ref["shortlist"]) | set(model["shortlist"])),
        grid=ref["grid"],
        talents=ref["talents"],
        bows=ref["bows"],
        seed=x.seed(build, "model") + 50000,
        n=SIZE,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("sim", nargs="?")
    parser.add_argument("--build", choices=x.BASES)
    args = parser.parse_args()
    for build in ([args.build] if args.build else x.BASES):
        meta = layout(build)
        output = x.path(build, "union", "confirm")
        if args.sim:
            data = run(args.sim, meta)
            report(meta, data)
            output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        data = json.loads(output.read_text())
        print(build, data["seconds"], report(meta, data), flush=True)
