from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from gear_acceptance import RAIDS, localized_comparison, set_catalog, retail_browser, live_price_views, raid_guard, mob_views, price_comparison, threshold_samples, threshold_views, armor_views, armor_swaps, armor_placement, paired_samples, npc_quotes, bank_control, count_controls, live_artifacts, restored_domain, missing_rates, bag_copies, bag_proof, roll_domain, healing_outcome, inventory_rank_proof, isolated_member, vault_rollover, vault_export_week, secondary_coverage, same_continuation, native_match, native_probe, tank_parity, role_parity, role_routes, role_swaps, confirmed, crafting_matches, evaluate, matches_replay, price_matches, verified_load, raid_coverage, route_coverage


class Acceptance(unittest.TestCase):
    def test_wowhead_observation_requires_exact_source_and_time_without_counts(self):
        from gear_acceptance import wowhead_observation
        route=dict(location="scholomance",npcId=10506)
        row=dict(npc=10506,item=13960,provider="Wowhead",percent=18.96,
                 href="https://www.wowhead.com/forever/item=13960/heart-of-the-fiend",
                 minutesForTen=52.7,minutesForTwenty=105.5)
        self.assertTrue(wowhead_observation(row,route,13960))
        for change in (dict(kills=10),dict(provider="NeverFF"),dict(href=""),dict(minutesForTwenty=105)):
            self.assertFalse(wowhead_observation(row|change,route,13960))
        self.assertFalse(wowhead_observation(None,route,13960))
        self.assertFalse(wowhead_observation(row,route|dict(npcId=10507),13960))
        self.assertFalse(wowhead_observation(row,route,13961))

    def test_rogue_corrections_are_bound_to_exact_slots_and_results(self):
        from gear_hand_audit import rogue_placements
        additions = rogue_placements()
        expected = {("rogue-combat", item, slot) for item in (1292, 5196, 6692, 18347)
                    for slot in ("main_hand", "off_hand")}
        expected.add(("rogue-combat", 270256, "main_hand"))
        self.assertEqual(set(additions), expected)
        self.assertEqual(len({result for _, result in additions.values()}), 9)
        for record, result in additions.values():
            self.assertRegex(record, "^[a-f0-9]{64}$")
            self.assertRegex(result, "^[a-f0-9]{64}$")


    def test_inventory_armor_requires_independent_probe_and_refusal(self):
        from gear_inventory_audit import armor_control
        measured = dict(direct="a", probe="a", diagnostic="a", without="b")
        refused = dict(refused="different armor contributions")
        self.assertTrue(armor_control(measured))
        self.assertTrue(armor_control(refused))
        for field in ("direct", "probe", "diagnostic"):
            self.assertFalse(armor_control(measured | {field:"b"}))
        self.assertFalse(armor_control(measured | {"without":"a"}))
        self.assertFalse(armor_control(measured | refused))
        self.assertFalse(armor_control({"refused":"engine error"}))


    def test_only_the_new_shoulder_receives_the_measured_native_control(self):
        from gear_effect_audit import expected_runs
        before = [dict(name=name, data=dict(native={"unsupported": True}, revision="old"))
                  for name in ("new", "both")]
        new, both = expected_runs(before, "worker")
        trial = new["data"]["native"]
        self.assertEqual(trial["changes"], {"shoulders": 3748})
        self.assertEqual(trial["unmodeledUtilitySpell"], 1292150)
        self.assertEqual(trial["iterations"], 750)
        self.assertAlmostEqual(trial["dps"] - trial["baseline"], trial["gain"])
        self.assertEqual(both["data"], {"native":{"unsupported": True}, "revision":"worker"})
        self.assertEqual(before[0]["data"]["native"], {"unsupported": True})


    def test_comparison_preserves_small_dps_and_error_in_both_languages(self):
        from gear_hand_audit import comparison_line
        row = dict(baseline=1001, dps=1001.01, gain=.00992, standardError=.007121)
        self.assertEqual(comparison_line(row, False), "1,001 → 1,001.01 DPS · Δ 0.0099 ± 0.0071")
        self.assertEqual(comparison_line(row, True), "1\u00a0001 → 1\u00a0001,01 DPS · Δ 0,0099 ± 0,0071")
        for value, expected in ((0,"0"), (.01,"0.01"), (.00001,"0.00001"), (-.00000123,"-1.2E-6")):
            self.assertTrue(comparison_line(row | {"gain":value}, False).endswith(f"Δ {expected} ± 0.0071"))


    def test_localized_screens_require_the_current_terrace_boss(self):
        table = json.loads(Path(__file__).with_name("forever-auction").joinpath("verified-loot.json").read_bytes())
        ids = (10502, 10504, 10505, 10507, 10901, 11261)
        sources = {d["npcId"]: (z["zoneId"], d["boss"].strip().replace(chr(92)+'"', '"'))
                   for slug,z in table["sources"].items() if slug not in RAIDS for d in z["drops"]}
        chosen = sorted(set(sources) - {261993}, key=lambda k: (k not in ids, k))[:178]
        rows = [dict(id=k, zone=sources[k][0], en=sources[k][1], ru=str(k)) for k in chosen]
        screens = [dict(lang=lang, width=w, clipped=False,
                        bosses=[str(k) if lang=="ru" else sources[k][1] for k in ids],
                        headings=["Режим","Быстрый","Полный"] if lang=="ru" else ["Search","Quick","Full"],
                        matrix=[["2","2"],["5","5"],["0","0"],["—","—"]])
                   for lang in ("ru","en") for w in (390,1440)]
        runs = [dict(rows=screens, bestDps=dict(dps=5)) for _ in range(2)]
        self.assertTrue(localized_comparison(runs, dict(rows=rows), table))
        for drop in table["sources"]["shapers-terrace"]["drops"]:
            if drop["npcId"] == 261993:
                drop["npcId"] = 999999
        self.assertFalse(localized_comparison(runs, dict(rows=rows), table))


    def test_native_catalog_covers_both_highlander_sets_and_rejects_stale_links(self):
        data = Path(__file__).with_name("forever-auction").joinpath("native-sets.json").read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        rules = json.loads(data)["sets"]
        for key in ("467", "468"):
            self.assertEqual(rules[key]["modeledCounts"], [2, 3])
        members = "3f98527c0bdf1811c5b40e646f29d22486b58e0d37e05a00b0e07f7f636d76c1"
        self.assertTrue(set_catalog({"sets": digest}, digest, members))
        self.assertFalse(set_catalog({"sets": "stale"}, digest, members))
        self.assertFalse(set_catalog({"sets": digest}, digest, "stale"))
        self.assertFalse(set_catalog({"sets": "changed"}, "changed", members))

    def test_retail_browser_requires_every_named_case_on_each_screen(self):
        cases = json.loads(Path(__file__).with_name("gear_browser_cases.json").read_text())
        for expanded in (False, True):
            report = {"farmStats": dict(expected=132 if expanded else 84, flaky=0, skipped=0, unexpected=0)}
            for key in ("auction", "farm"):
                titles = cases[key] + (cases[key + "Added"] if expanded else [])
                report[key] = [dict(project=project, title=t, status="passed")
                               for project in ("ru-390", "ru-1440", "en-390", "en-1440") for t in titles]
            self.assertEqual(len(report["auction"]), 76 if expanded else 40)
            self.assertTrue(retail_browser(report))
            for key in ("auction", "farm"):
                for change in (dict(title="substitute"), dict(status="failed"), dict(project="en-390"),
                               dict(title=report[key][1]["title"])):
                    bad = deepcopy(report)
                    bad[key][0].update(change)
                    self.assertFalse(retail_browser(bad))
                self.assertFalse(retail_browser({**report, key: report[key][1:]}))
            report["farmStats"]["flaky"] = 1
            self.assertFalse(retail_browser(report))

    def test_healer_routes_use_their_own_evidence_and_reject_partial_upgrades(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def write(name, data):
                (root / f"{name}.json").write_text(json.dumps(data))

            write("healer-swaps", [])
            write("healer-routes", {"counts": {}, "rows": []})
            checks = evaluate(root)["checks"]
            self.assertEqual(checks["healerRoutes"], "unmet")
            self.assertIn("tank-swaps", checks["roleRoutes"])
            write("conditions", {})
            self.assertIn("echo.json", evaluate(root)["checks"]["healerRoutes"])
            write("echo", {})
            self.assertEqual(evaluate(root)["checks"]["healerRoutes"], "unmet")
            write("healer-routes", {"version": 2, "counts": {"baseline": 55, "listed": 30}})
            self.assertIn("profiles", evaluate(root)["checks"]["healerRoutes"])

    def test_healer_timing_distinguishes_ticks_and_cast_counts(self):
        from gear_healing_audit import differences
        ref = {"hps": 8000, "casts": {"774": 12}}
        self.assertEqual(differences(ref, ref | {"hps": 8000.0000001}), [])
        self.assertEqual(differences(ref, ref | {"casts": {"774": 11}}), ["casts"])
        self.assertEqual(differences(ref, ref | {"hps": 8000.001}), ["hps"])
        for bad in [{"hps": float("inf")}, {"hps": False}, {"casts": {"774": True}}]:
            with self.assertRaises(ValueError):
                differences(ref, ref | bad)
        with self.assertRaises(ValueError):
            differences(ref, {"hps": 8000})

    def test_controlled_npc_receipts_do_not_transfer(self):
        def read(name):
            return json.loads((Path(__file__).parent/"fixtures"/f"retail-{name}.json").read_bytes())
        control=[read("npc-"+key) for key in ("quotes","live","ring","trinket")]+[read("inventory-ranks")]
        self.assertTrue(npc_quotes(*control))
        for path,value in [
            ((2,"week","startAt"),1796788800000), ((3,"week","resetAt"),"other"),
            ((0,"personalReceipt"),True),((0,"cases",1,"totals",1),20),((1,"build"),"other"),
            ((1,"rows",0,"winner","cost"),10),((1,"rows",1,"targets",1,"upgrade","watermark"),321),
            ((1,"rows",2,"targets",1,"deltaDps"),0),((1,"rows",4,"targets",1,"upgrade","npc"),True),
            ((2,"rows",0,"targets",1,"slot"),"FINGER_1"),((2,"rows",0,"targets",1,"tank"),[]),
            ((3,"rows",0,"targets",0,"slot"),"TRINKET_1"),((3,"rows",0,"targets",0,"deltaDps"),15),
            ((3,"rows",0,"quote"),""),((3,"rows",0,"targets",1,"bonusIds"),[12854])]:
            changed=deepcopy(control)
            item=changed
            for key in path[:-1]:
                item=item[key]
            item[path[-1]]=value
            with self.subTest(path=path):
                self.assertFalse(npc_quotes(*changed))

    def test_current_npc_ring_requires_all_five_mixed_seeds_and_paired_profiles(self):
        def read(name):
            return json.loads((Path(__file__).parent/"fixtures"/f"retail-{name}.json").read_bytes())
        ring = read("npc-ring-1093")
        def current(name):
            return read(name) | {"hash":ring["hash"], "week":ring["week"]}
        args = [read("npc-quotes"),current("npc-live"),ring,current("npc-trinket"),current("inventory-ranks")]
        self.assertTrue(npc_quotes(*args))
        trials = ring["rows"][0]["targets"][1]["tank"]
        for index, field, value in ((0,"samples",99),(2,"samples",749),(2,"profile","magic"),
                                    (2,"dtpsStandardError",-1),(2,"healing",float("inf")),
                                    (1,"absorption",-1),(1,"deaths",750)):
            with self.subTest(field=field,index=index):
                reading = trials[index]["after"]
                old = reading[field]
                reading[field] = value
                self.assertFalse(npc_quotes(*args))
                reading[field] = old
        trials.pop()
        self.assertFalse(npc_quotes(*args))

    def test_artwork_must_be_public_decoded_and_match_previous_bytes(self):
        path="/images/wow/forever/icons/123.webp"
        record=dict(width=56,height=56,status=200,sha256="2"*64,contentType="image/webp")
        table=dict(catalog="build",sources={"location":dict(drops=[{"id":1}])})
        art=dict(catalog="build",origin="https://dev.wowarcana.com",files={path:record},
                 rows=[dict(id=i,path=path) for i in [1,2]])
        def check(data):
            return live_artifacts(data,table,[dict(id=2,path=path,sha256=record["sha256"])],dict(files=[]))
        self.assertTrue(check(art))
        self.assertFalse(check(art|dict(rows=art["rows"][:1])))
        self.assertFalse(check(art|dict(origin="https://example.com")))
        for diff in (dict(status=301),dict(width=1),dict(height=0),dict(contentType="text/html"),dict(sha256="3"*64)):
            self.assertFalse(check(art|dict(files={path:record|diff})))

    def test_restored_domain_requires_every_legal_alternative(self):
        def row(ident,gain):
            return dict(id=ident,dps=100+gain,gain=gain,error=1 if gain else 0)
        rows=[row(6723,0),row(22403,12),row(12103,14)]
        trial=dict(spec="mage-fire",zone="stratholme",slot=1,rows=rows,samples=750)
        winner=dict(changes=[dict(slot="Neck",oldItem={"id":6723},item={"id":12103},acquisition="loot",
                                  sources=[dict(location="stratholme")])],
                    dps=114,gain=14,gainStandardError=1,copper=0,lots=[],purchases=[])
        job=dict(spec="mage-fire",mode="full",domainExhausted=True,engineRevision="engine",revision="worker",
                 visited=3,scored=3,domainSize="3",simulationFights=2250,slots=[1],locations=["stratholme"],
                 baselineDps=100,bestDps=winner)
        def check(run=job,proof=trial):
            return restored_domain(run,proof,"engine","worker","mage-fire",6723,1,"stratholme",{6723,22403,12103},3)
        self.assertTrue(check())
        for diff in (dict(domainExhausted=False),dict(simulationFights=0),dict(scored=2),
                     dict(visited=2),dict(mode="quick"),dict(slots=[1,10]),dict(revision="old")):
            self.assertFalse(check(job|diff))
        for bad in (rows[1:],[rows[0],rows[2],rows[2]],[rows[0],row(22403,20),rows[2]],
                    [rows[0],rows[1]|dict(error=float("nan")),rows[2]]):
            self.assertFalse(check(proof=trial|dict(rows=bad)))

    def test_a_missing_rate_review_cannot_merge_providers_or_forget_a_boss(self):
        src=Path(__file__).parent
        loot=json.loads((src/"forever-auction/verified-loot.json").read_bytes())
        rates=json.loads((src.parent/"apps/web/data/wow/forever/observed-rates.json").read_bytes())
        doc=json.loads((src/"fixtures/forever-rate-review.json").read_bytes())
        def check(data):
            return missing_rates(data,loot,rates,
                hashlib.sha256((src/"forever-auction/verified-loot.json").read_bytes()).hexdigest(),
                hashlib.sha256((src.parent/"apps/web/data/wow/forever/observed-rates.json").read_bytes()).hexdigest())
        self.assertTrue(check(doc))
        self.assertFalse(check(doc|dict(rows=doc["rows"][1:])))
        self.assertFalse(check(doc|dict(rates="other")))
        for diff in (dict(friendly=[]),dict(npcId=-1),dict(samples={"recorder":[315,766]}),
                     dict(samples={"neverff":[315,999]}),dict(url="https://example.com/")):
            bad=deepcopy(doc)
            next(r for r in bad["rows"] if r["id"]==9400).update(diff)
            self.assertFalse(check(bad))

    def test_count_controls_deny_faction_leak_changed_search_and_false_precision(self):
        src=Path(__file__).parent
        counts=json.loads((src.parent/"apps/web/data/wow/forever/item-counts.json").read_bytes())
        review=json.loads((src/"fixtures/forever-rate-review.json").read_bytes())
        proof=json.loads((src/"fixtures/forever-counts.json").read_bytes())
        engine=proof["before"][0]["engineRevision"]
        release=proof["before"][0]["revision"]
        def check(data,book=counts):
            return count_controls(book,review,data["before"],data["dev"],data["replay"],engine,release)
        self.assertTrue(check(proof))
        for index,changes in ((0,dict(raw="371 / 767")),(1,dict(percent="48%")),(0,dict(minutes=52)),
                              (0,dict(interval=None)),(0,dict(errors=["failed"])),(1,dict(overflow=5))):
            bad=deepcopy(proof)
            bad["dev"][index]["views"][0].update(changes)
            self.assertFalse(check(bad))
        for section,index,changes in (("dev",1,dict(observedRates=proof["dev"][0]["observedRates"])),
                                      ("before",0,dict(scored=8)),("replay",1,dict(allowed=[9401])),
                                      ("replay",0,dict(iterations=10)),("replay",0,dict(error=100))):
            bad=deepcopy(proof)
            bad[section][index].update(changes)
            self.assertFalse(check(bad))
        altered=deepcopy(counts)
        altered["stratholme"]["10440/13505"]["seen"]=3
        self.assertFalse(check(proof,altered))

    def test_controlled_bank_cannot_count_as_personal_or_reuse_physical_slots(self):
        proof=json.loads((Path(__file__).parent/"fixtures/forever-bank-control.json").read_bytes())
        engine=proof["dev"]["engineRevision"]
        release=proof["dev"]["revision"]
        def check(data):
            return bank_control(data["format"],data["dev"],data["replay"],engine,release)
        self.assertTrue(check(proof))
        for section,changes in (("dev",dict(foreign=200)),("dev",dict(rejected={})),("dev",dict(inventoryCount=3)),
                                ("dev",dict(simulationFights=4500)),("dev",dict(manualBags=True)),
                                ("dev",dict(bankImport=False)),("dev",dict(revision="old")),
                                ("format",dict(personalExport=True)),("replay",dict(distinct=6)),
                                ("replay",dict(mirrorsEqual=False))):
            altered=deepcopy(proof)
            altered[section].update(changes)
            self.assertFalse(check(altered))
        for field in ("item","position","status","domain","gain","twin"):
            bad=deepcopy(proof)
            if field=="item":
                bad["dev"]["bestDps"]["changes"][1]["item"]["id"]=1
            if field=="position":
                bad["format"]["export"]["bank"][1]["bag"]=6
            if field=="status":
                bad["dev"]["rows"][0]["finished"]=False
            if field=="domain":
                bad["replay"]["rows"].pop()
            if field=="gain":
                bad["dev"]["bestDps"]["gainStandardError"]+=1
            if field=="twin":
                bad["replay"]["rows"][1]["error"]+=1
            self.assertFalse(check(bad),field)

    def test_exact_ring_stock_and_full_independent_domain(self):
        path=Path(__file__).parent/"fixtures"
        controls,proof=[json.loads((path/f"forever-bag-{name}.json").read_bytes()) for name in ("copies","replay")]
        def check(jobs=controls,rows=proof):
            return bag_copies(jobs,rows,dict(foreverWorker=controls[0]["revision"]),controls[0]["engineRevision"])
        self.assertTrue(check())
        for idx,key,value in [(0,"inventoryCount",2),(1,"scored",3),(2,"randomProperties",True),(2,"slots",[10])]:
            jobs=deepcopy(controls)
            jobs[idx][key]=value
            self.assertFalse(check(jobs))
        for idx in range(3):
            rows=deepcopy(proof)
            rows[idx]["rows"].pop()
            self.assertFalse(check(rows=rows))
            jobs=deepcopy(controls)
            jobs[idx]["bestDps"]["changes"][0]["acquisition"]="loot"
            self.assertFalse(check(jobs))
        jobs=deepcopy(controls)
        jobs[0]["bestDps"]["changes"]=jobs[1]["bestDps"]["changes"]
        self.assertFalse(check(jobs))
        rows=deepcopy(proof)
        rows[2]["chosen"]=[dict(id=11118,randomSuffix=n) for n in (13089,13093)]
        self.assertFalse(check(rows=rows))

    def test_bag_format_cannot_attest_to_personal_export_or_farm_owned_items(self):
        path=Path(__file__).parent
        domain=json.loads((path/"fixtures/forever-roll-domain.json").read_bytes())
        fmt=json.loads((path/"fixtures/forever-bag-format.json").read_bytes())
        best=next(r for r in domain["rows"] if r["suffix"]==13093)
        change=dict(slot="Finger1",oldItem={},item=dict(id=11118,randomSuffix=13093),acquisition="owned")
        w=dict(dps=best["dps"],gain=best["gain"],gainStandardError=best["error"],
               changes=[change],copper=0,lots=[],purchases=[])
        job=dict(baselineDps=domain["baseline"],bestDps=w,revision="dev",engineRevision=domain["engine"],
                 manualBags=True,inventoryCount=4,inventorySkipped=0,resetOnEdit=True,resetOnUpload=True,foreign=404,
                 rejected=dict(name=400,confirmed=400,edition=400,export=400),source="loot",mode="full",
                 locations=["uldaman"],slots=[10],randomProperties=False,domainExhausted=True,domainSize="4",
                 scored=3,visited=4,simulationFights=2250)
        views=[dict(lang=lang,width=width,roll=13093,overflow=0,errors=[],manual=True,noBank=True,
                    noFarming=True,icon=True,tooltip=True) for lang in ("ru","en") for width in (390,1440)]
        def check(data=fmt,run=job,rows=views):
            return bag_proof(data,run,rows,dict(foreverWorker="dev"),domain)
        self.assertTrue(check())
        for diff in (dict(modules={}),dict(personalExport=True),dict(export={"items":fmt["export"]["items"][:-1]})):
            self.assertFalse(check(data=fmt|diff))
        for diff in (dict(manualBags=False),dict(inventoryCount=3),dict(foreign=200),dict(resetOnEdit=False),
                     dict(randomProperties=True),dict(simulationFights=0),dict(rejected={}),dict(revision="old"),
                     dict(bestDps=w|dict(changes=[change|dict(acquisition="loot")])),dict(bestDps=w|dict(gain=99))):
            self.assertFalse(check(run=job|diff))
        self.assertFalse(check(rows=views[1:]))
        self.assertFalse(check(rows=[views[0]|dict(noBank=False)]+views[1:]))

    def test_exact_suffix_domain_requires_every_roll_and_a_significant_winner(self):
        path=Path(__file__).parent
        domain=json.loads((path/"fixtures/forever-roll-domain.json").read_bytes())
        sources=json.loads((path/"forever-auction/suffix-drops.json").read_bytes())["sources"]
        options,=[r["suffixes"] for r in sources["uldaman"] if r["id"]==11118]
        check=lambda data:roll_domain(data,options,domain["engine"])
        self.assertTrue(check(domain))
        self.assertEqual(domain["winner"],13093)
        self.assertFalse(check(domain|dict(winner=options[0])))
        self.assertFalse(check(domain|dict(rows=domain["rows"][1:])))
        self.assertFalse(check(domain|dict(samples=2)))
        self.assertFalse(check(domain|dict(otherRing=11118)))
        for key,value in [("dps",-1),("gain",0),("suffix",-1),("error",float("nan")),("confirmed",False)]:
            changed=deepcopy(domain)
            next(r for r in changed["rows"] if r["suffix"]==13093)[key]=value
            self.assertFalse(check(changed),key)


    def test_healer_outcomes_match_unhealed_damage_and_reject_broken_comparisons(self):
        path=Path(__file__).parent.parent/"apps/web/tests/farm-upgrades/healer-control.json"
        trials=[r["roleGain"]["model"]["trials"] for r in json.loads(path.read_bytes())]
        self.assertEqual(list(map(healing_outcome,trials)),["both","single","party","gain"])
        valid=trials[-1]
        self.assertEqual(healing_outcome(valid[::-1]),"gain")
        self.assertEqual(healing_outcome([dict(base=r["base"],swap=r["base"]) for r in valid]),"flat")
        self.assertEqual(healing_outcome([valid[0],valid[0]]),"unknown")
        self.assertEqual(healing_outcome(valid[1:]),"unknown")
        for key,value in [("deficit",-1),("hps",float("nan")),("absorbed",1e6),("mana",101),
                          ("targets",1),("seconds",181),("incoming",0),("healed",1)]:
            changed=deepcopy(valid)
            changed[1]["swap"][key]=value
            self.assertEqual(healing_outcome(changed),"unknown",key)


    def test_inventory_snapshot_requires_its_measured_period(self):
        report=json.loads((Path(__file__).parent/"fixtures/retail-inventory-ranks.json").read_bytes())
        updated = report | {"hash":"1ce5ffa6eabe07d391c72191f332e3fbd70c9a1d8185e9b62ff60e725b28f6d4"}
        self.assertFalse(inventory_rank_proof(updated))
        week = dict(startAt=1796788800000,resetAt="2026-12-16T04:00:00.000Z",killed=[])
        self.assertTrue(inventory_rank_proof(updated | {"week":week}))
        self.assertFalse(inventory_rank_proof(report | {"week":week}))
        self.assertFalse(inventory_rank_proof(updated | {"week":week,"hash":"0"*64}))

    def test_inventory_upgrades_require_direct_import_parity_and_affordable_winners(self):
        report=json.loads((Path(__file__).parent/"fixtures/retail-inventory-ranks.json").read_bytes())
        self.assertTrue(inventory_rank_proof(report))
        for index,row in enumerate(report["rows"]):
            self.assertFalse(inventory_rank_proof(report|dict(rows=report["rows"]+[row])))
            for section,key,value in [("winner","items",2),("winner","cost",99),("winner","copper",1),
                                      ("winner","route",[]),("winner","deltaDps",0)]:
                changed=deepcopy(report)
                changed["rows"][index][section][key]=value
                self.assertFalse(inventory_rank_proof(changed))
            for i,target in enumerate(row["targets"]):
                for key,value in [("bonusIds",[]),("cost",-1),("modifiers",[]),("deltaDps",12),("verification","item_level")]:
                    changed=deepcopy(report)
                    changed["rows"][index]["targets"][i][key]=value
                    self.assertFalse(inventory_rank_proof(changed))
        self.assertFalse(inventory_rank_proof(report|dict(rows=report["rows"][1:])))
        report["directImports"][-1]["deltaDps"]+=1
        self.assertFalse(inventory_rank_proof(report))


    def test_tank_parity_recomputes_errors_from_the_corresponding_worker_profile(self):
        report=json.loads((Path(__file__).parent/"fixtures/retail-role-audit.json").read_bytes())
        metrics=("dtps","healing","absorption")
        rows=[dict(spec=r["direct"]["spec"],profile=r["tank"]["profile"],
                   hits=17 if r["tank"]["profile"]=="magic" else 58,
                   difference=dict.fromkeys(metrics,0),**{k:r["tank"][k] for k in metrics})
              for r in report["rows"] if r["direct"]["control"].isdigit()]
        self.assertTrue(tank_parity(rows,report))
        self.assertFalse(tank_parity(rows+[rows[0]],report))
        for diff in (dict(hits=1),dict(difference={"dtps":0}),dict(healing=rows[0]["healing"]+10),
                     dict(dtps=float("nan")),dict(absorption=-1),
                     dict(difference=dict.fromkeys(metrics,float("nan")))):
            self.assertFalse(tank_parity([rows[0]|diff,*rows[1:]],report))

    def test_role_coverage_needs_both_encounters_full_equipment_and_exact_worker_numbers(self):
        report=json.loads((Path(__file__).parent/"fixtures/retail-role-audit.json").read_bytes())
        self.assertTrue(role_parity(report))
        self.assertFalse(role_parity(report|dict(rows=report["rows"][:-1])))
        for i in range(len(report["rows"])):
            for section,key,value in [("direct","uncertain",["head"]),("direct","missing",{"neck":1}),
                                      ("direct","engine","18428cd"),("tank","samples",750),
                                      ("tank","dtpsStandardError",-1),("tank","healing",float("nan"))]:
                changed=deepcopy(report)
                changed["rows"][i][section][key]=value
                self.assertFalse(role_parity(changed),(i,key))
        for i in range(4):
            changed=deepcopy(report)
            changed["variants"][i]["echo"]="invalid"
            self.assertFalse(role_parity(changed))

    def test_two_encounter_controls_cannot_be_routed_without_mixed_damage(self):
        swaps,extra,decisions=[],[],[]
        for empty,group in ((False,swaps),(True,extra)):
            for spec in (66,73,104,250,268,581):
                if empty and spec==73:
                    continue
                measured=[]
                for slot,item in ([("NECK",251142)] if empty else [("WRIST",1),("FEET",2)]):
                    tank,encounters=[],[]
                    for profile in ("melee","magic"):
                        base=dict(profile=profile,samples=749,deaths=0,dtps=10,dtpsStandardError=0,healing=0,absorption=0)
                        tank.append(dict(engine="SimulationCraft 1210-01 · 2353129",before=base,after=base|dict(dtps=9)))
                        encounters.append(dict(profile=profile,kind="lower",delta=-1,margin=0))
                    measured.append(dict(currentItemId=0,itemId=item,slotType=slot,tank=tank))
                    decisions.append(dict(spec=spec,extra=empty,itemId=item,slot=slot,eligible=False,encounters=encounters))
                group.append(dict(spec=spec,measured=measured,checked=dict(executions=4 if empty else 6)))
        self.assertTrue(role_routes(swaps,extra,decisions))
        for row in decisions:
            row["eligible"]=True
            self.assertFalse(role_routes(swaps,extra,decisions))
            row["eligible"]=False

    def test_role_swaps_require_the_actual_baseline_and_both_attacks(self):
        report=json.loads((Path(__file__).parent/"fixtures/retail-role-audit.json").read_bytes())
        swaps=[]
        for spec in (66,73,104,250,268,581):
            trials=[dict(before=r["tank"],after=r["tank"].copy(),engine=r["engine"]) for r in report["rows"]
                    if r["direct"]["control"]==str(spec)]
            row=dict(slotType="FEET",currentItemId=1,itemId=2,tank=trials)
            swaps.append(dict(spec=spec,checked=dict(executions=4),measured=[row]))
        self.assertTrue(role_swaps(report,swaps))
        for section,key,value in [("before","dtps",1),("before","samples",99),("after","dtpsStandardError",-0.1),
                                  ("after","deaths",750),("after","healing",float("inf")),("after","samples",99)]:
            changed=deepcopy(swaps)
            changed[0]["measured"][0]["tank"][0][section][key]=value
            self.assertFalse(role_swaps(report,changed))
        swaps[0]["measured"][0]["tank"].pop()
        self.assertFalse(role_swaps(report,swaps))

    def test_replay_requires_exact_modifiers_and_paired_error(self):
        item=dict(id=4,randomSuffix=12)
        winner=dict(changes=[dict(slot="Neck",item=item)],dps=105,gain=5,gainStandardError=.3)
        run=dict(spec="mage-fire",baselineDps=100,bestDps=winner)
        replay=dict(spec="mage-fire",goal="bestDps",changes={"1":item},baseline=100,dps=105,gain=5,standardError=.3)
        self.assertTrue(matches_replay(run,"bestDps",replay))
        for diff in (dict(changes={"1":{"id":4}}),dict(standardError=.31),dict(dps=105.0001),
                     dict(baseline=90),dict(goal="bestValue"),dict(spec="rogue-combat")):
            self.assertFalse(matches_replay(run,"bestDps",replay|diff))

    def test_resume_requires_both_receipts_the_same_snapshot_and_guest_isolation(self):
        control=dict(source="combined",revision="r",engineRevision="e",slots=[1,10],locations=["a"],mode="quick",
                     marketUpdated="stamp",expiresAt=500,house=111,region="eu",budgetCopper=100,baselineDps=20,
                     bestDps={"lots":[42]},bestValue={"lots":[43]},native={"gain":3},nativeValue={"gain":2},
                     domainExhausted=False,scored=70)
        report=dict(checkpoint="simulate",stopped="cancelled",continuation="done",foreignStop=404,foreignRead=404,
                    foreignResume=400,duplicate=400,result=control)
        self.assertTrue(same_continuation(control,report))
        for key in control:
            self.assertFalse(same_continuation(control,report|dict(result=control|{key:None})))
        for key in set(report)-{"result"}:
            self.assertFalse(same_continuation(control,report|{key:200}))

    def test_armor_views_reject_missing_translation_or_crossed_preset(self):
        controls=[dict(spec=spec,revision="dev") for spec in ("rogue-combat","warrior-fury")]
        views=[]
        for row in controls:
            screens=[]
            for lang in ("ru","en"):
                ru=lang=="ru"
                line="На этом примере замену воспроизвести нельзя." if ru else "This preset cannot reproduce the swap."
                for width in (390,1440):
                    screens.append(dict(lang=lang,width=width,errors=[],overflow=0,clipped=False,
                        line=line if row==controls[0] else "100 → 104 DPS · Δ 4 ± 1",
                        bosses=["Джандис Баров" if ru else "Jandice Barov"],
                        headings=["Режим","Быстрый","Полный"] if ru else ["Search","Quick","Full"],
                        matrix=[["2","2"],["102","102"],["0","0"],["—","—"]]))
            views.append(row|dict(rows=screens))
        self.assertTrue(armor_views(controls,views))
        for patch in (dict(lang="en"),dict(bosses=["Jandice Barov"]),dict(overflow=5),
                      dict(line=views[1]["rows"][0]["line"]),dict(clipped=True)):
            copy=deepcopy(views)
            copy[0]["rows"][0].update(patch)
            self.assertFalse(armor_views(controls,copy))
        self.assertFalse(armor_views(controls,views[:1]))
        views[0]["revision"]="stale"
        self.assertFalse(armor_views(controls,views))

    def test_creature_bonus_label_follows_the_actual_target(self):
        for active in (True,False):
            label="Зверь · Бонус предмета действует против этой цели" if active else "Дракон · Бонус предмета не действует против этой цели"
            text="Beast · Item bonus active against this target" if active else "Dragonkin · Item bonus inactive against this target"
            screens=[dict(lang=lang,width=w,errors=[],clipped=False,overflow=0,bonus=label if lang=="ru" else text,
                          line="500 → 502 DPS · Δ 2 ± 0,1" if lang=="ru" else "500 → 502 DPS · Δ 2 ± 0.1")
                     for lang in ("ru","en") for w in (390,1440)]
            n=dict(targetType=1 if active else 3,bonusActive=active,baseline=500,dps=502,gain=2,standardError=.1)
            run=dict(native=n,creature="Beast" if active else "Dragonkin",rows=screens)
            self.assertTrue(mob_views(run))
            for patch in (dict(targetType=2),dict(bonusActive=not active),dict(gain=2.1),dict(standardError=.11)):
                self.assertFalse(mob_views(run|dict(native=n|patch)))
            self.assertFalse(mob_views(run|dict(rows=screens[:3])))
            for patch in (dict(bonus=text),dict(overflow=8),dict(clipped=True),dict(errors=["failure"])):
                self.assertFalse(mob_views(run|dict(rows=[screens[0]|patch,*screens[1:]])))

    def test_unsupported_creature_check_cannot_advertise_a_bonus(self):
        screens=[dict(lang=lang,width=w,errors=[],clipped=False,overflow=0,
                      line="На этом примере замену воспроизвести нельзя." if lang=="ru" else "This preset cannot reproduce the swap.")
                 for lang in ("ru","en") for w in (390,1440)]
        run=dict(native=dict(unsupported=True),creature="Beast",rows=screens)
        self.assertTrue(mob_views(run))
        for wrong in (dict(unsupported=False),dict(unsupported=True,gain=2),dict(unsupported=1),{},None):
            self.assertFalse(mob_views(run|dict(native=wrong)))
        screens[1]["bonus"]="Зверь · Бонус предмета действует против этой цели"
        self.assertFalse(mob_views(run))

    def test_paid_comparison_requires_unchanged_scores_and_both_languages(self):
        rows=[dict(lang=lang,width=w,views={},errors=[],overflow=0) for lang in ("ru","en") for w in (390,1440)]
        before=dict(rows=rows,budgetCopper=10000,bestDps=dict(dps=512.634,copper=0,purchases=[]),
                    bestValue=dict(dps=510.617,copper=2100))
        after=before|dict(rows=[v|dict(views=dict(comparison=dict(collapsed=True,reopened=True,
            text="0,21 зол. · на 2,02 DPS меньше, чем без покупки" if v["lang"]=="ru" else
            "0.21 gold · 2.02 DPS below the no-purchase option"))) for v in rows])
        self.assertTrue(price_comparison(before,after))
        self.assertTrue(live_price_views(after))
        self.assertFalse(live_price_views(before))
        self.assertFalse(price_comparison(before,after|dict(rows=after["rows"][:3])))
        self.assertFalse(price_comparison(before,after|dict(bestValue=dict(dps=510.616,copper=2100))))
        for patch in (dict(collapsed=False),dict(reopened=False),dict(text="0,21 зол. · на 2,01 DPS меньше, чем без покупки")):
            item=after["rows"][0]
            updated=item|dict(views=dict(comparison=item["views"]["comparison"]|patch))
            self.assertFalse(price_comparison(before,after|dict(rows=[updated,*after["rows"][1:]])))
        for patch in (dict(copper=1),dict(purchases=[{}]),dict(dps=508)):
            changed=dict(bestDps=before["bestDps"]|patch)
            self.assertFalse(price_comparison(before|changed,after|changed))

    def test_two_paid_choices_require_visible_localized_value_and_correct_order(self):
        rows=[dict(lang=lang,width=w,errors=[],overflow=0,views=dict(comparison=dict(collapsed=False,
                heading="Лучший прирост за золото" if lang=="ru" else "Best gain per gold")))
              for lang in ("ru","en") for w in (390,1440)]
        result=dict(rows=rows,budgetCopper=10000,bestDps=dict(copper=9999,dps=512.84,gainPerGold=26.84),
                    bestValue=dict(copper=2100,dps=510.61,gainPerGold=117.19))
        self.assertTrue(live_price_views(result))
        for patch in (dict(copper=2099),dict(copper=10001),dict(dps=510),dict(gainPerGold=120)):
            self.assertFalse(live_price_views(result|dict(bestDps=result["bestDps"]|patch)))
        for patch in (dict(overflow=5),dict(errors=["failure"]),dict(views={}),rows[3]):
            self.assertFalse(live_price_views(result|dict(rows=[rows[0]|patch,*rows[1:]])))
        rows[0]["views"]["comparison"]["collapsed"]=True
        self.assertFalse(live_price_views(result))

    def test_set_effect_requires_paired_samples_and_same_units(self):
        import hashlib
        from struct import pack
        samples=dict(before=[100.]*750,after=[117.]*750,withoutBefore=[93.]*750,withoutAfter=[117.]*750)
        row=dict(samples=samples,lost=[[162,2]],gained=[],gain=17,withoutGain=24,contribution=-7,
                 error=0,standardError=0,baseline=100,dps=117,
                 digests={k:hashlib.sha256(pack("<750d",*v)).hexdigest() for k,v in samples.items()})
        self.assertTrue(threshold_samples(row))
        for key in ("gain","withoutGain","contribution","error","standardError","baseline","dps"):
            self.assertFalse(threshold_samples(row|{key:row[key]+1}))
        self.assertFalse(threshold_samples(row|dict(lost=[])))
        self.assertFalse(threshold_samples(row|dict(gained=[[186,3]])))
        for series in samples:
            for replacement in ([1.]*749,[1.]*750,[float("nan")]*750):
                self.assertFalse(threshold_samples(row|dict(samples=samples|{series:replacement})))

    def test_set_ui_requires_loss_sign_and_full_localized_breakdown(self):
        effect=dict(gain=-7,standardError=.25,withoutGain=24,lost=[dict(name="Example",id=162,count=2)],gained=[])
        views=[]
        for lang in ("ru","en"):
            lines=(["Вклад комплектов · -7 DPS","Потеряно · Example ×2","Без изменения бонусов · +24 DPS",
                    "Вклад бонусов уже в итоге · -7 ± 0,25 DPS","WoWSims · 750 боёв"] if lang=="ru" else
                   ["Set bonuses · -7 DPS","Lost · Example ×2","Item change alone · +24 DPS",
                    "Bonus effect included in total · -7 ± 0.25 DPS","WoWSims · 750 fights"])
            for width in (390,1440):
                views.append(dict(lang=lang,width=width,setLines=lines,errors=[],overflow=0,clipped=False))
        self.assertTrue(threshold_views(views,effect))
        self.assertFalse(threshold_views(views[:3],effect))
        for patch in (dict(gain=7),dict(standardError=2),dict(withoutGain=17),dict(lost=[])):
            self.assertFalse(threshold_views(views,effect|patch))
        for key,value in (("overflow",3),("clipped",True),("lang","en"),("errors",["boom"])):
            self.assertFalse(threshold_views([views[0]|{key:value},*views[1:]],effect))

    def test_scoped_armor_refuses_wrong_source_revision_and_class(self):
        before,after,rows=[],[],[]
        for spec in ("rogue-combat","warrior-fury","paladin-retribution","druid-balance","shaman-elemental"):
            index,slot,location,item,npc=((7,"Waist","the-drowned-city",274605,260042)
                if spec in ("druid-balance","shaman-elemental") else (3,"Back","scholomance",18689,10503))
            choice=dict(slot=slot,item={"id":item},oldItem={},acquisition="loot",
                        sources=[dict(location=location,npcId=npc)])
            win=dict(dps=102,gain=2,gainStandardError=.1,copper=0,lots=[],purchases=[],changes=[choice])
            sample=dict(engine="WoWSims Forever",engineRevision="go",revision="20c0290cc2768556d702a1880f6863f7f33bd10d",
                        spec=spec,source="loot",mode="full",slots=[index],locations=[location],bestDps=win,
                        native=dict(unsupported=True),foreignGuestHTTP=404,domainExhausted=True,scored=2,
                        simulationFights=1500,baselineDps=100)
            result=sample["native"] if spec=="rogue-combat" else dict(engine="ForeverSims",preset=spec,
                revision="native",iterations=750,duration=120,seed=3241701,baseline=99,dps=100,gain=1,
                standardError=.2,changes={slot.lower():item},emptySlots=[slot.lower()])
            before.append(sample)
            after.append(sample|dict(revision="dev",native=result))
            rows.append(dict(spec=spec,goal="bestDps",changes={str(index):{"id":item}},
                             baseline=100,dps=102,gain=2,standardError=.1,presetCheck=result))
        proof=dict(rows=rows,revision="dev",engine="go",iterations=750,seed=3241701)
        def valid():
            return armor_swaps(before,after,proof,"dev","go","native")
        self.assertTrue(valid())
        for path,value in [((0,"revision"),"dev"),((0,"foreignGuestHTTP"),200),
                           ((1,"bestDps","changes",0,"sources",0,"npcId"),1),
                           ((1,"bestDps","gain"),8),((4,"slots"),[3])]:
            target=before
            for key in path[:-1]:
                target=target[key]
            old=target[path[-1]]
            target[path[-1]]=value
            self.assertFalse(valid())
            target[path[-1]]=old
        for row in rows:
            native=row["presetCheck"]
            row["presetCheck"]={"unsupported":False}
            self.assertFalse(valid())
            row["presetCheck"]=native
        rows[0]["presetCheck"]=after[0]["native"]=rows[1]["presetCheck"]
        self.assertFalse(valid())

    def test_bonus_armor_depends_on_actual_class_response(self):
        row=dict(spec="druid-balance",amount=20,fieldDelta=92,baseDelta=92,nativeDelta=92,
                 bonusDelta=92,direct="a"*64,probe="a"*64,iterations=750)
        self.assertTrue(armor_placement(row,True))
        for patch in (dict(bonusDelta=20),dict(nativeDelta=20),dict(baseDelta=20),dict(iterations=64),
                      dict(probe="b"*64),dict(spec="mage-fire"),dict(fieldDelta=0)):
            self.assertFalse(armor_placement(row|patch,True))
        unsupported=dict(spec="mage-fire",amount=20,fieldDelta=20,baseDelta=20,nativeDelta=20,bonusDelta=0)
        self.assertTrue(armor_placement(unsupported,False))
        self.assertFalse(armor_placement(unsupported|dict(bonusDelta=20),False))
        self.assertFalse(armor_placement(unsupported|dict(iterations=64,probe="a"*64,direct="a"*64),False))

    def test_isolated_bonus_needs_raw_matching_samples_and_reversal(self):
        import hashlib
        from struct import pack
        def stamp(values):
            return hashlib.sha256(pack("<750d",*values)).hexdigest()
        samples={k:[value]*750 for k,value in dict(single=110,active=102,disabled=100,restored=102,
                                                    removed=100,baseline=90,lost=90).items()}
        row=dict(samples=samples,digests={k:stamp(v) for k,v in samples.items()},gain=2,standardError=0,
                 loss=-12,lossStandardError=0,single=110,active=102,disabled=100)
        self.assertTrue(paired_samples(row))
        for key in ("gain","standardError","loss","lossStandardError","active","disabled","single"):
            self.assertFalse(paired_samples(row|{key:row[key]+1}))
        for key in samples:
            changed=deepcopy(row)
            changed["samples"][key][1]+=1
            self.assertFalse(paired_samples(changed))
            changed["digests"][key]=stamp(changed["samples"][key])
            self.assertFalse(paired_samples(changed))
            changed["samples"][key].pop()
            self.assertFalse(paired_samples(changed))

    def test_commented_single_piece_still_disqualifies_a_generated_set(self):
        membership=dict(members={"81":[13388,13389]},presets={"druid-balance":{"legs":42}})
        row=dict(spec="druid-balance",slot="legs",id=13389,equipment={"legs":13389},isolatedSet=81)
        def eligible(counts):
            return isolated_member(row,membership,dict(sets={"81":dict(modeledCounts=[3,5],unsupportedCounts=counts)}))
        self.assertTrue(eligible([2,4]))
        self.assertFalse(eligible([1,4]))

    def test_single_set_piece_requires_the_exact_preset_without_a_companion(self):
        original={"wrist":123,"chest":321}
        loadout=original|{"wrist":14629}
        membership=dict(members={"122":[14626,14629]},presets={"mage-fire":original})
        rules=dict(sets={"122":{"modeledCounts":[2,3]}})
        row=dict(spec="mage-fire",slot="wrist",id=14629,equipment=loadout,isolatedSet=122)
        self.assertTrue(isolated_member(row,membership,rules))
        for patch in (dict(equipment={"wrist":14629}),dict(equipment=original),dict(isolatedSet=185),
                      dict(id=321),dict(equipment=loadout|{"chest":14626})):
            self.assertFalse(isolated_member(row|patch,membership,rules))
        original["chest"]=14626
        loadout["chest"]=14626
        self.assertFalse(isolated_member(row,membership,rules))

    def test_native_probe_requires_matching_samples_hostile_source_and_finite_stats(self):
        expected={9398:{("uldaman",7):["alliance"]}}
        row=dict(spec="warrior-fury-orc-control",id=9398,race="Orc",stats={"armor":10},
                 routes=[["uldaman",7]],iterations=750,direct="a"*64,probe="a"*64)
        self.assertTrue(native_probe(row,expected,"Orc",False))
        self.assertFalse(native_probe(row,expected,"Orc",True))
        for diff in (dict(race="Human"),dict(routes=[]),dict(routes=[["uldaman",8]]),
                     dict(probe="b"*64),dict(probe="z"*64,direct="z"*64),dict(stats={"armor":float("inf")})):
            self.assertFalse(native_probe(row|diff,expected,"Orc",False))
        self.assertFalse(native_probe(row,{9398:{("uldaman",7):["horde"]}},"Orc",False))

    def test_native_rechecks_both_slots_against_the_right_live_goal(self):
        check=dict(engine="ForeverSims",preset="mage-fire",revision="r",changes=dict(neck=5,finger1=9),emptySlots=["neck","finger1"],
                   iterations=750,seed=3241701,duration=120,baseline=100,dps=105,gain=5,standardError=.2)
        winner=dict(changes=[dict(slot="Neck",item=dict(id=5)),dict(slot="Finger1",item=dict(id=9))],
                    dps=208,gain=8,gainStandardError=.3)
        row=dict(spec="mage-fire",goal="bestValue",changes={"1":{"id":5},"10":{"id":9}},baseline=200,
                 dps=208,gain=8,standardError=.3,presetCheck=check)
        run=dict(baselineDps=200,bestValue=winner,nativeValue=check,native=check|dict(gain=2))
        self.assertTrue(native_match(run,row,"bestValue","r"))
        self.assertFalse(native_match(run|dict(nativeValue=run["native"]),row,"bestValue","r"))
        for diff in (dict(changes=dict(neck=5)),dict(emptySlots=["neck"]),dict(iterations=100),dict(gain=4),dict(revision="old"),
                     dict(standardError=float("inf")),dict(preset="rogue-combat")):
            self.assertFalse(native_match(run|dict(nativeValue=check|diff),row|dict(presetCheck=check|diff),"bestValue","r"))

        item = {"id":9,"randomSuffix":12730}
        winner["changes"][1].update(item=item,acquisition="market")
        row["changes"]["10"] = item
        self.assertFalse(native_match(run,row,"bestValue","r"))
        check["randomSuffixes"] = {"finger1":12730}
        self.assertTrue(native_match(run,row,"bestValue","r"))
        check["randomSuffixes"]["finger1"] = 12731
        self.assertFalse(native_match(run,row,"bestValue","r"))
        check["randomSuffixes"]["finger1"] = 12730
        winner["changes"][1]["acquisition"] = "loot"
        self.assertFalse(native_match(run,row,"bestValue","r"))

    def test_both_winners_match_the_exact_auction_and_price(self):
        lot=dict(id=14,buyout=125,quantity=1,item=dict(id=77,bonus_lists=[12]))
        snap=dict(house=111,region="eu",updated="stamp",auctions=[lot])
        winner=dict(changes=[dict(acquisition="market",item=dict(id=77,randomSuffix=12))],
                    lots=[14],purchases=[dict(id=14,copper=125,quantity=1)],copper=125,
                    gain=5,dps=105,gainStandardError=.3,gainPerGold=400)
        run=dict(house=111,region="eu",marketUpdated="stamp",bestDps=winner,bestValue=winner,
                 baselineDps=100,budgetCopper=125)
        self.assertTrue(price_matches(run,snap))
        for diff in (dict(id=15),dict(buyout=130),dict(quantity=2),dict(item=dict(id=77))):
            self.assertFalse(price_matches(run,snap|dict(auctions=[lot|diff])))
        self.assertFalse(price_matches(run,snap|dict(updated="later")))
        self.assertFalse(price_matches(run|dict(bestValue=winner|dict(gainPerGold=401)),snap))

    def test_crafting_rejects_drift_in_receipts_rankings_and_every_direct_run(self):
        path=Path(__file__).parent/"fixtures/retail-crafted-import.json"
        report=json.loads(path.read_bytes())
        self.assertTrue(crafting_matches(report))
        for key,value in dict(deltaDps=1,aoe=1,planCost=1,slotType="NECK",itemLevel=332,currentItemId=77,
                              modifiers=[],bonusIds=[],fastSource="market",planSource="dungeon",
                              dpsSource="inventory",verification="unverified").items():
            changed=deepcopy(report)
            row=next(r for r in changed["rows"] if r["source"]=="inventory" and r["iterations"]==100)
            row[key]=value
            self.assertFalse(crafting_matches(changed),key)
        for i in range(len(report["direct"])):
            changed=deepcopy(report)
            changed["direct"][i]["dps"]+=1
            self.assertFalse(crafting_matches(changed),i)

    def test_receipt_rejects_mismatches_and_noise(self):
        row=dict(copper=3,lots=[1],purchases=[dict(id=1,copper=3)],dps=105,gain=5,
                 gainStandardError=1,changes=[dict(slot="Neck")])
        self.assertTrue(confirmed(row,100,3))
        for diff in (dict(lots=[]),dict(lots=[2]),dict(copper=4),dict(changes=[]),
                     dict(gain=2),dict(gainStandardError=3),dict(dps=float("nan"))):
            self.assertFalse(confirmed(row|diff,100,3))
        self.assertFalse(confirmed(row,100,2))

    def test_load_requires_unique_clients_actual_work_and_safe_retries(self):
        row=dict(index=0,starts=1,posts=2,refused=1,status="completed",waitMs=1,endMs=2,
                 coverage=dict(instancesChecked=2,executions=3))
        report=dict(users=2,peak=2,elapsedMs=4,rows=[row,row|dict(index=1)])
        self.assertTrue(verified_load(report,2,True))
        for change in (dict(index=0),dict(posts=1),dict(endMs=6),dict(starts=2),dict(error="failure")):
            self.assertFalse(verified_load(report|dict(rows=[row,report["rows"][1]|change]),2,True))
        row["coverage"]["executions"]=0
        self.assertFalse(verified_load(report,2,True))
        self.assertTrue(verified_load(report,2,False))

    def test_unavailable_raids_need_valid_profiles_and_both_selection_orders(self):
        names=["barrow-deeps","hyjal-summit","onyxias-lair"]
        raids=[dict(id=k,kind="raid",count=0,randomCount=0) for k in names]
        refusals=[dict(source=s,locations=order,status=400,reason="Select verified Forever locations")
                  for s in ("loot","combined") for k in names
                  for order in ([k],["scholomance",k],[k,"scholomance"])]
        winner=dict(changes=[dict(slot="Wrist")],copper=0,lots=[],purchases=[],dps=105,gain=5,gainStandardError=1)
        good=dict(source="loot",mode="full",slots=[5],budgetCopper=0,revision="worker",engineRevision="engine",
                  locations=["scholomance"],domainExhausted=True,baselineDps=100,bestDps=winner)
        report=dict(raids=raids,origin="https://dev.wowarcana.com",refusals=refusals,createdByRefusals=0,
                    controls=[good,good|dict(source="combined")])
        self.assertTrue(raid_guard(report,"worker","engine",good))
        for patch in (dict(createdByRefusals=1),dict(refusals=refusals[1:]),dict(controls=[good,good]),
                      dict(refusals=[refusals[0]|dict(reason="Invalid profile"),*refusals[1:]]),
                      dict(refusals=[refusals[0]|dict(status=429),*refusals[1:]]),
                      dict(controls=[good,good|dict(source="combined",slots=[1])])):
            self.assertFalse(raid_guard(report|patch,"worker","engine",good))

    def test_raid_requires_confirmed_swaps_and_matching_boss_loot_for_all_encounters(self):
        url="https://example.invalid/fixture"
        source=dict(zoneId=1,kind="raid",source=url,drops=[dict(id=12,npcId=8,boss="One")])
        location=dict(encounters=["One"],identifiers={"One":{"creatureId":8}},status="verifiedDrops",source=url,counts=dict(verified=1),total=1,
                      matchingNpcs=[dict(id=8,name="One",zoneId=1)])
        link=dict(kind="raid",location="fixture",evidence=url,zoneId=1,npcId=8,boss="One")
        change=dict(slot="Wrist",acquisition="loot",sources=[link],item=dict(id=12))
        winner=dict(changes=[change],copper=0,lots=[],purchases=[],dps=105,gain=5,gainStandardError=1)
        run=dict(source="loot",engine="WoWSims Forever",locations=["fixture"],baselineDps=100,
                 bestDps=winner,domainExhausted=True,mode="full",slots=[5],budgetCopper=0,foreignGuestHTTP=404)
        self.assertTrue(raid_coverage(location,source,run))
        for wrong in (dict(slots=[]),dict(slots=[1]),dict(slots=[5,5]),dict(slots=[5,17]),dict(slots=[True,5]),
                      dict(foreignGuestHTTP=200),dict(mode="quick"),dict(budgetCopper=10),
                      dict(bestDps=winner|dict(changes=[change,change]))):
            self.assertFalse(raid_coverage(location,source,run|wrong))
        for wrong in ({"encounterId":8},{"creatureId":9}):
            self.assertFalse(raid_coverage(location|dict(identifiers={"One":wrong}),source,run))
        self.assertFalse(raid_coverage(location|dict(encounters=["One","Two"]),source,run))
        self.assertFalse(raid_coverage(location,source,run|dict(domainExhausted=False)))
        self.assertFalse(raid_coverage(location,source,run|dict(locations=["elsewhere"])))
        change["item"]["id"]=99
        self.assertFalse(raid_coverage(location,source,run))

    def test_existing_vault_claim_needs_a_prior_week_refusal_and_two_matching_current_rewards(self):
        week=dict(startAt=0,resetAt="1970-01-08T00:00:00Z")
        current=dict(name="reset",source="personal-vault",engine="SimulationCraft control",exportedAt=0,
                     importedAt=120000,id=12,slot="HEAD",bonusIds=[11],modifiers=[],deltaDps=5,marginPercent=.1)
        stale=dict(name="stale",exportedAt=-60000,importedAt=120000,rejected="vault_week_unverified")
        new=current|dict(name="fresh",exportedAt=60000)
        control=dict(rows=[current|dict(itemId=12,slotType="HEAD")])
        report=dict(week=week,rows=[stale,current,new])
        self.assertTrue(vault_export_week(report,control))
        for index,diff in ((0,dict(exportedAt=0)),(0,dict(deltaDps=5)),(1,dict(exportedAt=-1)),
                           (2,dict(importedAt=1)),(2,dict(bonusIds=[12])),(2,dict(deltaDps=1))):
            wrong=deepcopy(report)
            wrong["rows"][index].update(diff)
            self.assertFalse(vault_export_week(wrong,control))

        start = 604800000
        next_week = dict(startAt=start,resetAt="1970-01-15T00:00:00Z")
        after = dict(week=next_week,rows=[r | dict(exportedAt=r["exportedAt"]+start,
                     importedAt=r["importedAt"]+start) for r in report["rows"]])
        periods = dict(base="https://eu.api.blizzard.com/data/wow/mythic-keystone/period/",
                       retrieved="1970-01-08T03:00:00Z",
                       periods=[dict(id=2,start=start,end=2*start-1000),dict(id=1,start=0,end=start-1000)])
        retry = dict(name="prior",exportedAt=60000,importedAt=start+1000,rejected="vault_week_unverified")
        repeated = dict(week=next_week,rows=[retry])
        self.assertTrue(vault_rollover(periods,report,after,repeated,control))
        for diff in (dict(exportedAt=0),dict(deltaDps=5),dict(importedAt=start-1),dict(rejected="expired")):
            self.assertFalse(vault_rollover(periods,report,after,repeated | dict(rows=[retry|diff]),control))
        periods["periods"][1]["end"] -= 1000
        self.assertFalse(vault_rollover(periods,report,after,repeated,control))

    def test_crosscheck_is_bound_to_secondary_routes_dungeon_and_counts(self):
        path=Path(__file__).parent/"forever-auction"
        table=json.loads((path/"verified-loot.json").read_bytes())
        proof=json.loads((path/"dungeon-crosscheck.json").read_bytes())
        audit=dict(catalog=proof["catalog"],locations={slug:dict(secondary={k:r[k] for k in ("source","sha256","counts")})
              for slug,r in proof["locations"].items()})
        self.assertTrue(secondary_coverage(proof,table,audit))
        for key in ("source","sha256","additions","rejected","total"):
            wrong=deepcopy(proof)
            zone=wrong["locations"]["alcaz-prison"]
            value=zone[key]
            zone[key]=value[:-1] if key!="total" else value-1
            self.assertFalse(secondary_coverage(wrong,table,audit),key)
        next(d for d in table["sources"]["alcaz-prison"]["drops"] if d["id"]==276740)["npcId"]=1
        self.assertFalse(secondary_coverage(proof,table,audit))

    def test_equipment_requires_all_sources_and_a_hostile_recipient(self):
        table={"sources":{"a":{"drops":[dict(id=12,npcId=8,friendly=["alliance"])]},
                          "b":{"drops":[dict(id=12,npcId=9)]}}}
        row=dict(id=12,faction=2,routes=[["a",8],["b",9]],sampleHash="a"*64)
        self.assertTrue(route_coverage(table,dict(rows=[row],missing=[])))
        for diff in (dict(faction=1),dict(routes=[["a",8]]),dict(routes=[["a",8],["a",8]]),dict(id=13)):
            self.assertFalse(route_coverage(table,dict(rows=[row|diff],missing=[])))

    def test_missing_and_corrupt_evidence_never_pass(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"forever-nine-dev.json").write_text(json.dumps([]))
            (root/"forever-ui.json").write_text("...")
            result=evaluate(root)
            self.assertNotIn("pass",result["checks"].values())
            self.assertIn("forever-ui",result["sha256"])


if __name__=="__main__":
    unittest.main()
