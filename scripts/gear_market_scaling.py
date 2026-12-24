"""Cross-check explicit scaling configs. Never treat level evidence as stat proof."""

import json
import re
import sys
from pathlib import Path
from gear_market_classes import public_rows


def extract(root, generated):
    fixtures = json.loads((root / "neck.input.json").read_text())
    changes = [
        v["change"] for v in fixtures["variants"] if v["change"]["itemId"] == 271638
    ]
    ids = sorted({int(b) for change in changes for b in change["bonusIds"]})
    data = public_rows(f"""
        BEGIN READ ONLY;
        SET LOCAL statement_timeout='30s';
        SELECT json_build_array(b.version,i.payload->>'ParentItemBonusListID',
          i.payload->>'Type',i.payload->>'Value_0')
        FROM catalog_db2_rows i JOIN game_builds b ON i.build_id=b.id
        WHERE b.product_id=1 AND b.version IN ('12.1.0.69587','12.1.5.70783')
        AND i.table_name='ItemBonus' AND i.locale='en_US' AND i.source_artifact_id IS NOT NULL
        AND (i.payload->>'ParentItemBonusListID')::integer IN ({','.join(map(str, ids))})
        ORDER BY b.version,i.row_id;
        COMMIT;
    """)
    builds = {}
    for raw in data:
        version, bonus, kind, value = json.loads(raw)
        builds.setdefault(version, {}).setdefault(int(bonus), []).append(
            [int(kind), int(value)]
        )
    if (
        len(builds) != 2
        or builds["12.1.0.69587"] != builds["12.1.5.70783"]
        or sorted(builds["12.1.0.69587"]) != ids
    ):
        raise ValueError("missing or divergent bonus rows")
    bonuses = builds["12.1.0.69587"]
    src = (generated / "item_scaling.inc").read_text()
    if "12.1.0.69587" not in src.splitlines()[0]:
        raise ValueError("wrong SimC data")

    def table(name):
        body = src.split("__" + name + " { {", 1)[1].split("} };", 1)[0]
        for row in re.findall(r"\{([^{}]+)\}", body):
            yield [float(v.strip().rstrip("f")) for v in row.split(",")]

    # Verify the zero-offset identity curve for this family before reading levels.
    curves = [row[1:4] for row in table("curve_point_data") if row[0] == 88583]
    if curves != [[0, 0, 0], [1, 1300, 1300]] or [47, 88583, 0] not in table(
        "item_offset_curve_data"
    ):
        raise ValueError("unknown offset")
    needed = {v for rows in bonuses.values() for k, v in rows if k == 49}
    configs = {
        int(i): int(level)
        for i, offset, level, player, era in table("item_scaling_config_data")
        if i in needed
        and offset == 47
        and player == 90
        and era == 2
        and level.is_integer()
    }
    if set(configs) != needed:
        raise ValueError("unknown config")
    result = dict(
        sha256=fixtures["sha256"],
        versions=list(builds),
        bonuses=bonuses,
        configs=configs,
    )
    (root / "neck.scaling.json").write_text(json.dumps(result, separators=(",", ":")))


if __name__ == "__main__":
    extract(Path(sys.argv[1]), Path(sys.argv[2]))
