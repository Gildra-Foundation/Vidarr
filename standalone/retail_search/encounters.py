"""SimC encounter presets for trusted profiles. No user-supplied command strings."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    kind: str
    first: int
    cooldown: int
    duration: int = 0
    count: int = 0
    distance: int = 0

    def name(self):
        # JSON2 does not echo add count or distance. Include both in a
        # generated tag and check all timing fields exposed by the engine.
        return f"{self.kind}_{self.count}_{self.distance}"

    def encode(self):
        parts = [
            self.kind,
            f"name={self.name()}",
            f"first={self.first}",
            f"cooldown={self.cooldown}",
        ]
        if self.duration:
            parts.append(f"duration={self.duration}")
        if self.kind == "adds":
            parts.append(f"count={self.count}")
        elif self.kind == "invulnerable":
            parts.append("retarget=0")
        elif self.kind == "movement":
            parts.extend(["direction=away", f"distance={self.distance}"])
        return ",".join(parts)

    def check(self, row):
        expected = dict(
            name=self.name(),
            type="movement_distance" if self.kind == "movement" else self.kind,
            first=self.first,
            cooldown=self.cooldown,
        )
        if self.duration:
            expected["duration"] = self.duration
        if any(row.get(k) != v for k, v in expected.items()):
            raise ValueError("SimC raid event mismatch")


@dataclass(frozen=True)
class Encounter:
    targets: int = 1
    events: tuple[Event, ...] = ()

    def arguments(self):
        # Setting fight_style=Patchwerk explicitly clears custom events.
        mode = (
            "raid_events=" + "/".join(e.encode() for e in self.events)
            if self.events
            else "fight_style=Patchwerk"
        )
        return [f"desired_targets={self.targets}", mode]

    def check(self, sim, *, tank=False):
        if (
            sim["options"].get("desired_targets") != self.targets
            or len(sim.get("targets", [])) != self.targets
        ):
            raise ValueError("SimC target count mismatch")
        events = sim.get("raid_events", [])
        # sc_enemy.cpp adds one standard healing event for tank roles.
        if tank and events and events[-1].get("name") == "tank_heal":
            heal = events[-1]
            if (
                heal.get("type") != "heal"
                or heal.get("cooldown") != 5
                or heal.get("duration", 0) != 0
            ):
                raise ValueError("Unexpected SimC tank heal")
            events = events[:-1]
        if len(events) != len(self.events):
            raise ValueError("SimC raid event count mismatch")
        for event, row in zip(self.events, events, strict=True):
            event.check(row)


PRESETS = {
    "single": Encounter(),
    "aoe": Encounter(5),
    "waves": Encounter(events=(Event("adds", 15, 40, 15, count=4),)),
    "movement": Encounter(events=(Event("movement", 10, 900, distance=14),)),
    "downtime": Encounter(events=(Event("invulnerable", 10, 900, 10),)),
}
