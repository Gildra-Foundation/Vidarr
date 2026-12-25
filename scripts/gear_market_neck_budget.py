"""Compile the two DB2 item records and independent client curves, without SimC scores."""

import json
from pathlib import Path
from gear_market_classes import public_rows

WEB = Path(__file__).resolve().parents[1] / "apps/web/data/wow"
BUILDS = ["12.1.0.69587", "12.1.5.70783"]


def require(ok):
    if not ok:
        raise ValueError("unverified necklace budget")


def compile_budget():
    client = json.loads((WEB / "gear-farm-rewards.json").read_text())
    require(client["clientBuild"] == "12.1.5.70391")
    t = client["tables"]
    records = public_rows("""
    BEGIN READ ONLY;
    SET LOCAL statement_timeout='30s';
    SELECT json_build_array(b.version,i.payload) FROM catalog_db2_rows i
    JOIN game_builds b ON b.id=i.build_id WHERE b.product_id=1
    AND b.version IN ('12.1.0.69587','12.1.5.70783') AND i.row_id=271638
    AND i.table_name='ItemSparse' AND i.locale='en_US' AND i.source_artifact_id IS NOT NULL
    ORDER BY b.version;
    COMMIT;
    """)
    bases = []
    for raw in records:
        version, row = json.loads(raw)
        require(version == BUILDS[len(bases)])
        require(
            [
                int(row[k])
                for k in (
                    "ItemLevel",
                    "RequiredLevel",
                    "OverallQualityID",
                    "ItemSquishEraID",
                    "InventoryType",
                    "ItemSet",
                )
            ]
            == [219, 90, 4, 2, 2, 0]
        )
        stats = [
            (
                int(row[f"StatModifier_bonusStat_{i}"]),
                int(row[f"StatPercentEditor_{i}"]),
            )
            for i in range(10)
            if int(row[f"StatPercentEditor_{i}"])
        ]
        require([k for k, _ in stats] == [7, 24, 25])
        bases.append([v for _, v in stats])
    require(len(bases) == 2 and bases[0] == bases[1])

    def one(name, id):
        (row,) = [r for r in t[name] if r["ID"] == id]
        return row

    def points(id):
        curve = one("Curve", id)
        require(curve["Type"] == curve["Flags"] == 0)
        return sorted(
            (x["Pos_0"], x["Pos_1"]) for x in t["CurvePoint"] if x["CurveID"] == id
        )

    era = one("ItemSquishEra", 2)
    require(era["Flags"] == 2)
    pts = points(era["CurveID"])
    (a, b), (c, d) = next((a, b) for a, b in zip(pts, pts[1:]) if a[0] < 219 <= b[0])
    squish = int(b + (219 - a) * (d - b) / (c - a) + 0.5)

    def bonuses(id):
        return [r for r in t["ItemBonus"] if r["ParentItemBonusListID"] == id]

    require(
        sorted((r["Type"], r["Value_0"]) for r in bonuses(13668)) == [(6, 1), (26, 5)]
    )
    (extra,) = [r for r in bonuses(40) if r["Type"] == 2]
    require(extra["Value_0"] == 63)
    (speed,) = [r for r in bonuses(42) if r["Type"] == 2]
    require(speed["Value_0"] == 61)
    levels = {}
    for id in (12825, 12834, 12835, 12841, 12842, 12843, 12849, 12850, 12851, 12852):
        rows = bonuses(id)
        require(all(r["Type"] in (3, 7, 10, 34, 49) for r in rows))
        (bonus,) = [r for r in rows if r["Type"] == 49]
        config = one("ItemScalingConfig", bonus["Value_0"])
        require(
            config["ItemSquishEraID"] == 2
            and config["RequiredLevel"] == 90
            and config["Flags"] == 0
        )
        offset = one("ItemOffsetCurve", config["ItemOffsetCurveID"])
        require(
            offset["Offset"] == 0
            and points(offset["CurveID"]) == [(0, 0), (1300, 1300)]
        )
        levels[id] = config["ItemLevel"]
    budgets = {}
    for level in sorted({219, squish, *levels.values()}):

        def factor(name):
            (r,) = [v for v in client["gameTables"][name] if v["Item Level"] == level]
            return r["Jewelry Multiplier"]

        budgets[level] = [
            one("RandPropPoints", level)["EpicF_2"],
            factor("StaminaMultByILvl"),
            factor("CombatRatingsMultByILvl"),
        ]
    return dict(
        builds=BUILDS,
        client=client["clientBuild"],
        itemId=271638,
        allocation=bases[0],
        avoidance=extra["Value_1"],
        speed=speed["Value_1"],
        squish=squish,
        levels=levels,
        budgets=budgets,
    )


if __name__ == "__main__":
    (WEB / "auction-enhancements/neck-budget.json").write_text(
        json.dumps(compile_budget(), indent=2) + "\n"
    )
