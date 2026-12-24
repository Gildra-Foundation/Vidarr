"""Diagnostic personal DPS with starter talents and same-class donor equipment."""

from argparse import Namespace
from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from .market_probe import probe
from .encounters import PRESETS
from .mixed import ROOT

DONORS = {
    "SHAMAN_RESTORATION": "MID2_Shaman_Elemental",
    "DRUID_RESTORATION": "MID1_Druid_Balance",
    "EVOKER_AUGMENTATION": "MID1_Evoker_Devastation",
    "EVOKER_PRESERVATION": "MID1_Evoker_Devastation",
    "PRIEST_DISCIPLINE": "MID2_Priest_Shadow",
    "PRIEST_HOLY": "MID2_Priest_Shadow",
    "PALADIN_HOLY": "MID2_Paladin_Protection",
    "MONK_MISTWEAVER": "MID2_Monk_Windwalker",
}
COPY_FIELDS = set(
    "level race head neck shoulders back chest wrists hands waist legs feet finger1 finger2 trinket1 trinket2 main_hand off_hand".split()
)


def starter(name, text):
    cls, spec = name.lower().split("_")
    if not text.startswith(cls + "="):
        raise ValueError("Wrong donor class")
    lines = [
        f"{cls}=starter_{name}",
        f"spec={spec}",
        "role=spell",
        "load_default_talents=1",
    ]
    for line in text.splitlines():
        if line.partition("=")[0] in COPY_FIELDS:
            lines.append(line)
    return "\n".join(lines) + "\n"


def run(binary, profiles, out):
    with TemporaryDirectory() as work:
        paths = {}
        donors = {}
        for name, tag in DONORS.items():
            source = profiles / tag[:4] / (tag + ".simc")
            target = Path(work) / ("starter_" + name + ".simc")
            target.write_text(starter(name, source.read_text()))
            paths[name] = target
            donors[name] = dict(
                profile=source.name, sha256=sha256(source.read_bytes()).hexdigest()
            )
        for j, mode in enumerate(PRESETS):
            probe(
                Namespace(
                    simc=binary,
                    encounter=mode,
                    market=ROOT / "ring_market.json",
                    output=out / f"starter_{mode}.json",
                    samples=50,
                    seed=760000000 + 3000000 * j,
                    include_mid1=False,
                    separate_baseline=True,
                ),
                paths,
                donors=donors,
            )


if __name__ == "__main__":
    run(*(Path(p).resolve() for p in sys.argv[1:4]))
