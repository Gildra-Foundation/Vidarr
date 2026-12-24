"""Live comparison of resource-driven Fury screening with exhaustive SimC."""

from dataclasses import dataclass
from itertools import permutations
import json
from pathlib import Path
import subprocess
import sys
import tempfile


from charge_reference import ENTRIES, talents
from execute_reference import EXECUTE, build, priorities
from prepare_weapons import WEAPONS
from storm_reference import actions as storm_actions, HERO
from demise_reference import EXTRA, actions as demise_actions
from rage_reference import sources, profile_args
from unhinged_reference import talents as native_talents, NODES
from frenzy_reference import options as frenzy_options
from bleed_reference import options as bleed_options
from rating_search import NAMES

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from retail_search.search import search
from retail_search.final import verify

ROWS = [
    (hand, *ratings) for hand in (0, 1) for ratings in permutations((50, 200, 450, 600))
]
TRIALS = 800
SEED = 801234
WORKERS = 4


@dataclass(frozen=True)
class Grid:
    path: str
    rows: tuple
    seed: int
    offset: int
    entries: tuple = ()
    execute: bool = False
    native: bool = False
    seconds: int = 210
    # Extra specialization nodes on top of native controls, including rank.
    ranked_spec: tuple = ()
    talent_file: str = ""

    def export(self):
        if not self.talent_file:
            return None
        (code,) = [
            s
            for s in Path(self.talent_file).read_text().splitlines()
            if s.startswith("talents=")
        ]
        return code

    def __post_init__(self):
        if self.talent_file and (self.entries or self.ranked_spec or not self.native):
            raise ValueError(
                "An imported tree requires native actions without overrides"
            )
        if not self.ranked_spec:
            return
        if not self.native or self.entries not in (
            NATIVE_GRID.entries,
            FRENZY_GRID.entries,
            BLEED_GRID.entries,
        ):
            raise ValueError("Ranked extensions require a known native control")
        seen = set(self.entries)
        for key, rank in self.ranked_spec:
            if (
                type(key) is not int
                or type(rank) is not int
                or key in seen
                or key <= 0
                or rank <= 0
            ):
                raise ValueError("Invalid ranked extension")
            seen.add(key)

    def ranked_args(self):
        return [f"{key}:{rank}" for key, rank in self.ranked_spec]


BASE_GRID = Grid("rage_search.json", tuple(ROWS), SEED, 0)
CHARGE_GRID = Grid(
    "charge_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(25, 225, 475, 575), (75, 175, 500, 550)]
        for ratings in permutations(group)
    ),
    901234,
    100000,
    tuple(ENTRIES),
)


EXECUTE_GRID = Grid(
    "execute_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(40, 240, 440, 580), (90, 210, 410, 590), (120, 180, 460, 540)]
        for ratings in permutations(group)
    ),
    961235,
    200000,
    tuple(ENTRIES) + tuple(EXECUTE),
    True,
)
STORM_GRID = Grid(
    "storm_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [
            (30, 250, 430, 590),
            (70, 190, 480, 560),
            (110, 220, 420, 550),
            (150, 200, 450, 500),
        ]
        for ratings in permutations(group)
    ),
    986708,
    500000,
    EXECUTE_GRID.entries + (136735, 112284, 112198, *HERO),
    True,
)
DEMISE_GRID = Grid(
    "demise_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(20, 270, 425, 585), (85, 195, 465, 555), (135, 215, 435, 515)]
        for ratings in permutations(group)
    ),
    998721,
    600000,
    STORM_GRID.entries + tuple(EXTRA),
    True,
)
NATIVE_GRID = Grid(
    "native_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(45, 235, 455, 565), (95, 185, 445, 575), (125, 205, 415, 555)]
        for ratings in permutations(group)
    ),
    1020311,
    700000,
    DEMISE_GRID.entries + tuple(NODES),
    True,
    True,
    150,
)
FRENZY_GRID = Grid(
    "frenzy_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(30, 260, 420, 590), (65, 195, 470, 570), (140, 230, 390, 540)]
        for ratings in permutations(group)
    ),
    1090127,
    800000,
    NATIVE_GRID.entries + (112245, 112216, 136076, 112275, 112267),
    True,
    True,
    120,
)
BLEED_GRID = Grid(
    "bleed_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(55, 240, 415, 590), (90, 225, 430, 555), (130, 195, 455, 520)]
        for ratings in permutations(group)
    ),
    1190229,
    1000000,
    FRENZY_GRID.entries + (112268, 112272, 136449, 112271, 112270, 136451),
    True,
    True,
    120,
)
BERSERK_GRID = Grid(
    "berserk_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [
            (35, 245, 410, 610),
            (105, 175, 450, 570),
            (80, 250, 425, 545),
            (120, 230, 405, 545),
        ]
        for ratings in permutations(group)
    ),
    1350331,
    1600000,
    BLEED_GRID.entries,
    True,
    True,
    120,
    ((112296, 2), (136453, 1), (137004, 1), (137003, 2), (137002, 1)),
)
MID1_GRID = Grid(
    "mid1_search.json",
    tuple(
        (hand, *ratings)
        for hand in (0, 1)
        for group in [(55, 190, 390, 665), (125, 205, 360, 610)]
        for ratings in permutations(group)
    ),
    1430971,
    1800000,
    execute=True,
    native=True,
    seconds=120,
    talent_file="../fury-poc/inputs/MID1.simc",
)
GRIDS = {
    ("mid1",): MID1_GRID,
    ("berserk",): BERSERK_GRID,
    ("bleeds",): BLEED_GRID,
    ("frenzy",): FRENZY_GRID,
    ("native",): NATIVE_GRID,
    ("demise",): DEMISE_GRID,
    (): BASE_GRID,
    ("charges",): CHARGE_GRID,
    ("execute",): EXECUTE_GRID,
    ("storm",): STORM_GRID,
}


