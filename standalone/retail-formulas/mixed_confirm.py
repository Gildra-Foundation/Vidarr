"""Fresh SimC comparisons of all finalists across variable-haste searches."""

import json
import sys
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
    for build in x.BASES:
        meta = layout(build)
        output = x.path(build, "union", "confirm")
        if len(sys.argv) > 1:
            data = run(sys.argv[1], meta)
            report(meta, data)
            output.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")
        data = json.loads(output.read_text())
        print(build, data["seconds"], report(meta, data), flush=True)
