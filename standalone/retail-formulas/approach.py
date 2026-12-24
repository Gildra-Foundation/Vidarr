"""One matching movement protocol for Rust and the independent SimC runner."""

from pathlib import Path

SCHEDULE = Path("tests/approach.txt")
DISTANCE = 24
STARTS = tuple(range(10, 150, 10))


def simc(distance=DISTANCE):
    return f"raid_events+=/movement,first={STARTS[0]},cooldown={STARTS[1]-STARTS[0]},distance={distance}"


def rust(distance=DISTANCE):
    elapsed = 0
    starts = []
    for line in SCHEDULE.read_text().splitlines():
        duration, moving, melee, target = map(int, line.split())
        if duration <= 0 or target != 1 or (moving, melee) not in ((0, 1), (1, 0)):
            raise ValueError("Invalid approach phase")
        if moving:
            starts.append(elapsed)
        elapsed += duration
    if elapsed != 150000 or starts != [t * 1000 for t in STARTS]:
        raise ValueError("Rust approach times differ from SimC")
    return ["--phases", str(SCHEDULE), "--approach", str(distance)]