def predict(ids, workers=WORKERS, grid=BASE_GRID, trials=TRIALS, *, talent_file=None):
    if grid.talent_file:
        if talent_file is not None:
            raise ValueError("Cannot override the grid talent file")
        talent_file = grid.talent_file
    if talent_file is not None and not grid.native:
        raise ValueError("A talent export requires a native Slayer control")
    cache = json.loads(Path("tests/weapons.json").read_text())
    if (
        cache["revision"] != "18428cd"
        or tuple(w["encoded"] for w in cache["weapons"]) != WEAPONS
    ):
        raise ValueError("Unexpected weapon metadata")

    def encode(i):
        main, *ratings = grid.rows[i]
        values = ratings + [
            cache["weapons"][j][k]
            for j in (main, 1 - main)
            for k in ("strength", "dps", "speed_ms", "average")
        ]
        return " ".join(map(str, values)) + "\n"

    command = [
        "target/release/examples/rage_search",
        str(workers),
        str(trials),
        str(grid.seed),
        *(
            ["--native", str(grid.seconds)]
            if grid.native
            else ["--execute"] if grid.execute else []
        ),
        *(
            ["--talents", str(talent_file)]
            if talent_file is not None
            else [*map(str, grid.entries), *grid.ranked_args()]
        ),
    ]
    result = subprocess.check_output(
        command, input="".join(map(encode, ids)), text=True
    )
    scores = []
    for line in result.splitlines():
        dps, se, n = line.split()
        if int(n) != trials:
            raise ValueError("Incomplete simulation")
        scores.append(dict(dps=float(dps), se=float(se), n=trials, seed=grid.seed))
    return scores


