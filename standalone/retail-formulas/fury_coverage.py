"""Rebuild the Fury inventory from the checked-in Live snapshot.

Run `python3 fury_coverage.py` and `python3 -m unittest test_fury_coverage`.
One talent row is one (entry, rank), including alternative choices. APL rows
group equal commands, counting source lines, never casts. Static expressions
use report.py's operation vocabulary. They do not prove an effect is modeled.
The companion test exercises every rank against two_strikes and the compiled
rotation input guard, including the required hero talents.
Priority means a guard can be evaluated given external state and readiness.
Rotation lists name actions enabled in the single-target state law. Reward
fields list space-separated damage components already included in total DPS.
Talent admission checks only the input filter, not full mechanic coverage.
"""

import argparse
from collections import defaultdict
import csv
import io
from pathlib import Path
import re

from compile import catalog
from report import expressions, status

ROOT = Path(__file__).resolve().parent
DOCS = ROOT.parents[1] / "docs/gildra-engine"
FURY = 72
KINDS = {0: "single", 1: "tiered", 2: "choice", 3: "selector"}

# Effect scope within Fury::two_strikes only. This list is checked against
# the public Rust method, not inferred from spell names or static operations.
CONTROL = {
    112224: "Скорость атак и глобальный кулдаун",
    112233: "Сила от брони",
    112235: "Броня для Armored to the Teeth",
    112248: "Шанс критического удара",
    112255: "Урон Raging Blow и возврат заряда под Enrage",
    112259: "Запас и возврат зарядов Raging Blow",
    112266: "Каждый ранг усиливает прямой урон и бонусную часть крита Bloodthirst и обеих рук Raging Blow на 2,5%",
    112268: "Шанс Enrage от Bloodthirst без первого удара по цели",
    112292: "Крит Bloodthirst и продление Enrage с учётом крита",
    112296: "Шанс и дополнительный урон крита Raging Blow",
    112299: "Урон обеих атак под Enrage",
}
# Independent of their talent entries. The fixed control neither evaluates
# the APL conditions nor requires selecting the two ability nodes.
STRIKES = {
    "bloodthirst": "Урон до брони раз в три глобальных кулдауна и шанс Enrage",
    "raging_blow": "Урон обеих рук до брони и баланс зарядов",
}

# Static review of Fury::rotation and its component formulas. Distinguish
# inputs rejected by its guard from effects active only in a specific state.
# The separate two-strike control accepts Wild Strikes, this model does not.
THANE_BACKGROUND = (
    "с Lightning Strikes (117400) и фоновой Avatar of the Storm (117402) "
    "без ручного Avatar (112285), Thunder Clap (112205) и Thunder Blast (117382)"
)
COOLDOWN_LIMITS = (
    "Без Slayer’s Dominance (117411). Совместим с Sudden Death (112301) "
    "и Anger Management (134032) в Slayer, у Thane только " + THANE_BACKGROUND
)
COOLDOWN_SCOPE = (
    "Базовое восстановление 90 с, без глобального кулдауна. " + COOLDOWN_LIMITS
)
with (ROOT / "data/fury_class_utility.csv").open() as stream:
    CLASS_AUDIT = {int(r["entry"]): r for r in csv.DictReader(stream)}
CLASS_NEUTRAL = {
    k: r["reason"] for k, r in CLASS_AUDIT.items() if r["status"] == "neutral"
}
INACTIVE = {
    **{k: r["reason"] for k, r in CLASS_AUDIT.items() if r["status"] == "inactive_apl"},
    112198: "Без Bladestorm (112284) строка 68 в Slayer недоступна. В Thane команды Storm Bolt нет",
    118850: "Без Bladestorm (112284) и прерываний нет доступного Storm Bolt и дебафа от Pummel",
}
INACTIVE[114644] += ". Требуется Berserker Stance (112182) до начала боя"
FURY_NEUTRAL = {
    112263: "Warpaint меняет только входящий урон при Enrage",
    112264: "Получаемый урон и лечение. Активации защиты в списке нет",
    136450: "Смертельного входящего урона нет",
    136890: "Продление Enraged Regeneration и самоисцеление. Нет обратной связи с уроном",
    112260: "Для Rampaging Ruin (1299944) допустимы только вторичные цели",
    136452: "Порог Meat Cleaver для Whirlwind и Crashing Thunder составляет три цели",
}
SLAYER_NEUTRAL = {
    k: "С 117411. NYI в M70. " + text
    for k, text in {
        117392: "Нет замедления и повторного сближения",
        123408: "Нет повторного сближения и перемещения",
        117410: "Самоисцеление не меняет исходящий урон",
    }.items()
}

