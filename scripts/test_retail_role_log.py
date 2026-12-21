"""Non-personal controls for the offline v22 event reader."""

import json
import unittest

from retail_role_log import analyze
from retail_tank_schools import incoming
from retail_echo_timing import APPLY, REFRESH, REMOVE, TICK, timing


def record(*fields):
    return "12/2/2026 10:00:00.001  " + ",".join(map(str, fields)) + "\n"


def combatant(key, spec):
    return record("COMBATANT_INFO", key, *([0] * 23), spec, "[]")


def event(name, source, target, suffix):
    spell = (2061, '"A, spell"', 2) if name.startswith("SPELL") else ()
    return record(name, source, '"Private, source"', 0, 0, target, '"Private target"', 0, 0,
                  *spell, *([0] * 19), *suffix)


HEADER = record("COMBAT_LOG_VERSION", 22, "ADVANCED_LOG_ENABLED", 1, "BUILD_VERSION", "12.1.7", "PROJECT_ID", 1)
START = record("ENCOUNTER_START", 123, '"First, boss"', 8, 2, 1)
END = record("ENCOUNTER_END", 123, '"First, boss"', 8, 2, 1, 120000)
PARTY = [combatant("Tank-A", 581), combatant("Healer-B", 257)]
HIT = [800, 900, -1, 1, 0, 0, 100, "nil", "nil", "nil"]
HEAL = event("SPELL_HEAL", "Healer-B", "Tank-A", [90, 100, 25, 0, "nil"])
BASE = [HEADER, START, *PARTY, HEAL, END]


class TestCombatLog(unittest.TestCase):
    def test_pairing_and_privacy(self):
        rows = [event(k, "boss", "Tank-A", HIT) for k in ("SWING_DAMAGE", "SWING_DAMAGE_LANDED")]
        rows += [event("SPELL_DAMAGE", "boss", "Tank-A", HIT + ["AOE"]),
                 event("SPELL_DAMAGE", "Tank-A", "boss", HIT + ["ST"]),
                 event("SPELL_PERIODIC_HEAL", "Healer-B", "Tank-A", [20, 20, 4, 0, "nil"]),
                 event("SPELL_HEAL", "Tank-A", "Tank-A", [100, 100, 0, 0, "nil"])]
        doc = analyze([*BASE[:-1], *rows, END, *BASE[1:]])
        self.assertFalse(doc["calibration"])
        one, two = doc["encounters"]
        tank, healer = one["roles"]
        self.assertEqual(tank, {"spec": 581, "hits": 2, "SWING_DAMAGE_LANDED": 800, "SPELL_DAMAGE": 800})
        self.assertEqual(healer, {"spec": 257, "heals": 2, "amount": 110, "overheal": 29, "bySpell:2061": 81})
        self.assertEqual(two["roles"][1]["heals"], 1)
        for key in ("Tank-A", "Healer-B", "Private", "First", "12/2/2026"):
            self.assertNotIn(key, json.dumps(doc))

    def test_build_boundaries(self):
        historical = HEADER.replace("12.1.7", "12.0.5")
        old = [historical, *BASE[1:]]
        self.assertEqual(analyze(old, "12.0.5")["client"], "12.0.5")
        for log in (old, BASE + old, BASE[1:], [HEADER.replace("22,", "21,"), *BASE[1:]],
                    [HEADER.replace("ENABLED,1", "ENABLED,0"), *BASE[1:]],
                    [HEADER.replace("PROJECT_ID,1", "PROJECT_ID,2"), *BASE[1:]]):
            with self.assertRaises(ValueError):
                analyze(log)

    def test_incomplete_or_corrupt(self):
        for log in (BASE[:-1], [*BASE, END], [HEADER, START, START, *BASE[2:]],
                    [HEADER, START, *PARTY, END], [HEADER, START, PARTY[1], HEAL, END],
                    [HEADER, START, *PARTY, *PARTY, HEAL, END],
                    [*BASE[:-1], END.replace("123,", "124,")], [*BASE[:-1], END.replace("120000", "0")],
                    [*BASE[:-2], HEAL.replace(",90,", ",1,"), END],
                    [*BASE[:-2], HEAL.replace(",90,", ",nan,"), END],
                    [*BASE[:-2], HEAL.rsplit(",", 1)[0], END],
                    [*BASE[:-2], event("SPELL_DAMAGE", "boss", "Tank-A", HIT[:-1]), END]):
            with self.assertRaises(ValueError):
                analyze(log)


