"""Test Fist of Stone bonus armor and the isolated priest armor channel."""
import argparse
import json
from pathlib import Path

from calibrate import digest
from native_armor import BONUS
from reference_calibrate import Reference, perturb
from variants import MarketCatalog
from verify_defensive_gear import channels
from verify_dev_gear import require
from verify_mainhand_events import SPECS
from verify_native_drops import controls
from verify_utility import primary


def measure(database,bundle,stats,folder):
    separate = channels(database,bundle,stats,folder/"armor.json",effects=(17943,),specs=SPECS,
                        slot_index=14,expected=3)
    require(separate=={("priest-shadow",17943,"main_hand")},"Unexpected separate armor")
    player = dict(controls(bundle,MarketCatalog.load(database)))["priest-shadow"][-1]
    q = primary(player,14,17943)
    q["simOptions"]["iterations"] = 750
    with Reference(stats/"score") as direct:
        full = direct.score(q)
        plain = direct.score(perturb(q,BONUS,-40,14))
    require(full==plain and len(full)==750 and min(full)>0,"Bonus armor affects priest DPS")
    (folder/"priest.json").write_text(json.dumps(dict(request=digest(q),full=digest(full),plain=digest(plain)))+"\n")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("database","bundle","stats","folder"):
        parser.add_argument("--"+name,type=Path,required=True)
    measure(**vars(parser.parse_args()))