BERSERKER_SCOPE = (
    "Требует Recklessness (112281) и все предыдущие ступени узла 110412. "
    "Переполнение стаков не поддерживается. " + COOLDOWN_LIMITS
)
COMMON = {
    **CLASS_NEUTRAL,
    **INACTIVE,
    **FURY_NEUTRAL,
    112209: "Урон и бонусная часть критов Raging Blow, Crushing Blow и Whirlwind. С Crashing Thunder также Thunder Clap и Thunder Blast",
    134226: "Прямой урон Bloodthirst и Bloodbath. Плоский модификатор бонуса крита не применяется в M70",
    136447: "После крита Bloodthirst или Bloodbath усиливает обе руки Raging Blow и Crushing Blow на 10% в течение 4 с",
    136454: "Rampage даёт до двух зарядов с общим таймером 18 с. Bloodthirst или Bloodbath получает 10% за заряд и расходует один",
    112271: "Крит Bloodthirst даёт 4 ярости и накладывает Gushing Wound (385042) на 6 с с переносом до 30%. Без ручных кулдаунов (112281, 112285), фонового Avatar (117402) и Imminent Demise (117385)",
    112270: "На 8 с после Bloodthirst или Bloodbath усиливает периодический урон Bloodbath, Deep Wounds, Odyn’s Fury, Gushing Wound и Rend на 20% в момент тика",
    136453: "Execute даёт 5 дополнительной ярости до Recklessness и на 4 с усиливает каждый попавший в окно удар Rampage на 10%",
    137472: "Rend от Whirlwind и с Crashing Thunder от Thunder Clap и Thunder Blast. При наличии источника только без ручных кулдаунов и Imminent Demise",
    136448: "Только ниже 35% здоровья цели повышает прямой урон Bloodthirst и Bloodbath на 25%",
    137487: "На одной цели усиливает Whirlwind на 50%. В списке Thane Whirlwind не используется",
    **{entry: text for entry, text in CONTROL.items() if entry != 112224},
    112182: "При выборе стойки множитель урона автоатак",
    112185: "Дополнительная ярость от автоатак",
    112216: "Вероятность возврата ярости после Rampage",
    112240: "Урон с двумя оружиями",
    112245: "Предел ярости",
    112261: "Обязательная атака. Крит и шанс Enrage",
    112265: "Обязательная атака. Две руки и восстановление зарядов",
    112268: (
        "Повышает шанс Enrage от Bloodthirst и Bloodbath. На конечном интервале Thane "
        "первое применение любой из этих двух атак по цели гарантирует Enrage"
    ),
    112272: "Попадание автоатак под Enrage",
    112276: "Восстановление зарядов и усиление Raging Blow после Rampage",
    112277: "Обязательная атака. Расход ярости и Enrage",
    112279: "Порог здоровья Execute 35% включительно и время восстановления",
    112281: (
        "На 12 с (18 с с 137002) повышает шанс крита затронутых способностей на 20 п.п. "
        "и генерацию ярости на 50%. Возвраты и ярость от Thorim’s Might не усиливаются. "
        + COOLDOWN_SCOPE
    ),
    112298: "В Slayer дополнительная ярость Whirlwind по одной цели. Урон по соседним целям не связан",
    112300: "Обнуляет стоимость Execute и даёт ярость",
    112301: (
        "Шанс обычного прока зависит от скорости, его внутренний кулдаун 3 с. "
        "До двух стаков с общим сроком 12 с для обоих источников. "
        "Прок сбрасывает кулдаун Execute и снимает порог здоровья. "
        "В стационарной модели длинные интервалы между обычными проками учитываются приближённо. "
        "На конечном интервале Thane сохраняется история попыток RPPM от начала боя. "
        "В Slayer совместим с Recklessness и Reckless Abandon (119139) без 117411. "
        "У Thane сочетание Recklessness (112281) и Sudden Death (112301) доступно "
        + THANE_BACKGROUND
    ),
    119112: "Мастерство под Enrage",
    119139: (
        "Требует Recklessness (112281). До активации даёт 50 ярости. "
        "Приток и потеря сверх лимита учтены в activation_rage_per_s и activation_waste_per_s. "
        "Во время бафа Bloodbath заменяет Bloodthirst, а Crushing Blow заменяет Raging Blow. "
        "Кулдаун и заряды сохраняются при смене атак. " + COOLDOWN_LIMITS
    ),
    134031: "Скорость автоатак в Berserker Stance",
    134032: (
        "Требует Recklessness (112281) без Slayer’s Dominance (117411). "
        "Сокращает восстановление Recklessness на 1 с за 20 потраченной ярости до возвратов, "
        "с учётом скидок. Сокращение в anger_reduction_per_s, избыток вместе с задержкой "
        "активации в anger_excess_per_s. У Thane доступен только " + THANE_BACKGROUND
    ),
    134033: "Множитель силы атаки",
    136451: (
        "Execute основной рукой накладывает Deep Wounds (262115) на 6 с. "
        "Обновление сохраняет фазу тика и вес остатка. "
        "У Thane строка 99 списка приоритетов поднимает Execute выше обычного Raging Blow. "
        "Совместим с фоновой Avatar of the Storm (117402) и Sudden Death (112301) "
        "без Thunder Clap (112205) и Thunder Blast (117382). "
        "Без ручного Avatar (112285) и Imminent Demise (117385). Матрица исключает "
        "Recklessness (112281) и требует возможных пауз между наложениями от 7 с. "
        "Гибрид с фоновой Avatar допускает Recklessness и Reckless Abandon (119139), "
        "сохраняет фазу и остаток между блоками"
    ),
    137004: (
        "Rampage наносит на 10% больше урона. Через 1 мс после первого удара выдаёт стак "
        "Berserk на 8 с с отдельным сроком. Каждый стак повышает силу на 3%. "
        + BERSERKER_SCOPE
    ),
    137003: (
        "За каждую из двух точек во время Recklessness стоимость Rampage ниже на 15 ярости, "
        "урон выше на 5%. " + BERSERKER_SCOPE
    ),
    137002: (
        "Recklessness длится 18 с. Три стака от ручной активации блокируют выдачу от "
        "одновременного Rampage на 0,5 с. " + BERSERKER_SCOPE
    ),
}
SLAYER = {
    **SLAYER_NEUTRAL,
    117398: "С 117411. Урон обеих рук Raging Blow и Execute с учётом Executioner. Только второй эффект 444779",
    117411: (
        "Slayer’s Strike от Bloodthirst, обеих рук Raging Blow, четвёртого удара Rampage "
        "и основной руки Execute. Executioner усиливает Execute. "
        "При переполнении пяти стаков сроки истечения учитываются приближённо"
    ),
    117381: (
        "Требует Slayer’s Dominance (117411). Каждый стак Executioner добавляет "
        "3 п.п. к шансу крита Execute и 3% к дополнительному урону крита"
    ),
    117385: (
        "Требует Slayer’s Dominance (117411) и Sudden Death (112301). "
        "Каждый третий Slayer’s Strike сбрасывает кулдаун Execute и добавляет стак "
        "в общую ауру Sudden Death независимо от внутреннего кулдауна обычного прока. "
        "Совместное распределение счётчиков приближённое. "
        "Сочетания с Bladestorm и Reap the Storm не поддерживаются"
    ),
    136075: "Требует Slayer’s Dominance (117411). Срок каждого стака Executioner растёт с 12 до 18 с",
}
# Neutral only for the current single-target, outgoing-DPS law. Live
# 18428cd sc_warrior.cpp:818–819,2326–2336,8172–8204 and spelltext_data.inc:
# 21340,21425,21428,21517,21520. The model has no incoming damage,
# survivability term or player-health-dependent offensive multiplier.
THANE_NEUTRAL = {
    117397: "Ground Current задевает только дополнительные цели. По одной цели урон не меняется",
    117414: (
        "Исключает Storm Shield (118835). Меняет число целей и кулдаун Storm Bolt (107570). "
        "В одноцелевом списке Thane такого действия нет"
    ),
    118835: (
        "Исключает Storm Bolts (117414). Щит союзнику при Intervene. "
        "В SimC помечен NYI. В одноцелевой ротации нет Intervene и входящего урона"
    ),
    117395: (
        "Исключает Steadfast as the Peaks (118836). Снижает входящий урон, "
        "которого в этой модели нет. В SimC помечен NYI"
    ),
    118836: (
        "Исключает Keep Your Feet on the Ground (117395). Меняет выносливость и здоровье. "
        "В этой модели урон не зависит от собственного здоровья воина"
    ),
}
THANE_DAMAGE = {
    117405: (
        "Увеличивает прямой урон Bloodthirst, Bloodbath и каждого из четырёх ударов Rampage "
        "на 25%. Кровотечение Bloodbath (113344) не усиливается"
    ),
    136069: (
        "Увеличивает прямой урон каждой Lightning Strike на 10% и отдельно умножает "
        "бонусную часть крита на 1,10. Вклад входит в lightning_dps"
    ),
}
STORM_WITHOUT_THUNDER = (
    "В режиме Avatar of the Storm (117402) без ручного Avatar (112285), Thunder Clap (112205) "
    "и Thunder Blast (117382) не влияет на DPS. "
)
THANE = {
    **{
        entry: "Требует Lightning Strikes (117400). " + text
        for entry, text in (THANE_DAMAGE | THANE_NEUTRAL).items()
    },
    136735: (
        "Odyn’s Fury (385059) доступен только " + THANE_BACKGROUND + ". "
        "Строка 101 после Raging Blow. Кулдаун 45 с. Даёт 20 ярости (30 под Recklessness) "
        "и обновляет Enrage на 4 с до четырёх ударов поочерёдно обеими руками. "
        "У первого удара (385060) четыре отдельных тика с интервалом 1 с. "
        "Одна проверка Sudden Death (112301) на применение"
    ),
    117404: (
        "Требует Lightning Strikes (117400). Каждая молния даёт 15% на два заряда "
        "на общие 15 с с обновлением. Две одновременные молнии дают 27,75% на один прок. "
        "Bloodthirst или Bloodbath тратит один заряд, усиливает прямой удар на 35%, "
        "даёт 2 ярости (3 под Recklessness) и сбрасывает общий кулдаун. "
        "Кровотечение 113344 не усиливается. Частоты в power_procs_per_s и power_consumed_per_s"
    ),
    117402: (
        "Требует Lightning Strikes (117400). Вне Avatar каждая молния с вероятностью 10% "
        "даёт Avatar на 4 с без зарядов и сброса кулдауна. Молнии не продлевают активный баф. "
        "Гибрид поддерживает этот прок без ручного Avatar (112285), Thunder Clap (112205) "
        "и Thunder Blast (117382). При выборе всех трёх ручная активация выдаёт 2 заряда, "
        "обновляет их срок и сбрасывает общий кулдаун. Обе молнии Flashing Skies проверяются "
        "до включения бафа. Гибрид учитывает совместное действие Storm Surge (136070), "
        "Capacitance (136068) и Burst of Power (117404) при ручном Avatar. "
        "С фоновой Avatar матрица и гибрид допускают Recklessness (112281), "
        "Sudden Death (112301), Reckless Abandon (119139), Anger Management (134032) "
        "и все четыре ранга Rampaging Berserker (узел 110412) вместе. "
        "Odyn’s Fury (136735) доступен только с фоновой Avatar. "
        "Сочетание Deep Wounds (136451) и Recklessness доступно только в гибриде с фоновой Avatar. "
        "При ручном Avatar гибрид исключает Recklessness. "
        "Частота срабатываний в avatar_procs_per_s для аналитического расчёта "
        "и storm_procs_per_s для гибрида"
    ),
    136068: (
        STORM_WITHOUT_THUNDER
        + "Для продления нужны Lightning Strikes (117400), Thunder Clap, Thunder Blast "
        "и ручной Avatar. Каждый Thunder Blast при действующем Avatar продлевает "
        "его на 2 с независимо от числа молний. Учитывается последующее изменение приоритета "
        "и восстановления со Storm Surge (136070). Число продлений в avatar_extensions_per_s. "
        "Без Avatar of the Storm перенос за 90 с не поддерживается"
    ),
    136070: (
        STORM_WITHOUT_THUNDER
        + "Для усиления нужны Lightning Strikes (117400), Thunder Clap и ручной Avatar. "
        "Под Avatar прямой урон Thunder Clap и Thunder Blast увеличен на 50%, "
        "скорость восстановления их общего кулдауна удвоена. На границах сохраняется "
        "прогресс. Доля задержки до ближайшей точки сетки при простое в thunder_wait_rounding"
    ),
    112205: "Thunder Clap по одной цели при наличии ярости и готовности. При активной ауре Thunder Blast недоступен",
    112285: (
        "На 20 с усиливает урон атак и автоатак на 20%. "
        "При наличии Lightning Strikes умножает шанс молнии на 1,3. "
        "Базовое восстановление 90 с, без глобального кулдауна. "
        "Без Slayer’s Dominance (117411), Sudden Death (112301) и Anger Management (134032)"
    ),
    117382: (
        "Требует Lightning Strikes (117400) и Thunder Clap (112205). "
        "Bloodthirst и Bloodbath с вероятностью 35% дают стак 435615. "
        "До двух стаков с общим сроком 15 с. Даже при переполнении срок обновляется. "
        "У Fury отключены пассивные эффекты 2 и 3 таланта 435607. "
        "В режиме --blast доля времени со стаками указана в blast_uptime, приток, переполнение "
        "и истечение в blast_granted_per_s, blast_wasted_per_s и blast_expired_per_s. "
        "Sudden Death (112301) доступен без ручных Recklessness и Avatar в пределах лимита состояний"
    ),
    117394: (
        "Требует Thunder Blast (117382). Исключает Snap Induction (118833). "
        "Каждый Thunder Blast добавляет гарантированную молнию к обычному шансу. "
        "Возможны одна или две молнии, их урон входит в lightning_dps"
    ),
    118833: (
        "Требует Thunder Blast (117382) и Recklessness (112281). "
        "Исключает Flashing Skies (117394). Нажатие Recklessness даёт один стак "
        "до выбора следующей атаки и сохраняет кулдаун Thunder Clap"
    ),
    117400: "Lightning Strike от Raging Blow, Crushing Blow, Execute, Thunder Clap и Thunder Blast",
    117413: (
        "С Lightning Strikes снимает стоимость Thunder Clap в 20 ярости. "
        "Увеличивает урон и приток ярости у Thunder Clap и Thunder Blast"
    ),
    117389: "С Lightning Strikes меняет шанс молнии",
    118834: "С Lightning Strikes меняет ярость от молнии и урон обеих рук Raging Blow, Crushing Blow и Execute",
}
ROTATION = COMMON | SLAYER | THANE
PRIORITY_LISTS = ("slayer", "slayer_aoe", "thane", "thane_aoe")
# The priority list selects the subset on each single-target branch.
# The two instant buffs modify attacks without a direct damage reward.
CASTS = {
    "recklessness": "",
    "avatar": "",
    "bloodthirst": "bloodthirst_dps",
    "bloodbath": "bloodbath_dps bloodbath_dot_dps",
    "crushing_blow": "crushing_blow_dps",
    "execute": "execute_dps",
    "raging_blow": "raging_blow_dps",
    "rampage": "rampage_dps",
    "odyns_fury": "odyn_dps odyn_dot_dps",
    "whirlwind": "whirlwind_dps",
    "thunder_clap": "clap_dps",
    "thunder_blast": "blast_dps",
}
PROCS = {
    117411: "slayer_dps",
    117400: "lightning_dps",
    136451: "wounds_dps",
    137472: "rend_dps",
    112271: "gushing_dps",
}


