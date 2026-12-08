"""Export complete preset equipment and set membership from pinned catalogs."""
import argparse
import hashlib
import json
from pathlib import Path

from inventory import FOREVERSIMS
from native_sets import OUTPUT, RULES
from variants import CATALOG_SHA256, MarketCatalog
from verify_native_drops import controls


def verify(database,native,reports):
    catalog=MarketCatalog.load(database)
    if (native/"FOREVERSIMS-REVISION").read_text().strip()!=FOREVERSIMS:
        raise ValueError("Unexpected preset revision")
    presets={s:gear for s,(_,_,gear,_) in controls(native,catalog)}
    members={}
    for key,rule in RULES.items():
        rows=[item for item in catalog.items.values()
              if item.get("setId")==int(key) or item.get("setName")==rule["name"]]
        members[key]=sorted(item["id"] for item in rows)
    data=dict(catalog=CATALOG_SHA256,engine=FOREVERSIMS,sets=hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
              presets=presets,members=members)
    (reports/"native-sets.json").write_bytes(OUTPUT.read_bytes())
    (reports/"native-membership.json").write_text(json.dumps(data,indent=2,sort_keys=True)+"\n")
    print(len(presets),"controls",len(members),"sets",sum(map(len,members.values())),"member references")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("database","native","reports"):
        parser.add_argument("--"+key,type=Path,required=True)
    verify(**vars(parser.parse_args()))
