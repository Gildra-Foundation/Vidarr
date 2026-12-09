"""Cross-check every legal locked-offhand result with attack instrumentation."""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from calibrate import digest
from inventory import WOWSIMS
from player_gear import Worn
from reference_calibrate import Reference
from variants import MarketCatalog
from verify_dev_gear import require
from verify_ironweave_ranking import inputs
from verify_mainhand_events import events
from verify_mainhand_search import body


def run(database,reference,probe,folder):
    for path in (reference,probe):
        require((path/"WOWSIMS-REVISION").read_text().strip()==WOWSIMS,"Different WoWSims")
    case = json.loads((folder/"paired.json").read_bytes())
    player,_ = inputs("paired",MarketCatalog.load(database),body)
    rows = []
    with Reference(probe/"score-attack") as counted,Reference(reference/"score-effect") as direct:
        for record in [dict(id=6220,samples=case["samples"]),*case["rows"]]:
            gear = list(player.original)
            gear[14] = Worn(record["id"])
            require(player.valid(gear) and gear[15].base==18463,"Wrong off-hand")
            scores = player.fight(direct,gear)
            stats = events(counted,player.request,scores)
            require(digest(scores)==record["samples"] and stats["main"]==0 and stats["ranged"]>0,
                    "Unexpected locked attack or results")
            if record["id"]==9478:
                clone = deepcopy(player.request)
                clone["raid"]["parties"][0]["players"][0]["equipment"]["items"][14]["id"] += 82000000
                require(direct.score(clone)==scores,"Changed locked result")
                stats["clone"] = digest(scores)
            rows.append(record|stats)
    (folder/"locked-events.json").write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","reference","probe","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    run(**vars(parser.parse_args()))