def rotation_lists(entry):
    if entry in COMMON:
        return "slayer thane"
    if entry in SLAYER:
        return "slayer"
    if entry in THANE:
        return "thane"
    return ""


# The class spellbook contains both the generic and replacement spells.
# Resolve the Fury replacements. Thunder Blast 435607 is the talent, not
# the action. Attack 88163 is the spellbook marker for native auto attacks.
WARRIOR = {
    "auto_attack": 88163,
    "charge": 100,
    "pummel": 6552,
    "execute": 5308,
    "whirlwind": 190411,
    "bloodbath": 335096,
    "crushing_blow": 335097,
    "thunder_blast": 435222,
}
# Live 18428cd, racial_spells.inc, mask including warrior. These identities
# are not spell effect records in the local catalog.
RACIALS = {
    "lights_judgment": (255647, "Light's Judgment"),
    "bag_of_tricks": (312411, "Bag of Tricks"),
    "berserking": (26297, "Berserking"),
    "blood_fury": (20572, "Blood Fury"),
    "fireblood": (265221, "Fireblood"),
    "ancestral_call": (274738, "Ancestral Call"),
}
DIRECTIVES = {
    "snapshot_stats": ("control", "Снимок характеристик"),
    "variable": ("control", "Переменная"),
    "run_action_list": ("control", "Переход к списку"),
    "call_action_list": ("control", "Вызов списка"),
    "potion": ("consumable", "Зелье"),
    "use_item": ("item", "Применение предмета"),
}