class TestTankSchools(unittest.TestCase):
    def test_school_from_damage_suffix_only(self):
        rows = [event("SPELL_DAMAGE","boss","Tank-A",HIT[:3]+[mask]+HIT[4:]) for mask in (1,4,5,20)]
        rows += [event("SWING_DAMAGE","boss","Tank-A",HIT),
                 event("SWING_DAMAGE_LANDED","boss","Tank-A",HIT),
                 event("SPELL_DAMAGE","boss","Healer-B",HIT)]
        report = incoming([*BASE[:-1],*rows,END])
        fight, = report["encounters"]
        self.assertEqual((fight["physical"],fight["magic"],fight["combined"]),(1600,1600,800))
        self.assertEqual((fight["amount"],fight["hits"]),(4000,5))
        self.assertFalse(report["calibration"])
        self.assertNotIn("Tank-A",json.dumps(report))

    def test_missing_damage_and_invalid_masks(self):
        with self.assertRaises(ValueError):
            incoming(BASE)
        for mask in (0,-1,128,"nan"):
            hit = event("SPELL_DAMAGE","boss","Tank-A",HIT[:3]+[mask]+HIT[4:])
            with self.subTest(mask=mask),self.assertRaises(ValueError):
                incoming([*BASE[:-1],hit,END])


def echo(kind, second, target="Tank-A"):
    if kind==TICK:
        row=event(kind,"Healer-B",target,[90,100,25,0,"nil"]).replace(",2061,",",77489,")
    else:
        row=record(kind,"Healer-B","Private",0,0,target,"Private",0,0,77489,"Echo",2,"BUFF")
    return row.replace("10:00:00.",f"10:00:{second:02d}.")


class TestEchoAmounts(unittest.TestCase):
    direct = HEAL.replace(",90,100,25,", ",900,1000,900,").replace("00.001  ", "00.976  ")
    series = [echo(APPLY, 1), echo(TICK, 3), echo(TICK, 5), echo(REMOVE, 5)]

    def test_gross_healing_including_overheal(self):
        rows = [HEADER, START, *PARTY, self.direct, *self.series, END]
        self.assertNotIn("amounts", timing(rows))
        result = timing(rows, amounts=True)
        audit = result["amounts"]
        self.assertEqual(audit["grossEchoToDirectRatio"]["median"], .2)
        self.assertEqual(audit["delay"]["medianMs"], 25)
        self.assertEqual(audit["counts"], {"matched": 1, "fullyOverhealed": 1,
                                           "positiveEchoAfterFullOverheal": 1})
        self.assertEqual(result["counts"]["effectiveHealing"], 130)
        self.assertEqual(audit["directSpells"], {2061: 1})
        for token in ("Private", "Healer-B", "Tank-A", "12/2/2026"):
            self.assertNotIn(token, json.dumps(result))

    def test_exclude_ambiguous_pairs(self):
        for before, after, reason in [
                ([self.direct], [HEAL.replace("00.001  ", "01.002  ")], "ambiguous"),
                ([], [HEAL.replace("00.001  ", "01.001  ")], "tiedOrLater"),
                ([], [HEAL.replace("00.001  ", "01.002  ")], "tiedOrLater"),
                ([self.direct.replace("00.976  ", "00.751  ")], [], "missing"),
                ([self.direct.replace("Tank-A", "Other")], [], "missing"),
                ([self.direct.replace("900,1000,900", "0,0,0")], [], "zeroDirect")]:
            rows = [HEADER, START, *PARTY, *before, self.series[0], *after, *self.series[1:], END]
            with self.subTest(reason=reason):
                audit = timing(rows, amounts=True)["amounts"]
                self.assertEqual(audit["counts"], {reason: 1})
                self.assertEqual(audit["grossEchoToDirectRatio"], {})

    def test_spread_uses_only_three_ticks_strictly_after_last_refresh(self):
        rows = [echo(APPLY, 0), echo(REFRESH, 1),
                echo(TICK, 2).replace(",90,100,", ",150,150,"), echo(REFRESH, 2),
                echo(TICK, 4), echo(TICK, 6).replace(",25,0,", ",75,0,"),
                echo(TICK, 8).replace(",90,100,", ",91,100,"), echo(REMOVE, 8)]
        doc = timing([*BASE[:-1], *rows, END], amounts=True)
        self.assertEqual(doc["amounts"]["threeTickSpread"], {1: 1})
        clipped = timing([*BASE[:-1], *rows[:-2], rows[-1], END], amounts=True)
        self.assertEqual(clipped["amounts"]["threeTickSpread"], {})

    def test_separate_fights_and_refreshed_series(self):
        rows = [HEADER, START, *PARTY, self.direct, END, START, *PARTY, *self.series, END,
                START, *PARTY, self.direct, self.series[0], echo(REFRESH, 2), *self.series[1:], END]
        self.assertEqual(timing(rows, amounts=True)["amounts"]["counts"], {"missing": 1})
        with self.assertRaises(ValueError):
            timing([HEADER.replace("12.1.7", "12.0.5"), *rows[1:]], amounts=True)


