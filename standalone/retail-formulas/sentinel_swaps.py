"""Score the six matched groups without exposing SimC observations to Rust."""

import json
from statistics import mean
import marks_search as m
import sentinel_groups as g


def score():
    for exp in g.experiments():
        rows = [(295, *r) for r in exp["variants"]]
        predictions = m.predict_rows(rows, exp["build"], exp["seed"] + 500)
        yield [r["dps"] for r in predictions]


def compare(data, estimates):
    for row, model, summary in zip(data, estimates, g.report(data), strict=True):
        reference = list(map(mean, zip(*row["blocks"], strict=True)))
        errors = [abs(100 * (a / b - 1)) for a, b in zip(model, reference, strict=True)]
        gains = [
            abs(100 * (model[i] / model[2] - reference[i] / reference[2]))
            for i in (0, 1, 3, 4)
        ]
        yield dict(
            build=summary[0],
            swap=summary[1],
            max_dps=max(errors),
            mean_gain=mean(gains),
            model_leader=max(range(5), key=model.__getitem__),
            sample_leader=max(range(5), key=reference.__getitem__),
        )


if __name__ == "__main__":
    predictions = list(score())
    for result in compare(json.loads(g.FILE.read_text()), predictions):
        print(result)
