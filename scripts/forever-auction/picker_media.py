"""Generate picker-only metadata from the same pinned combat and loot sources."""
from collections import defaultdict
import gzip
import json
from pathlib import Path
import re
import sys
from variants import MarketCatalog, CATALOG_SHA256, raid_items, raid_effects
from raid_data import REVISION

WEB=Path(__file__).resolve().parents[2]/"apps/web"
OUTPUT=WEB/"data/wow/forever/picker-media.json"


def generate(database):
    catalog=MarketCatalog.load(database)
    library={}
    for file in (WEB/"data/wow/forever/database/item").glob("[0-9]*.json.gz"):
        with gzip.open(file) as f:
            library.update({int(k):v for k,v in json.load(f).items()})
    instances=json.loads((WEB/"components/wow/forever/instanceSupplement.json").read_bytes())
    drops={x["id"]:x for d in instances.values() for x in d["loot"]}
    icons=defaultdict(set)
    direct={}
    for i,record in catalog.items.items():
        name=record.get("icon")
        row=drops.get(i)
        if row and row["name"]["en"]==record["name"]:
            icon=re.fullmatch(r"/images/wow/forever/icons/(\d+)\.webp",row["icon"])
            if icon and (WEB/"public"/row["icon"].lstrip("/")).is_file():
                direct[i]=int(icon[1])
            elif row["icon"]==f"/images/wow/forever/icons/item-{i}.jpg" and (WEB/"public"/row["icon"].lstrip("/")).is_file():
                direct[i]=row["icon"]
        file_id=direct.get(i) or library.get(i,{}).get("icon")
        if name and isinstance(file_id,int):
            icons[name].add(file_id)
    local={int(f.stem) for f in (WEB/"public/images/wow/forever/icons").glob("*.webp") if f.stem.isdigit()}
    raid_icons=json.loads(Path(__file__).with_name("raid-icons.json").read_bytes())
    for ident,filename in raid_icons.items():
        path="/images/wow/forever/icons/raid/"+filename
        if not re.fullmatch(r"[a-z0-9_]+\.(png|jpg)",filename) or not (WEB/"public"/path[1:]).is_file():
            raise ValueError(f"Missing raid icon for {ident}")
        direct[int(ident)]=path
    raid_ids={row['id'] for row in raid_items()+raid_effects()['owned']}
    extra={}
    for i,row in catalog.items.items():
        if i not in raid_ids and library.get(i,{}).get("icon"):
            continue
        options=icons[row.get("icon")]
        icon=direct.get(i) or (next(iter(options)) if len(options)==1 else None)
        scaling=row.get("scalingOptions",{}).get("0",{})
        extra[i]=[row["name"],icon,row.get("quality"),scaling.get("ilvl"),row.get("reqLvl"),
                  drops[i]["slot"] if i in direct and i in drops else None,scaling.get("stats",{})]
        if i in raid_ids and row.get("weaponSpeed"):
            extra[i].append(dict(speed=round(row["weaponSpeed"]*1000),
                                 damage=f'{scaling["weaponDamageMin"]}–{scaling["weaponDamageMax"]}'))
    loot=json.loads(Path(__file__).with_name("verified-loot.json").read_bytes())
    verified={x["id"] for d in loot["sources"].values() for x in d["drops"]}
    missing=[i for i in verified if not library.get(i,{}).get("icon") and not extra[i][1]]
    if missing:
        raise ValueError(f"Missing picker media for verified drops {missing}")
    print("Picker metadata",len(extra),"extra rows,",len(verified),"unique verified drops with icons,",
          sum(not x[1] for x in extra.values()),"other catalog items without verified artwork")
    return dict(catalog=CATALOG_SHA256,raidRevision=REVISION,raidIds=sorted(raid_ids),local=sorted(local),extra=extra)


if __name__=="__main__":
    text=json.dumps(generate(Path(sys.argv[1])),sort_keys=True,ensure_ascii=False,separators=(",",":"))+"\n"
    if sys.argv[2:]==["--write"]:
        OUTPUT.write_text(text)
    elif OUTPUT.read_text()!=text:
        raise SystemExit("Picker metadata has changed")
