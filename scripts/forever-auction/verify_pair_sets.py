"""Verify the single-use set comparator retains both generic effect handlers."""
import argparse
import json
from pathlib import Path
from statistics import mean

from calibrate import digest, paired
from market_jobs import import_request
from player_gear import PlayerGear, Worn
from set_effects import simulate
from variants import MarketCatalog
from verify_armor_swaps import control
from verify_dev_gear import require


def test(database,stock,patched,out):
    catalog = MarketCatalog.load(database)
    rows = []
    for item in (6220,14576,13408):
        request = import_request(control("rogue-combat",14))
        request["simOptions"] = dict(iterations=750,randomSeed="3241701",useLabeledRands=True)
        gear = request["raid"]["parties"][0]["players"][0]["equipment"]["items"]
        gear[4],gear[8],gear[14] = {"id":6473},{},{"id":item}
        player = PlayerGear(request,catalog)
        before = player.original
        after = before[:8]+(Worn(10410,0),)+before[9:]
        require(player.valid(before) and player.valid(after),"Invalid control")
        def compare(bundle):
            result = simulate(bundle, request, before, after)
            bonuses = result["gained"]["bonuses"]
            require(len(bonuses)==1 and bonuses[0]["id"]==162 and bonuses[0]["count"]==2
                    and not result["lost"]["bonuses"],"Wrong threshold")
            return result["gained"]["scores"]
        a,b = compare(stock),compare(patched)
        require(len(a)==len(b)==750 and ((a==b) if item==6220 else mean(b)>mean(a)),"Set control mismatch")
        rows.append(dict(id=item,stock=digest(a),patched=digest(b),**paired(a,b,1)))
        print(item, mean(a),mean(b),flush=True)
    out.write_text(json.dumps(rows,indent=2)+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","stock","patched","out"):
        parser.add_argument("--"+name,required=True,type=Path)
    test(**vars(parser.parse_args()))