def simulate(sim, i, n, seed, grid=BASE_GRID):
    main, *ratings = grid.rows[i]
    args = [f"gear_{key}_rating={v}" for key, v in zip(NAMES, ratings, strict=True)]
    bleed = grid.entries == BLEED_GRID.entries
    frenzy = grid.entries == FRENZY_GRID.entries
    if grid.talent_file:
        args.append(grid.export())
    elif grid.native:
        if bleed:
            tree = bleed_options(7)
        elif frenzy:
            tree = frenzy_options(3)
        elif grid.entries == NATIVE_GRID.entries:
            tree = native_talents(7)
        else:
            raise ValueError("Unknown native talent control")
        suffix = "".join("/" + arg for arg in grid.ranked_args())
        args.extend(s + suffix if s.startswith("spec_talents=") else s for s in tree)
    elif grid is DEMISE_GRID:
        args.extend(demise_actions(15))
    elif grid is STORM_GRID:
        args.extend(storm_actions(3))
    elif grid.execute:
        mask = sum(1 << list((*ENTRIES, *EXECUTE)).index(key) for key in grid.entries)
        args.extend([build(mask), *priorities(True, True)])
    elif grid.entries:
        mask = sum(1 << list(ENTRIES).index(key) for key in grid.entries)
        args.append(talents(mask))
    with tempfile.TemporaryDirectory() as root:
        path = Path(root) / "result.json"
        subprocess.run(
            [
                sim,
                *profile_args(grid.native, args),
                "debug=0",
                f"max_time={grid.seconds}",
                f"iterations={n+1}",
                f"seed={seed}",
                f"main_hand={WEAPONS[main]}",
                f"off_hand={WEAPONS[1-main]}",
                *args,
                f"json2={path}",
            ],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        doc = json.loads(path.read_text())
    p = doc["sim"]["players"][0]
    if doc["git_revision"] != "18428cd" or any(
        (p["gear"][slot]["id"], p["gear"][slot]["ilevel"])
        != ((249277, 289), (251117, 299))[j]
        for j, slot in ((main, "main_hand"), (1 - main, "off_hand"))
    ):
        raise ValueError("Mismatched SimC inputs")
    if grid.talent_file:
        if "talents=" + p["talents"] != grid.export() or not {
            "wild_strikes",
            "berserk",
            "bloodborne",
        } <= {b["name"] for b in p["buffs"] if b["uptime"] > 0}:
            raise ValueError("Missing class effects or altered talent import")
    if grid == BERSERK_GRID:
        if p["talents"] != Path("tests/berserk.simc").read_text().strip().removeprefix(
            "talents="
        ):
            raise ValueError("SimC changed the ranked loadout")
        if not any(b["name"] == "berserk" and b["uptime"] > 0 for b in p["buffs"]):
            raise ValueError("Missing Berserk")
    if frenzy or bleed:
        active = {b["name"] for b in p["buffs"] if b["uptime"] > 0}
        if bleed and "bloodborne" not in active:
            raise ValueError("Missing Bloodborne")
        if (
            not {"frenzy", "enrage", "violent_euphoria"} <= active
            or p["collected_data"]["buffed_stats"]["resources"]["rage"] != 130
        ):
            raise ValueError("Missing haste buffs or rage capacity")
    if grid.execute and not any(
        s["name"] == "execute" and s["num_executes"]["mean"] > 0 for s in p["stats"]
    ):
        raise ValueError("Missing Execute in reference")
    if grid.native or grid in (STORM_GRID, DEMISE_GRID):
        used = {
            s["name"]
            for s in sources(p["stats"])
            if s.get("num_executes", {}).get("mean", 0) > 0
        }
        if bleed and not {"deep_wounds", "gushing_wound", "bloodbath_dot"} <= used:
            raise ValueError("Missing bleed actions")
        if (
            grid.native
            and not {"charge_impact", "bloodbath_bladestorm_unhinged"} <= used
        ):
            raise ValueError(f"Missing native actions: {used}")
        if (
            grid.native or grid is DEMISE_GRID
        ) and "reap_the_storm_execute" not in used:
            raise ValueError("Missing Reap the Storm")
        if not {"slayers_strike", "odyns_fury", "bladestorm", "storm_bolt"} <= used:
            raise ValueError(f"Missing Slayer actions: {used}")
    d = p["collected_data"]["dps"]
    return dict(
        n=d["count"],
        seed=doc["sim"]["options"]["seed"],
        dps=d["mean"],
        se=d["mean_std_dev"],
    )


def benchmark(sim, grid=BASE_GRID):
    keys = range(len(grid.rows))

    def collect(i, n, seed):
        return simulate(sim, i, n, seed, grid)

    data = dict(rows=grid.rows, entries=grid.entries, execute=grid.execute)
    if grid.talent_file:
        data.update(talents=grid.export())
    if grid.ranked_spec:
        data.update(ranked_spec=grid.ranked_args())
    if grid.native:
        data.update(native=True, seconds=grid.seconds)
    for mode, score, base, budgets in [
        ("hybrid", lambda ids: predict(ids, grid=grid), 8110000, (500, 2000, 10000)),
        ("full", None, 8120000, (10000,)),
    ]:
        run = search(
            keys,
            score,
            collect,
            seed=base + grid.offset,
            budgets=budgets,
            reference_n=3000,
            workers=WORKERS,
            split=(grid.native or grid is DEMISE_GRID) and mode == "hybrid",
        )
        data[mode] = run
        print(
            mode,
            run["screen_seconds"],
            run["total_seconds"],
            run["final"]["shortlist"],
            run["final"]["remaining"],
            flush=True,
        )
    data["fixed"] = verify(
        data["hybrid"]["final"]["shortlist"], collect, (10000,), 8130000 + grid.offset
    )
    print("fixed", data["fixed"]["seconds"], data["fixed"]["remaining"], flush=True)
    if predict(keys, 1, grid) != list(data["hybrid"]["scores"].values()):
        raise ValueError("Serial and parallel scores disagree")
    Path(grid.path).write_text(json.dumps(data, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    benchmark(sys.argv[1], GRIDS[tuple(sys.argv[2:])])
