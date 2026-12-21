"""Insert trace points into a disposable engine source tree only."""
from pathlib import Path
import shutil
import sys


def insert(file,anchor,extra,before=False):
    data = file.read_text()
    if data.count(anchor)!=1:
        raise ValueError(f"Different engine source at {file.name} {anchor}")
    file.write_text(data.replace(anchor,extra+anchor if before else anchor+extra))


def forever(root):
    core = root/"sim/core"
    shutil.copyfile(Path(__file__).with_name("trace.go.txt"),core/"rotation_trace.go")
    insert(core/"apl_action.go","func (action *APLAction) Execute(sim *Simulation) {",
           "\n\tprobeTrace.record(sim,1,uint64(hash(action.entryPath)))")
    insert(core/"spell.go","func (spell *Spell) applyEffects(sim *Simulation, target *Unit) {",
           "\n\tprobeTrace.effect(sim,spell,target)")
    insert(core/"sim.go","sim.runPendingActions()\n\tsim.Cleanup()",
           "\n\tif sim.auctionSamples { probeTrace.save(sim.currentSeed) }")
    insert(core/"rand.go","return result ^ (result >> 31)",
           "probeTrace.draw(sm.start,result ^ (result >> 31))\n\t",True)


def retail(root):
    for name in ("action/action.cpp","sim/sim.cpp","util/rng.cpp","player/player.cpp"):
        path = root/name
        path.write_text('#include "trace.hpp"\n'+path.read_text(encoding="utf-8-sig"))
    insert(root/"action/action.cpp","void action_t::execute()\n{",
           "\n  audit::fight.action(1,internal_id,player->actor_index,target?target->actor_index:0,sim->current_time().total_millis());")
    insert(root/"player/player.cpp","    if ( a->action_ready() )\n    {\n      // Execute variable operation, and continue processing",
           "\n      audit::fight.action(2,a->internal_id,actor_index,a->target?a->target->actor_index:0,sim->current_time().total_millis());")
    insert(root/"util/rng.cpp","const uint64_t result = s[0] + s[3];","\n  audit::fight.draw(result);")
    insert(root/"sim/sim.cpp",'      if ( const char* trace = std::getenv( "GILDRA_SIMC_CAPTURE" ) )',
           '      audit::fight.save(seed);\n',True)


if __name__=="__main__":
    {"forever":forever,"retail":retail}[sys.argv[1]](Path(sys.argv[2]))
