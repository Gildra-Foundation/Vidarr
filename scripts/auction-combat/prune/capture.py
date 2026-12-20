import sys,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import forever_control as c
from combat_batches import Battles

log=[]
old=c.Meter.score_many
def measure(self,requests):
 record=json.loads(json.dumps(requests))
 result=old(self,requests)
 log.append((self.stage,record,result))
 return result
c.Meter.score_many=measure
orig=Battles.measure
def log_gears(self,gears,iterations,encounter=None):
 result=orig(self,gears,iterations,encounter)
 log.append(('equipment',[[x.proto() for x in gear]for gear in gears],result))
 return result
Battles.measure=log_gears
c.main()
print(json.dumps(log,allow_nan=False))
