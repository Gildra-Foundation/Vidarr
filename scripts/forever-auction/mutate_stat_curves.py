"""Targeted mutation checks. Change one expression in an isolated copy and run real tests."""
from pathlib import Path
import os
import subprocess
import sys
import tempfile

# (module, fault, original, replacement, targeted unittest)
FORECAST = "test_stat_curves.Forecast.test_"
GUARD = "test_stat_corners.StatCorners.test_"
CACHE = FORECAST+"cache_context_private_and_interruptible"
ANCHOR = FORECAST+"generated_anchors_and_monotonicity"
MIXED = FORECAST+"diminishing_slope_and_interaction_applied_once"
PAIR = FORECAST+"multislot_delta_order_and_splitting"
CAP = FORECAST+"hit_after_observed_plateau"
REMOVAL = FORECAST+"removing_hit_when_the_local_weight_is_zero"
NOISE = FORECAST+"flat_mean_with_disagreeing_fights_is_noise"
REPRICE = FORECAST+"reprice_or_reorder_lots_does_not_move_a_stat_threshold"
SCOPE = FORECAST+"curve_outside_corner_axes_and_multi_axis_interaction"
CROSS = FORECAST+"crossing_survives_even_against_a_dominant_prediction"
INSTANCE = "test_weight_accuracy.WeightAccuracy.test_"
SWAP = "test_weight_accuracy.SwapCalibration.test_"
PAIRED = SWAP+"paired_residual_preserves_interaction_and_checks_receipts"
MUTANTS = {
    "player_gear": [
        ("omit owned enchant","if worn.enchant:","if False:",INSTANCE+"stat_location_invariance_generated"),
        ("double enchant","stats.get(i,0)+value","stats.get(i,0)+2*value",INSTANCE+"replacement_loses_only_fitting_enchant_even_without_upgrade_market"),
    ],
    "swap_calibration": [
        ("reverse paired residual","x-y for x,y","y-x for x,y",PAIRED),
        ("double count stat prediction","-estimate(gear)","+estimate(gear)",PAIRED),
        ("probe unaffordable changes","player.receipt(gear,book,budget) is not None","True",PAIRED),
        ("split hands","(11,13,15)","(11,13)",SWAP+"group_equipment_dependencies_and_reject_noise"),
        ("trust noisy changes","if abs(residual)>2","if abs(residual)>0",SWAP+"group_equipment_dependencies_and_reject_noise"),
        ("disable sampling","min(24,limit//3)","0",SWAP+"quick_reuses_probes_and_full_visits_all_baskets"),
    ],
    "stat_curves": [
        ("discard paired uncertainty","return 3*((1-t)","return 0*((1-t)",FORECAST+"paired_uncertainty_propagates_to_both_objectives"),
        ("skip noisy plateau confirmation","if uncertain:","if False:",FORECAST+"confirm_noisy_plateau_without_mixing_fight_counts"),
        ("accept arbitrary curvature","residual>max(1e-8,2*uncertainty)","residual>0",FORECAST+"noise_alone_must_not_replace_a_linear_forecast"),
        ("unbounded refinement","min(2,CONFIRM_POINTS-len(points[i]))","6",FORECAST+"refinement_keeps_room_for_confirmation_on_both_sides"),
        ("ignore negative edge","x < self.knots[0][0]","False",SCOPE),
        ("clip above range","return None\n        for (lo","return self.knots[-1][1]\n        for (lo",SCOPE),
        ("constant interval","a+(b-a)*((x-lo)/(hi-lo))","a",FORECAST+"partial_removal_crosses_negative_knee"),
        ("flip signed gain","v-b for v,b","b-v for v,b",ANCHOR),
        ("absolute stat loss","v-b for v,b","abs(v-b) for v,b",REMOVAL),
        ("drop midpoint","lo,hi,lo//2,hi//2","lo,hi",CAP),
        ("discard adaptive probes","for _ in range(2):","for _ in range(0):",FORECAST+"unknown_knee_and_no_false_plateau_for_a_linear_gain"),
        ("noise means capped","not any(diffs)","not current",NOISE),
        ("drop noise guard",'"noise","falling"','"falling"',NOISE),
        ("miss decreasing efficiency","current < .75*slope","False",MIXED),
        ("miss cap on removal","min(0,x)","0",REMOVAL),
        ("forget changed ranges","[profile,axes,SEEDS","[profile,SEEDS",CACHE),
        ("share profiles","[profile,axes,SEEDS","[axes,SEEDS",CACHE),
        ("share probe seeds","axes,SEEDS,ITERATIONS","axes,ITERATIONS",FORECAST+"cache_seed_protocol_and_bad_measurements"),
        ("cache invalid numbers","not all(map(math.isfinite,v))","False",FORECAST+"cache_seed_protocol_and_bad_measurements"),
        ("skip cancellation","progress(used,used)","pass",CACHE),
        ("double cold cost","False,cost","False,cost*2",CACHE),
    ],
    "stat_corners": [
        ("drop slope uncertainty","if errors:","if False:",INSTANCE+"uncertain_slope_protects_a_cheap_swap_in_both_directions"),
        ("ignore hand stats","delta.update(values(item))","if slot<14: delta.update(values(item))",INSTANCE+"joint_gain_uses_total_change_including_enchants_and_hand_stats"),
        ("omit enchant ranges","allow_enchant=True","allow_enchant=False",INSTANCE+"calibration_and_boundary_candidates_include_enchant_losses"),
        ("drop shortlist reserve","*leaders,*reserved,","*leaders,",FORECAST+"large_market_reserves_a_real_probe_on_both_sides_of_plateau"),
        ("lose one side of a cap","delta>=knee","delta>knee",FORECAST+"large_market_reserves_a_real_probe_on_both_sides_of_plateau"),
        ("skip zero slope ratings","or a[0] in RATINGS","",FORECAST+"market_with_only_capped_hit_and_removal"),
        ("drop curve outside corners","for c in self.curves]))","for c in ()]))",SCOPE),
        ("double count curve","joint += gain-self._local_slopes.get(c.stat,0)*x","joint += gain",MIXED),
        ("remove interaction","joint = self._surface(delta)","joint = self._surface({}) if self._surface(delta) is not None else None",MIXED),
        ("accumulate wrong sign","delta.update(values(item))","delta.subtract(values(item))",PAIR),
        ("skip crossing protection","or not math.isfinite(error)","",CROSS),
        ("ignore efficiency","or (cost and hi>0 and hi>=value*cost)","",GUARD+"guard_preserves_disagreement_price_and_unsafe_replacements"),
        ("zero uncertainty","margin = abs(baseline)*MARGIN","margin = 0",GUARD+"margin_and_out_of_box_never_discard_a_close_buy"),
    ],
    "market_search": [
        ("forget context on resume",'or resume.get("curveProfile")!=status["curveProfile"]',"",FORECAST+"resume_rejects_replaced_curve_identity"),
        ("skip full tail",'if mode=="full":','if False:',GUARD+"cache_identity_complete_search_and_resume"),
        ("exceed shared budget","player.receipt(g,book,budget)","player.receipt(g,book,budget*2)",FORECAST+"beam_cannot_spend_budget_twice"),
        ("reverse DPS order","(-dps,cost,g)<","(-dps,cost,g)>",REPRICE),
        ("reward expensive buys","gain*COPPER_PER_GOLD/cost","gain*COPPER_PER_GOLD*cost",REPRICE),
    ],
}


