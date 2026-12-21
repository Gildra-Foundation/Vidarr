"""Check the closed preset warning without permitting a change in game calculations."""
from itertools import product

from gear_regen_audit import read, require


def audit(folder,previous):
    for phase in ("before","after","final"):
        snap = read(folder,"smoke-"+phase)
        expected = previous if phase=="before" else previous | {"webImage":"wowarcana-dev-web:c62960557"}
        require(snap==expected | {"checkedAt":snap["checkedAt"]},"Wrong DEV release")
    for key,old,new in zip(("smelting","revival"),read(folder,"before/forever-stationary-dev"),
                           read(folder,"ui/forever-stationary-dev"),strict=True):
        negative = key=="smelting"
        native = new["native"]
        require(new["foreignGuestHTTP"]==404 and (native["gain"] < -1.96*native["standardError"])==negative
                and new["bestDps"]["gain"]>1.96*new["bestDps"]["gainStandardError"],"Unexpected control")
        require(len(new["rows"])==4 and {(r["lang"],r["width"]) for r in new["rows"]}==
                set(product(("en","ru"),(390,1440))),"Missing browser controls")
        for r in new["rows"]:
            ru = r["lang"]=="ru"
            warning = "В примере ForeverSims DPS ниже" if ru else "DPS drops in the ForeverSims preset"
            neutral = "Проверка на примере ForeverSims" if ru else "ForeverSims preset check"
            require(r.pop("summary")== (warning if negative else neutral) and not r["overflow"]
                    and not r["errors"] and not r["clipped"],"Wrong closed label or layout")
            for suffix in ("","-closed"):
                shot = folder/"ui"/f'forever-stationary-{key}-{r["lang"]}-{r["width"]}{suffix}.png'
                require(shot.read_bytes().startswith(b"\x89PNG") and shot.stat().st_size>10000,"Missing image")
        require(new==old,"Changed recommendations or descriptions")
    return snap
