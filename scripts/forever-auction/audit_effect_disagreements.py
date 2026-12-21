"""Reconcile both 750-pair screens and pool the four series for noisy estimates."""
import argparse
import csv
import json
from math import sqrt, isfinite
from pathlib import Path
from statistics import mean

from audit_remaining_effects import samples
from calibrate import digest
from inventory import FOREVERSIMS, WOWSIMS
from variants import CATALOG_SHA256, MarketCatalog
from verify_dev_gear import require
from verify_effect_disagreements import COUNT, SEED, select
from verify_effect_seeds import SEEDS
from verify_remaining_effects import pool


def combine(rows):
    n = COUNT * len(rows)
    avg = mean(r["dpsPerUnit"] for r in rows)
    ss = sum(COUNT * ((COUNT-1)*r["standardError"]**2 + (r["dpsPerUnit"]-avg)**2) for r in rows)
    se = sqrt(ss/(n-1)/n)
    return dict(pairs=n, delta=avg, se=se, includesZero=abs(avg)<=1.96*se)


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def audit(database,screen,folder):
    catalog = MarketCatalog.load(database)
    selected = select(screen)
    sources = pool(screen/"remaining.csv",catalog)
    with (screen/"shared.csv").open(encoding="utf-8-sig") as f:
        initial = {int(r[0]):r for r in list(csv.reader(f,delimiter=";"))[1:]
                   if selected.get(int(r[0]))==(r[2],r[3])}
    series = {}
    extra = set()
    for index,(name,rev) in enumerate((("primary",WOWSIMS),("native",FOREVERSIMS))):
        for r in read(folder/(name+".jsonl")):
            i = r["id"]
            require((name,i) not in series and selected[i]==(r["spec"],r["slot"]) and
                    r["seed"]==SEED and r["iterations"]==COUNT and r["revision"]==rev and
                    r["catalog"]==CATALOG_SHA256 and r["item"]==digest(catalog.items[i]) and
                    r["sources"]==json.loads(json.dumps(sources[i])) and isfinite(r["mean"]) and r["mean"]>0,
                    "Unexpected measurement")
            changed = samples(r,COUNT)
            require(changed==(int(initial[i][5+index])>0),"Divergence changed direction")
            series[name,i] = [r]
            if changed and combine([r])["includesZero"]:
                extra.add((name,i))
    require(len(series)==2*len(selected) and extra=={("primary",11086),("primary",17943),("native",13408)},
            "Unexpected sample coverage")
    for r in read(folder/"seeds.jsonl"):
        key = r["engine"],r["id"]
        group = series[key]
        fields = ["spec","slot","clear"]
        if key[0]=="native":
            fields += ["nativeItem","effects","statsChanged","unresolvedChanged"]
        require(key in extra and r["iterations"]==COUNT and r["seed"] in SEEDS and
                all(r[k]==group[0][k] for k in fields) and isfinite(r["mean"]) and r["mean"]>0 and
                all(r["seed"]!=x["seed"] and r["full"]!=x["full"] for x in group),"Invalid repeat")
        samples(r,COUNT)
        group.append(r)
    require(all(len(series[k])==1+len(SEEDS) for k in extra),"Missing repeated trials")
    results = {}
    for i,(spec,slot) in selected.items():
        name = "primary" if int(initial[i][5]) else "native"
        results[i] = dict(engine=name,**combine(series[name,i]))
    with (folder/"comparison.csv").open("w",encoding="utf-8-sig",newline="") as stream:
        writer = csv.writer(stream,delimiter=";")
        writer.writerow(["ID","Предмет","Специализация","Слот","Изменено WoWSims / 750","Изменено ForeverSims / 750",
                         "Движок","Пар","Средняя разница DPS","Стандартная ошибка","Интервал включает 0"])
        for i,r in results.items():
            writer.writerow(initial[i][:4]+[COUNT-series[k,i][0]["identicalFights"] for k in ("primary","native")]+
                            [r["engine"],r["pairs"],r["delta"],r["se"],int(r["includesZero"])])
    summary = dict(pairs=sum(len(v)*COUNT for v in series.values()),results=results)
    (folder/"summary.json").write_text(json.dumps(summary,indent=2,allow_nan=False)+"\n")
    return summary


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","screen","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    print(audit(**vars(parser.parse_args()))["pairs"])
