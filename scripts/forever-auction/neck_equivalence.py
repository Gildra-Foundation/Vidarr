"""Combat cache aliases only. Never change equipment, availability or prices."""
import json
from pathlib import Path
from pair_release import checksum
from player_gear import Worn

# Regenerate with auction-combat/prune/certificate_test.go.txt and review
# all item identity consumers again before authorizing a different binary.
SCORER = "bc8850701519de6f50188158803ebe60c1e697db4f95f5cff57d0ff357daeba4"
TABLE = {
    (int(source), suffix): int(target)
    for source, groups in json.loads(Path(__file__).with_name("passive-necks.json").read_bytes()).items()
    for target, suffixes in groups.items() for suffix in suffixes
}
IDS = frozenset(str(item) for (item, _) in TABLE) | frozenset(map(str, TABLE.values()))


def allowed(binary, actor):
    if (not binary or not isinstance(actor.get("dpsWarrior"), dict) or
            actor.get("enableItemSwap") or "itemSwap" in actor or "database" in actor):
        return False
    # Explicit item conditions, including string IDs and custom APLs.
    config = json.dumps({k: v for k, v in actor.items() if k != "equipment"})
    if any(item in config for item in IDS):
        return False
    try:
        return checksum(Path(binary)) == SCORER
    except OSError:
        return False


def canonical_neck(gear):
    neck = gear[1]
    if not neck.enchant and (target := TABLE.get((neck.base, neck.suffix))):
        return (gear[0], Worn(target, neck.suffix)) + gear[2:]
    return gear
