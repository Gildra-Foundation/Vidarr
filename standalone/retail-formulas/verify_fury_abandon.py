"""External only. Separate Reckless Abandon damage, casts, ticks and rage."""

from math import fsum, isclose

from check_rotation_report import number, require
import verify_fury_cooldowns as cd
import verify_fury_rotation as base

# M70 Live warrior node 90388 (entry 119139) at full rank. The other
# entries are exactly those of the corresponding Recklessness control.
TALENTS = {
    0: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYgBAAAAAQAIAAAAAAAAAA",
    1: "CgEAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAYAAYmxwYbYwYWwAAAAAAIAEAAAAAAAAAA",
}
MODES = tuple(mode for mode in cd.MODES if mode[1])
GRANT = 50
ATTACKS = ("bloodbath", "crushing_blow")
# Per-fight means. Source-specific gains and debits retain one warmup,
# unlike resource_lost, resource_overflowed and combat_end_resource.
RESOURCE_FIELDS = {
    "simc_end_rage",
    "simc_wasted",
    "simc_rage_received_with_warmup",
    "simc_rage_wasted_with_warmup",
    "simc_rage_spent_with_warmup",
    "simc_activation_count_with_warmup",
    "simc_activation_received_with_warmup",
    "simc_activation_waste_with_warmup",
}
DERIVED = {
    "simc_activation_rage_per_s",
    "simc_activation_waste_lower_per_s",
    "simc_activation_waste_upper_per_s",
}


class Control(cd.Control):
    attacks = ATTACKS
    damage_sources = (*ATTACKS, "bloodbath_dot")

    def validate(self, branch, heroes, execute):
        super().validate(branch, heroes, execute)
        require(self.recklessness == 1, "Reckless Abandon requires Recklessness")

    @property
    def spec_entries(self):
        return (*super().spec_entries, 119139)

    @property
    def talents(self):
        return TALENTS[self.avatar]


def actor(profile, branch, control):
    return cd.actor(profile, branch, control)


def resources(player, *, min_cost=80):
    data = player["collected_data"]
    gains = [g for g in player["gains"] if "rage" in g]
    (activation,) = [g["rage"] for g in gains if g["name"] == "recklessness"]
    spending = {
        action["name"]: action["resource_gain"]["rage"]
        for action in player["stats"]
        if "rage" in action.get("resource_gain", {})
    }
    require(
        "rampage" in spending and spending.keys() <= {"rampage", "execute"},
        "unexpected rage spenders",
    )
    rampage = spending["rampage"]
    require(
        min_cost * rampage["count"] - 1e-8
        <= rampage["actual"]
        <= 80 * rampage["count"] + 1e-8,
        "Rampage cost",
    )
    return dict(
        simc_end_rage=data["combat_end_resource"]["rage"]["mean"],
        simc_wasted=data["resource_overflowed"]["rage"]["mean"] / cd.SECONDS,
        simc_rage_received_with_warmup=fsum(g["rage"]["actual"] for g in gains),
        simc_rage_wasted_with_warmup=fsum(g["rage"]["overflow"] for g in gains),
        simc_rage_spent_with_warmup=fsum(s["actual"] for s in spending.values()),
        simc_activation_count_with_warmup=activation["count"],
        simc_activation_received_with_warmup=activation["actual"],
        simc_activation_waste_with_warmup=activation["overflow"],
    )


def activation(values, *, control=None):
    """Reconcile the initial zero rage, both spenders and one discarded fight."""
    n, seconds = cd.ITERATIONS, cd.SECONDS
    count = values["simc_activation_count_with_warmup"]
    actual = values["simc_activation_received_with_warmup"]
    waste = values["simc_activation_waste_with_warmup"]
    rate = values["simc_recklessness_per_s"]
    warm_casts = (n + 1) * count - n * seconds * rate
    received = values["simc_rage_received_with_warmup"]
    spent = values["simc_rage_spent_with_warmup"]
    overflow = values["simc_rage_wasted_with_warmup"]
    end = values["simc_end_rage"]
    warm_spent = (n + 1) * spent - n * seconds * values["simc_spent"]
    warm_end = (n + 1) * (received - spent) - n * end
    warm_waste = (n + 1) * overflow - n * seconds * values["simc_wasted"]
    max_casts = seconds // 90
    if hasattr(control, "anger_divisor"):
        # The discarded fight has its own spends and a free initial cast.
        max_casts = 1 + (seconds + warm_spent / control.anger_divisor) / 90
    require(
        0 < count
        and 0 <= round(warm_casts) <= max_casts + 1e-8
        and abs(round(warm_casts) - warm_casts) <= 1e-6
        and 0 <= actual <= received
        and 0 <= waste <= overflow
        and isclose(actual + waste, GRANT * count),
        "Recklessness grant or count",
    )
    require(
        0 <= end <= 100
        and -1e-5 <= warm_end <= 100 + 1e-5
        and warm_spent >= -1e-5
        and warm_waste >= -1e-5,
        "rage conservation across measured fights and warmup",
    )
    # Warmup waste on this source cannot exceed total warmup overflow
    # or the warmup grants. All measured waste bounds also apply.
    total = waste * (n + 1)
    warm_limit = min(round(warm_casts) * GRANT, max(0, warm_waste))
    low = max(0, total - warm_limit) / (n * seconds)
    high = min(values["simc_wasted"], GRANT * rate, total / (n * seconds))
    require(low <= high + 1e-9, "inconsistent Recklessness overflow")
    return dict(
        simc_activation_rage_per_s=rate * (actual + waste) / count,
        simc_activation_waste_lower_per_s=min(low, high),
        simc_activation_waste_upper_per_s=high,
    )


def reference(report, profile, branch, control):
    values = cd.reference(report, profile, branch, control)
    player = report["sim"]["players"][0]
    add_replacements(values, player)
    return values


def add_replacements(values, player, *, min_cost=80, control=None):
    stats = {s["name"]: s for s in player["stats"]}
    base.check(stats["bloodbath"], id=335096)
    dot = stats["bloodbath_dot"]
    base.check(dot, id=113344)
    # 113344 is a top-level attack. Its executions count applications,
    # its num_ticks count ticks. Never add either count to 335096 casts.
    ticks = number(dot["num_ticks"]["mean"], "ticks")
    require(
        isclose(values["simc_bloodbath_dot_per_s"], values["simc_bloodbath_per_s"])
        and 0 < ticks <= dot["num_executes"]["mean"] * 2 + 1e-7,
        "Bloodbath applications or ticks",
    )
    values["simc_bloodbath_ticks_per_s"] = ticks / cd.SECONDS
    # The 335097 parent already includes the two hand strikes.
    blow = stats["crushing_blow"]
    base.check(blow, id=335097)
    children = blow["children"]
    expected = {("crushing_blow_mh", 335098), ("crushing_blow_oh", 335100)}
    if f"simc_{base.CRUSHING_LIGHTNING}_dps" in values:
        expected.add((base.CRUSHING_LIGHTNING, 435791))
    require(
        len(children) == len(expected)
        and {(r["name"], r["id"]) for r in children} == expected
        and all(r["compound_amount"] > 0 for r in children)
        and isclose(
            fsum(r["compound_amount"] for r in children), blow["compound_amount"]
        ),
        "Crushing Blow hands",
    )
    values.update(resources(player, min_cost=min_cost))
    values.update(activation(values, control=control))