def token(name):
    return name.lower().replace("'", "").replace(" ", "_").replace(",", "")


def apl():
    groups = defaultdict(list)
    conditions = defaultdict(list)
    with (ROOT / "apl.tsv").open(encoding="utf-8") as stream:
        for line in csv.DictReader(stream, delimiter="\t"):
            if int(line["spec"]) != FURY:
                continue
            groups[line["action"]].append(line)
            for key in sorted(set(re.findall(r"\btalent\.(\w+)", line["options"]))):
                conditions[key].append(line["line"])
    return groups, conditions


def action_rows(groups, spells, talents):
    for action, lines in groups.items():
        category, spell = "warrior", None
        if action in DIRECTIVES:
            category, name = DIRECTIVES[action]
        elif action in RACIALS:
            category = "racial"
            spell, name = RACIALS[action]
        else:
            if action == "invoke_external_buff":
                if not all("name=power_infusion" in r["options"] for r in lines):
                    raise ValueError("Check external buff identity")
                category, spell = "external", 10060
            elif action in WARRIOR:
                spell = WARRIOR[action]
            else:
                # Reject ambiguity, e.g. a second talent with the same name.
                (spell,) = [t["spell"] for t in talents if token(t["name"]) == action]
            name = spells[spell]["name"]
            if (
                category == "warrior"
                and action != "auto_attack"
                and token(name) != action
            ):
                raise ValueError(f"Different spell for {action}")
        bound = [r for r in lines if r["list"] in PRIORITY_LISTS]
        lists = [key for key in PRIORITY_LISTS if any(r["list"] == key for r in bound)]
        # A command may occur in both APLs before both state laws support it.
        single = [
            key
            for key in lists
            if key in ("slayer", "thane")
            and action in CASTS
            and (action != "odyns_fury" or key == "thane")
        ]
        selected = [r for r in bound if r["list"] in single]
        # Slayer now admits Recklessness and Sudden Death together.
        # Keep the field for consumers of the older coverage audits.
        yield dict(
            action=action,
            name=name,
            category=category,
            spell=spell,
            static_status=status(spells[spell]) if spell in spells else "",
            lines=len(lines),
            apl_sources=" ".join(f"{r['list']}@{r['line']}" for r in lines),
            two_strikes=STRIKES.get(action, ""),
            apl_priority_evaluated="yes" if bound else "no",
            priority_lists=" ".join(lists),
            priority_lines=len(bound),
            priority_if_lines=sum(r["options"].startswith("if=") for r in bound),
            rotation_lists=" ".join(single),
            rotation_action_lines=" ".join(r["line"] for r in selected),
            rotation_inactive_buff_lines="",
            rotation_reward=(
                "weapon_dps" if action == "auto_attack" else CASTS.get(action, "")
            ),
            rotation_note={
                "auto_attack": (
                    "Обе руки отдельно от выбора действия. На конечном интервале Thane при постоянной скорости "
                    "точные моменты ударов каждой руки, включая задержку второй руки при Charge"
                ),
                "charge": (
                    "При включённом стартовом Charge на конечном интервале Thane до Recklessness. "
                    "Однократно 20 ярости и физический удар по коэффициенту 126664. "
                    "Входит в общий урон без отдельного поля. Повторные перемещения не поддержаны"
                ),
                "recklessness": "До атаки в обеих ветках. При одновременной готовности применяется до Avatar",
                "avatar": "У Thane до атаки. В одноцелевом списке Slayer ручного применения нет",
                "bloodthirst": (
                    "У Thane Strength of the Mountain (117405) усиливает прямой удар на 25%. "
                    "Заряд Burst of Power (117404) усиливает удар и после расхода сбрасывает кулдаун"
                ),
                "rampage": "У Thane Strength of the Mountain (117405) усиливает каждый из четырёх ударов на 25%",
                "odyns_fury": (
                    "Только Thane с фоновой Avatar of the Storm (117402). "
                    "Прямые удары и тики 385060 учтены раздельно. "
                    "В списке Slayer пока только выбор по внешнему состоянию"
                ),
                "storm_bolt": "Только выбор по внешнему состоянию в списках Slayer. В Thane талант Storm Bolts (117414) не добавляет это действие",
                "bloodbath": (
                    "Требует Reckless Abandon (119139) и активный Recklessness (112281). "
                    "Общий кулдаун с Bloodthirst. Прямой удар 335096 и кровотечение 113344 "
                    "учтены раздельно. Каждый удар продлевает кровотечение на 6 с без сдвига тиков. "
                    "У Thane Strength of the Mountain (117405) усиливает только прямой удар на 25%. "
                    "Burst of Power (117404) тратит заряд и сбрасывает общий кулдаун после удара. "
                    "Тики каждые 3 с учитывают действующие усиления и продолжаются после Recklessness. "
                    "Частота применений в bloodbath_per_s, тиков в bloodbath_ticks_per_s"
                ),
                "crushing_blow": (
                    "Требует Reckless Abandon (119139) и активный Recklessness (112281). "
                    "Общие заряды с Raging Blow. Обе руки за одно применение в crushing_blow_per_s"
                ),
                "berserker_stance": "Фиксируется талантом. Переключение стойки не моделируется",
                "thunder_clap": "Требует таланта Thunder Clap и отсутствия стаков Thunder Blast. Общий кулдаун с Thunder Blast",
                "thunder_blast": (
                    "Требует Thunder Clap и тратит один стак 435615. Общий кулдаун 6 с до ускорения. "
                    "При двух стаках или остатке Avatar либо Thunder Blast меньше 2 с действует строка 89. "
                    "Без Avatar его остаток равен нулю. Строка 93 требует Avatar, строка 96 безусловна. "
                    "Броня не уменьшает урон. Частота применений в blast_per_s, "
                    "молний от этого удара в blast_lightning_per_s. Урон молний входит в lightning_dps"
                ),
                "execute": (
                    "Фиксированное здоровье до 20% включительно, с Massacre до 35%, "
                    "с Sudden Death при любом здоровье. В модели Fury Sudden Death сохраняет "
                    "стоимость 20–40 ярости без Improved Execute. У Slayer учтён Executioner. "
                    "Строка 52 доступна при совместном действии Recklessness и Sudden Death в списке Slayer. "
                    "Строки 61 и 63 следуют за безусловной 60. При выборе Deep Wounds (136451) строка 99 активна на Thane"
                ),
            }.get(
                action,
                "Только выбор по внешнему состоянию" if bound and not single else "",
            ),
        )


