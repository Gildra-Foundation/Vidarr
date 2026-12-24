"""Estimate sparse semi-Markov transitions and per-impact coefficients from training only."""

from collections import Counter, defaultdict
import gzip, json, sys
from pathlib import Path
from caster_fights import PROFILES, TRACES, REVISION

FLAGS = {
    63: ("combustion", "hot_streak", "heating_up"),
    64: ("fingers_of_frost", "brain_freeze", "icicles"),
    258: ("voidform", "void_volley", "power_infusion"),
    265: ("nightfall",),
    266: ("demonic_core",),
}


def state(spec, action):
    _, name, resources, buffs = action
    resource = int(resources.get("soul_shard", resources.get("insanity", 0) // 25))
    procs = sum(min(7, buffs.get(b, 0)) << (3 * i) for i, b in enumerate(FLAGS[spec]))
    return (name, resource, procs)


def compile_plan(folder, spec, out):
    states = {}
    sources = {}

    def index(table, key):
        return table.setdefault(key, len(table))

    visits = Counter()
    dwell = Counter()
    starts = Counter()
    transitions = defaultdict(Counter)
    rates = defaultdict(Counter)
    damage = defaultdict(lambda: [0, 0.0])
    identity = set()
    for i in range(TRACES[spec]):
        with gzip.open(folder / f"{spec}-{i}.json.gz") as f:
            d = json.load(f)
        if (d["spec"], d["revision"], d["seed"]) != (
            spec,
            REVISION,
            410000000 + spec * 10000 + i,
        ):
            raise ValueError(i)
        identity.add((d["profile"], d["power"]))
        actions = d["actions"]
        seq = [index(states, state(spec, a)) for a in actions]
        starts[seq[0]] += 1
        cursor = 0
        events = d["events"]
        for j, (t, *_) in enumerate(actions):
            end = actions[j + 1][0] if j + 1 < len(seq) else 180000
            if end < t or t >= 180000:
                raise ValueError((spec, i, t, end))
            if not j:
                t = 0
            key = (t // 10000, seq[j])
            visits[key] += 1
            dwell[key] += end - t
            if j + 1 < len(seq):
                transitions[key][seq[j + 1] * 18 + end // 10000] += 1
            while cursor < len(events) and events[cursor][0] < end:
                at, pet, name, spell, tick, outcome, value = events[cursor]
                if at < t:
                    raise ValueError("unsorted")
                src = index(sources, (pet or "-", name, spell, int(tick)))
                rates[key][src] += 1
                sample = damage[(key[0], src, outcome)]
                sample[0] += 1
                sample[1] += value
                cursor += 1
        if cursor != len(events):
            raise ValueError((spec, i, events[cursor][0]))
    ((profile, power),) = identity
    if sum(dwell.values()) != TRACES[spec] * 180000:
        raise ValueError("lost time")

    def row(*fields):
        print(*fields, sep="\t", file=out)

    row("build", REVISION, spec, profile, power, TRACES[spec])
    for k, i in states.items():
        row("state", i, *k, starts[i])
    for k, i in sources.items():
        row("source", i, *k)
    for (band, src, result), (count, total) in sorted(damage.items()):
        row("impact", band, src, result, count, format(total / count, ".12g"))
    for key, n in sorted(visits.items()):

        def pairs(counts):
            return ",".join(f"{a}:{b}" for a, b in sorted(counts.items())) or "-"

        row("step", *key, n, dwell[key], pairs(transitions[key]), pairs(rates[key]))


if __name__ == "__main__":
    folder, dest = map(Path, sys.argv[1:])
    dest.mkdir(exist_ok=True, parents=True)
    for spec in PROFILES:
        temp = dest / f"{spec}.tmp"
        with temp.open("w") as out:
            compile_plan(folder, spec, out)
        temp.replace(dest / f"{spec}.tsv")