def main():
    root = Path(__file__).resolve().parent
    killed = 0
    with tempfile.TemporaryDirectory() as tmp:
        def run(test):
            result = subprocess.run([sys.executable,"-B","-m","unittest","-q",test],cwd=tmp,
                                    env=dict(os.environ,PYTHONPATH=str(root)),text=True,capture_output=True,timeout=90)
            if "Ran " not in result.stderr or "Failed to import" in result.stderr:
                raise RuntimeError(result.stderr)
            return result.returncode
        rules = "equipment-rules.json"
        (Path(tmp)/rules).write_bytes((root/rules).read_bytes())
        for suite in ("test_stat_curves","test_stat_corners","test_weight_accuracy"):
            if run(suite):
                raise RuntimeError("Baseline suite is not green")
        for module,changes in MUTANTS.items():
            path = Path(tmp)/(module+".py")
            original = (root/path.name).read_text()
            for name,old,new,test in changes:
                if old not in original:
                    raise RuntimeError(f"Missing mutation site for {name}")
                code = original.replace(old,new,1)
                compile(code,str(path),"exec")
                path.write_text(code)
                detected = bool(run(test))
                print("killed" if detected else "SURVIVED",module,name,flush=True)
                killed += detected
            path.unlink()
    total = sum(map(len,MUTANTS.values()))
    print(f"{killed}/{total} killed")
    return int(killed!=total)


if __name__=="__main__":
    sys.exit(main())