def dps_evidence(entry):
    if entry in {112268, 112279}:
        return "изменение DPS на конечном интервале Thane в Rust с фоновой Avatar"
    if entry in CONTROL:
        return "изменение в контроле двух атак"
    if entry in INACTIVE:
        return "действие недоступно в условиях контроля Rust. Урон при активации не проверен"
    if (
        entry in CLASS_NEUTRAL
        or entry in SLAYER_NEUTRAL
        or entry in FURY_NEUTRAL
        or entry in THANE_NEUTRAL
    ):
        return "нейтрален по DPS в одноцелевом контроле Rust при указанных условиях"
    if entry in {137002, 137003, 137004}:
        return "изменение DPS в одноцелевом контроле Rust. Архивная сверка с SimC только для списка Slayer"
    if entry == 136735:
        return "изменение DPS в одноцелевом контроле Rust только для списка Thane с фоновой Avatar"
    if entry in {
        112209,
        134226,
        136447,
        136454,
        112271,
        117402,
        117404,
        134032,
        136451,
    }:
        return "изменение DPS в одноцелевом контроле Rust со сверкой в SimC"
    if entry in THANE_DAMAGE or entry in {
        117398,
        136448,
        137487,
        136453,
        112270,
        137472,
    }:
        return "изменение DPS в одноцелевом контроле Rust"
    if entry in ROTATION:
        return "отдельный вклад ранга не проверен"
    return "не проверено"


