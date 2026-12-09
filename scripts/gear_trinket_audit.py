"""Reconcile both trinket slots, the zero-gain search, and localized DEV screenshots."""
from collections import defaultdict
from itertools import product

from gear_axe_audit import NEW as OLD
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "dc7e8312f9d4a45178a4c5014aa6f83afe182509"
WEB = "wowarcana-dev-web:bab8902ea"
PREVIOUS = (
    ("forever-coverage","75379cbab2378928ccebfd13109d7d113e0e71870e98c8838b797e9580322fe5"),
    ("remaining","b4bb7b2805b55ea8139b5baa40bfc3ab250d9e0991a5eac76bbed9651cf75df1"),
)
SPELLS = {18370:[1302264],11832:[15646],18371:[1302205]}
SPECS = ("rogue-combat","warrior-fury")


def controls(root):
    pinned(root/"table.json","38b3aff3ea17bef425cc209f2667e2a833c21abef0836d11350e91ca1e792ece")
    table = read(root,"table")
    samples = []
    domain = defaultdict(list)
    preview = read(root,"preview")
    for spec in sorted({s[0] for s in table["rows"]}):
        rows = read(root/"profiles",spec)
        require(not rows["skipped"],"Unexpected trinket exclusions")
        for r in rows["rows"]:
            i,slot = r["id"],r["slot"]
            key = f"{spec}-{i}-{slot}"
            native = preview[key]
            require(r["spec"]==spec and r["samples"]==r["nativeSamples"]==750 and r["sources"]
                    and r["primary"]==r["stripped"] and r["after"]==r["diagnostic"]==r["injected"]
                    and r["effects"]==SPELLS[i] and native["dps"]==r["nativeDps"]
                    and native["changes"]=={slot:i} and native["emptySlots"]==[]
                    and (native.get("noIncomingMelee") if i==18370 else
                         spec in SPECS and native["unmodeledUtilitySpells"]==SPELLS[i]),"Invalid trinket trial")
            if spec in SPECS and slot=="trinket2":
                empty = preview[key+"-empty"]
                require(empty["emptySlots"]==[slot] and empty["dps"]==native["dps"]
                        and (empty["gain"]>1.96*empty["standardError"] if i==18370 else
                             empty["gain"]==empty["standardError"]==0),"Unexpected empty trinket")
            samples.append([spec,i,slot,r["item"],r["row"],r["trial"],r["after"]])
            race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
            domain[i].append(f"{spec} / {slot} / {race}")
    require(sorted(samples)==table["rows"] and len(samples)==26 and len(preview)==32,"Changed trinket coverage")
    return domain


def rankings(root,after=False):
    for spec,i in product(SPECS,(18370,11832)):
        key = f"{spec}-{i}"
        old = read(root/"before",key)
        pool = read(root/"rank",key)
        best = old["bestDps"]
        expected = old|dict(revision=NEW)
        rows = {r["id"]:r for r in pool["rows"]}
        require(old["revision"]==OLD and old["foreignGuestHTTP"]==404 and old["slots"]==[13]
                and old["locations"]==["dire-maul" if i==18370 else "blackrock-depths"]
                and old["domainExhausted"] and old["scored"]==len(rows)+1
                and old["visited"]==int(old["domainSize"])==len(rows)+2
                and old["simulationFights"]==750*old["scored"] and old["baselineDps"]==pool["baseline"]
                and pool["rejected"]==[11815 if spec=="rogue-combat" else 22321],"Wrong trinket domain")
        winner = pool["winner"]
        if winner is None:
            require(spec=="rogue-combat" and i==11832 and not best["changes"] and best["gain"]==0
                    and all(r["identicalFights"]==750 for r in rows.values()) and "native" not in old,
                    "Unexpected zero-gain upgrade")
        else:
            swap, = best["changes"]
            require(winner==swap["item"]["id"]==max(rows,key=lambda j:rows[j]["dps"])
                    and abs(best["gain"]-rows[winner]["dpsPerUnit"])<1e-8 and swap["oldItem"]=={}
                    and best["gain"]>1.96*best["gainStandardError"],"Unexpected trinket winner")
            if i==18370:
                require(winner==18370 and rows[18371]["identicalFights"]==750 and
                        old["native"]=={"unsupported":True},"Wrong Vigilance comparison")
                expected["native"] = read(root,"preview")[key+"-trinket2-empty"]
            else:
                require(spec=="warrior-fury" and winner==11815 and old["native"]["gain"]>0,
                        "Changed Hand of Justice result")
        if after:
            require(read(root/"after",key)==expected,"Different live trinket result")


def audit(root,write=False):
    pinned(root/"names.json","992e53617d69519e62d6dafaf98a8b70000ff7e932a71ffc07be98a4e3114de3")
    domain = controls(root)
    rankings(root,True)
    require(read(root,"preview")==read(root,"replay"),"Different replay")
    charm, = read(root,"ui/forever-vigilance-dev")
    axes = read(root,"ui/forever-axes-dev")
    require(len(axes)==2 and len(read(root,"names"))==10,"Missing localized comparisons")
    for page in [charm,*axes]:
        index, = page["slots"]
        name = {13:"vigilance-charm",14:"axes-main",15:"axes-off"}[index]
        job = (read(root,"after/rogue-combat-18370") if index==13 else
               read(root.parent/"forever-axes-dev/after",name.split("-")[1])|dict(revision=NEW))
        require(all(page.get(k)==v for k,v in job.items() if k not in ("domainSize","visited","effectRevision"))
                and len(page["rows"])==4 and {(r["lang"],r["width"]) for r in page["rows"]}
                ==set(product(("ru","en"),(390,1440))),"Missing browser results")
        for r in page["rows"]:
            if index==14:
                require(r["bosses"]==["Дурген Горемолот" if r["lang"]=="ru" else "Durgen Dirgehammer"],
                        "Wrong boss name")
            shot = root/"ui"/f'forever-{name}-{r["lang"]}-{r["width"]}.png'
            require(not r["errors"] and not r["clipped"] and not r["overflow"] and "DPS · Δ" in r["line"]
                    and r["primaryError"].startswith("± ") and shot.read_bytes().startswith(b"\x89PNG")
                    and shot.stat().st_size>10000,"Bad trinket or axe screenshot")
    coverage(root,domain,write,items=858,placements=2293,previous=PREVIOUS)
