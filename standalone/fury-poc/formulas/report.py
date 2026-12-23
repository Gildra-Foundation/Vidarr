"""Export a standalone, searchable formula reference and one CSV row per rank."""

import csv, sys
from html import escape
from pathlib import Path
from build import generate, records

out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
rules = generate()
groups = [
    "Fury",
    "Warrior",
    "Slayer",
    "Mountain Thane",
    "Spellbook",
    "Linked",
    "Omnium",
]
titles = ["Fury", "Воин", "Slayer", "Mountain Thane", "Книга", "Замены", "Руны"]
page = [
    """<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Vidarr · Формулы Fury</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;padding:24px 4%;max-width:1100px;background:#10171e;color:#e3eaf0;font:16px/1.5 system-ui}
strong,h1,h2{color:#f3c07d}h1{margin:6px 0;font-size:clamp(28px,5vw,46px)}p{max-width:80ch}small,aside{color:#afc3cf}
nav{display:flex;gap:8px;align-items:center;position:sticky;top:0;background:#10171ef5;padding:14px 0;flex-wrap:wrap}
input,select{font:inherit;color:inherit;background:#1e2d38;border:1px solid #536674;padding:8px;border-radius:6px;max-width:100%}input{flex:1;min-width:160px}
article{border-top:1px solid #405160;padding:15px 0 22px}h2{font-size:21px;margin:6px 0}code{color:#adedd7;display:block;overflow-wrap:anywhere;font-size:15px;padding:2px 0}
summary{cursor:pointer;color:#afc3cf}details{margin-top:12px}section{padding:10px 15px;background:#192632;margin:8px 0;border-radius:5px}
aside{overflow-wrap:anywhere}a{color:#adedd7}
</style><body><small>VIDARR　 /　 RETAIL 12.1.0.69587　 /　 SIMC 18428cd　 /　 УРОВЕНЬ 81</small>
<h1>Воин · Неистовство</h1>
<p>122 таланта, 29 записей книги, 4 замены и 13 рун. Каждое правило описывает отдельное событие. Урон показан до брони, крита и внешних модификаторов.</p>
<details><summary>Как читать формулы</summary>
<p>mh_power и oh_power — эффективная сила атаки соответствующей руки с учётом оружия и штрафа левой руки. hp — максимум здоровья, current_hp — текущее здоровье, target_hp — доля здоровья цели. n — число целей, k — число стаков до события. Время в секундах. Состояния принимают 0 или 1. Для скорости speed = 1 + haste в долях.</p>
<p>m(x) = 1 + x/100. ge, lt и eq возвращают 1 при ≥, &lt; и = соответственно. aoe(n, L) = √min(1, L/min(n, 20)) × min(1, 20/n). prd_constant подбирает константу для заданного среднего шанса прока. round10 округляет до десятых. Результаты одной строки независимы. Условия события задаёт вызывающий код.</p>
<p>Ниже каждого правила приведены исходные эффекты SimC. Поля AP и SP обозначают коэффициенты. Замены и связанные удары можно найти по ID. Геометрия боя, допустимость билда и ротация не моделируются.</p></details>
<nav><input id="q" aria-label="Поиск" placeholder="Название, ID, эффект…"><select id="group" aria-label="Раздел"><option value="">Все разделы</option>"""
]
for g, title in zip(groups, titles):
    page.append(
        f'<option value="{g}">{title} · {sum(records[i]["group"]==g for i in rules)}</option>'
    )
page.append('</select><span id="count"></span></nav>')
with (out / "fury-formulas.csv").open("w", encoding="utf-8-sig", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        ["group", "spell", "name", "rank", "event", "inputs", "outputs", "source"]
    )
    for i in sorted(
        rules, key=lambda i: (groups.index(records[i]["group"]), records[i]["name"], i)
    ):
        rule = rules[i]
        r = records[i]
        g = r["group"]
        page.append(
            f'<article data-group="{g}"><small>{g}　 /　 {i}</small><h2>{escape(r["name"])}</h2>{escape(rule["event"])}'
        )
        if r.get("replace"):
            page.append(f' · заменяет {r["replace"]}')
        for rank, row in enumerate(rule["rows"], 1):
            lines = [
                k + " = " + v.replace("const { ", "").replace(" }", "")
                for k, v in row["out"].items()
            ]
            w.writerow(
                [
                    g,
                    i,
                    r["name"],
                    rank,
                    rule["event"],
                    ", ".join(row["inputs"]),
                    "\n".join(lines),
                    rule["formula"],
                ]
            )
            page.append(
                "<section>"
                + (f"<strong>Ранг {rank}</strong>" if r["ranks"] > 1 else "")
                + "".join("<code>" + escape(l) + "</code>" for l in lines)
                + "</section>"
            )
        page.append(
            "<details><summary>Данные SimC и исходное правило</summary><aside>"
            + escape(" · ".join(k + " " + v for k, v in r["meta"].items()))
            + "</aside><code>"
            + escape(rule["formula"])
            + "</code>"
        )
        for e in r["effects"]:
            page.append(
                "<p>E"
                + str(e["index"])
                + " · "
                + escape(e["kind"])
                + "<br><small>"
                + escape(e["detail"])
                + "</small></p>"
            )
        page.append("</details></article>")
page.append("""<script>
const q=document.querySelector('#q'),group=document.querySelector('#group'),count=document.querySelector('#count');
const entries=[...document.querySelectorAll('article')].map(a=>[a,a.textContent.toLowerCase()]);
function filter(){let n=0;for(const [a,text] of entries){
a.hidden=!!((group.value && a.dataset.group!==group.value)||!text.includes(q.value.trim().toLowerCase()));if(!a.hidden)n++}
count.textContent=n+' / '+entries.length}
q.oninput=group.onchange=filter;filter()
</script></body></html>""")
(out / "fury-formulas.html").write_text("\n".join(page))
