"""Additional ring substitutions, both with the current weapon and with Whirling Voidcleaver."""

from trials import cases, item, replace


def holdouts():
    for key, text in cases():
        name, code = key.split("-")
        if name.startswith("MID") or code not in ("base", "whirl"):
            continue
        level = {"Elkardia": 139, "Panda81": 145, "Human90": 255}[name]
        for label, ident in [
            ("wilderloop", 249620),
            ("spiritseal", 249622),
            ("bifurcation", 251115),
        ]:
            if name == "Panda81" and ident == 249620:
                continue
            yield f"{name}-{label}_{code}", replace(text, "finger1", item(ident, level))


if __name__ == "__main__":
    import sys, json, concurrent.futures as cf
    from pathlib import Path
    import snapshot, trials

    trials.binary = sys.argv[1]
    trials.folder = Path(sys.argv[3])
    trials.folder.mkdir(exist_ok=True)
    trials.n = 4000
    Path("inputs/holdout.json").write_text(
        json.dumps(
            {key: snapshot.snapshot(key, data) for key, data in holdouts()}, indent=2
        )
        + "\n"
    )
    with cf.ThreadPoolExecutor(5) as pool:
        list(pool.map(trials.run, enumerate(holdouts(), 1000)))
