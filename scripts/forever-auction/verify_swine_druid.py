"""Independent, fixed-size replication of the noisy druid result against Swine."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest, paired
from market_jobs import demos, import_request
from native_regen import REVISIONS
from player_gear import PlayerGear
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_utility import primary


def measure(database, reference, output):
    spec = "druid-balance"
    catalog = MarketCatalog.load(database)
    player = PlayerGear(import_request(demos()[spec]), catalog)
    require((reference/"WOWSIMS-REVISION").read_text().strip()==REVISIONS["reference"],"Different engine")
    full, stripped = [], []
    batches = []
    with Reference(reference/"score") as direct, Reference(reference/"score-effect") as clean:
        for i in range(16):
            q = primary(player,6,10760)
            q["simOptions"].update(iterations=750,randomSeed=str(7340000+i*1000))
            q["encounter"]["targets"][0].update(mobType="MobTypeBeast",creatureFamily=7)
            clone = deepcopy(q)
            clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][6]["id"] += 82000000
            a,b = direct.score(q),clean.score(clone)
            require(len(a)==len(b)==750 and min(a+b)>0,"Incomplete controls")
            full.extend(a)
            stripped.extend(b)
            batches.append(dict(seed=q["simOptions"]["randomSeed"],full=digest(a),
                                stripped=digest(b),**paired(b,a,1)))
            print(i,flush=True)
    result = dict(spec=spec,family=7,samples=len(full),batches=batches,**paired(stripped,full,1))
    output.write_text(json.dumps(result,indent=2)+"\n")
    print(result["dpsPerUnit"],result["standardError"])


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("database","reference","output"):
        parser.add_argument("--"+key,type=Path,required=True)
    measure(**vars(parser.parse_args()))
