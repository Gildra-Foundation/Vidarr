"""M82. Fixed purchases on the retained Armory necklace and two rings."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .fury90_combat import control, line
from .fury90_gems import HOSTS, SLOTS, candidates, combine
from .fury90_gems_probe import catalog, check
from .fury90_screen import confirm, profile
from .fury_build import Native
from .fury_rank import score
from .fury_report import write


def controls(root, snapshot):
    rows = {r.parts[0][:3]: r for r in candidates(root, snapshot)}
    diamond = [rows["NECK", "gem", 240983]]
    rings = [rows[s, "gem", 240874] for s in HOSTS[1:]]
    enchants = [rows[s, "enchant", 7995] for s in HOSTS[1:]]
    for label, inputs in (
        ("one", diamond),
        ("three", diamond + rings),
        ("three_plus_rings", diamond + rings + enchants),
    ):
        yield label, combine(root, snapshot, inputs)


def run(root, exe, output):
    folder = root / "m82/gems"
    regions = json.loads((folder / "verified.json").read_bytes())["regions"]
    receipts, selected = [], {}
    for region in regions:
        snapshot = region["snapshot"]
        for label, choice in controls(root, snapshot):
            selected.setdefault(choice.commands, choice)
            for realm in region["realms"]:
                receipts.append(
                    dict(
                        snapshot=snapshot,
                        realm=realm,
                        case=label,
                        cost=choice.cost,
                        parts=[
                            [SLOTS[slot], *fields] for slot, *fields in choice.parts
                        ],
                        commands=choice.commands,
                    )
                )
    path = folder / "receipts.json"
    path.write_text(json.dumps(receipts))
    replay = json.loads(catalog(folder, path))
    if replay["checked"] != len(receipts) or replay["regions"] != regions:
        raise ValueError("unverified receipts")
    binary = Native.ENCHANTS.executable(root)
    Native.ENCHANTS.verify(binary)
    check(
        binary,
        folder,
        profile(),
        json.loads((folder / "gear.json").read_bytes()),
        list(selected.values()),
    )
    actor, gear = control()
    lines = [line(gear, {}), *(line(c.apply(gear), {}) for c in selected.values())]
    with TemporaryDirectory(dir=folder) as temp:
        base = Path(temp) / "actor.simc"
        base.write_text(actor)
        values = score(
            exe,
            base,
            lines,
            2000,
            2,
            bloodlust=True,
            raid="combined,skyfury",
            provisions=True,
        )
        rust = dict(zip([(), *selected], values, strict=True))
        native = confirm(root, Path(temp) / "native", selected, 2000, 301901, 2)
    rows = []
    for record in receipts:
        key = record["commands"]
        simc = native[key]
        gain = 100 * (simc["dps"] / native[()]["dps"] - 1)
        error = 100 * (rust[key] / rust[()] - 1) - gain
        rows.append(
            dict(
                snapshot=record["snapshot"],
                realm=record["realm"],
                case=record["case"],
                cost_copper=record["cost"],
                items="/".join(str(part[3]) for part in record["parts"]),
                rust_base=round(rust[()], 2),
                rust_dps=round(rust[key], 2),
                simc_base=round(native[()]["dps"], 2),
                simc_base_se=round(native[()]["se"], 2),
                simc_dps=round(simc["dps"], 2),
                se=round(simc["se"], 2),
                gain_pct=round(gain, 5),
                gain_error_pp=round(error, 5),
            )
        )
    write(output, rows)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("root", "exe", "output"):
        p.add_argument(name, type=lambda s: Path(s).resolve())
    run(**vars(p.parse_args()))