class TestEchoTiming(unittest.TestCase):
    def test_isolated_and_refreshed(self):
        rows=[echo(APPLY,0),echo(APPLY,0,"Other"),echo(TICK,2),echo(TICK,2,"Other"),
              echo(REFRESH,3,"Other"),echo(TICK,4),echo(REMOVE,4),echo(TICK,4,"Other"),
              echo(TICK,6,"Other"),echo(TICK,8,"Other"),echo(REMOVE,8,"Other")]
        doc=timing([*BASE[:-1],*rows,END])
        self.assertEqual(doc["withoutRefresh"],{2:1})
        self.assertEqual(doc["afterLastRefresh"],{3:1})
        self.assertEqual(doc["counts"]["effectiveHealing"],390)
        self.assertEqual(doc["duration"]["medianMs"],4000)
        self.assertEqual(doc["intervalWithRefresh"]["medianMs"],2000)
        self.assertEqual(doc["intervalWithoutRefresh"]["count"],2)
        for text in ("Tank-A","Healer-B","Private","Other","12/2/2026"):
            self.assertNotIn(text,json.dumps(doc))

    def test_ties_and_truncation(self):
        rows=[echo(TICK,0),echo(APPLY,1),echo(TICK,3),echo(REFRESH,3),
              echo(TICK,5),echo(REMOVE,5),echo(APPLY,7)]
        doc=timing([*BASE[:-1],*rows,END])
        for key in ("tiedIntervals","unfinished","orphanEvents"):
            self.assertEqual(doc["counts"][key],1)
        self.assertEqual(doc["intervalWithRefresh"]["count"],0)
        self.assertEqual(doc["intervalWithoutRefresh"]["count"],0)

    def test_invalid_or_incompatible(self):
        for rows in ([],[echo(APPLY,4),echo(TICK,3)],
                     [echo(APPLY,0).replace(",BUFF", ""),echo(TICK,2)],
                     [echo(TICK,2).replace("Healer-B","Tank-A")]):
            with self.assertRaises(ValueError):
                timing([*BASE[:-1],*rows,END])
        with self.assertRaises(ValueError):
            timing([HEADER.replace("12.1.7","12.0.5"),*BASE[1:-1],echo(TICK,2),END])


if __name__ == "__main__":
    unittest.main()