def tables():
    manifest, spells, traits, _ = catalog()
    if manifest["build"] != "12.1.0.69587" or manifest["specs"]["72"] != [
        1,
        "WARRIOR_FURY",
    ]:
        raise ValueError("Check spell bindings for the new build")
    groups, conditions = apl()
    talents = [t for t in traits if FURY in t["specs"]]
    if unknown := set(conditions) - {token(t["name"]) for t in talents}:
        raise ValueError(f"Unknown APL talent references {unknown}")
    main, extra = [], []
    for t in sorted(talents, key=lambda x: (x["tree"], x["hero"], x["node"])):
        tree, entry, spell = t["tree"], t["entry"], t["spell"]
        hero = manifest["heroes"].get(str(t["hero"]))
        group = {1: "Warrior", 2: "Fury", 3: hero, 4: "Hero selector", 6: "Omnium"}[
            tree
        ]
        name = hero if tree == 4 else t["name"]
        if not group or not name or (tree == 4) != (spell == 0):
            raise ValueError(f"Invalid talent metadata for {entry}")
        rows = main if tree in (1, 2, 3) else extra
        for rank in range(1, t["ranks"] + 1):
            rows.append(
                dict(
                    tree=group,
                    hero=t["hero"] or None,
                    node=t["node"],
                    kind=KINDS[t["kind"]],
                    entry=entry,
                    rank=rank,
                    max_rank=t["ranks"],
                    granted_in_tree=FURY in t["granted"],
                    name=name,
                    spell=spell or None,
                    static_status=status(spells[spell]) if spell else "",
                    static_terms=(
                        expressions(manifest, spells[spell], t, rank) if spell else ""
                    ),
                    apl_talent_lines=" ".join(conditions.get(token(name), ())),
                    two_strikes_accepts=entry in CONTROL,
                    two_strikes_scope=CONTROL.get(entry, ""),
                    rotation_admission=rotation_lists(entry),
                    rotation_scope=ROTATION.get(entry, ""),
                    rotation_reward=PROCS.get(
                        entry, CASTS.get(token(name), "") if entry in ROTATION else ""
                    ),
                    dps_evidence=dps_evidence(entry),
                )
            )
    return {
        "fury-coverage.csv": main,
        "fury-coverage-extra.csv": extra,
        "fury-coverage-apl.csv": list(action_rows(groups, spells, talents)),
    }


def render(rows):
    stream = io.StringIO()
    out = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return stream.getvalue().encode("utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare without writing")
    args = parser.parse_args()
    for filename, rows in tables().items():
        path = DOCS / filename
        if args.check:
            if path.read_bytes() != render(rows):
                raise SystemExit(f"Out of date: {path}")
        else:
            path.write_bytes(render(rows))
        print(filename, len(rows))
