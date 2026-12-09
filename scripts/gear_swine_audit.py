"""Verify the neutral and family-specific glove rankings independently of the live service."""
from gear_acceptance import confirmed
from gear_defensive_audit import NEW as OLD, ENGINE, views
from gear_regen_audit import pinned, read, require
from gear_utility_audit import coverage

NEW = "cf613b0e1f72da2b97481ac0901a1989014753c8"
PREVIOUS = (
    ("forever-coverage","6a3c1c5d4a3d895dc6be6393c1882df89e1deb2dbb31b56ac034b460dc7d0487"),
    ("remaining","783b1b854f4ddf71b00205a35da149f3ea1b44916319c425f442587a4aad803f"),
)
HASHES = {
    "rebuilt":"b80dae284bdd2abd1471d5b06a8fe06d2a98f397e78e214cb349fb0541401bc7",
    "negative":"d656ad7b09a7b7842ab3f46a23d79a9a547ee81749fb85014083f11b70bd9f69",
    "table":"1bbebca8e4abceccc5a181dd527e19f1ba0a2c86beac2da8a05a78342be36427",
    "complete":"abb1d3f663691fdc06be0a1b4e26334e78c4c34968782daf346947bd7efc7e3e",
    "family":"516c42980ecbc9b8668252c4e75f371808fc1e999fffeee22c5ab0a58b68dd92",
    "replication":"382dfc64de60f90692138b62a4c28eed9adefa05b87b4970ddf20cca645b7849",
    "preview":"c5ba7e72d8ba6bbc082406c0493494d4ebd64e678c34ec9fd6a815a5423fbe41",
    "target-direct":"438d62144429935544b6054c4da0cd1f36537643cb73cc4a27db67dbf85ed02d",
    "vacant":"23dd4fe2117572c2d6e8b2ed85cd69362f0347ff38ca6235aab642eeabc5321c",
    "proof":"28a8aa4946d4e123dbcce8a089025e9b8b10ee7b6d5aeb296fe5f79edd5aeb87",
}


def winner(job,case):
    best = job["bestDps"]
    change, = best["changes"]
    direct = max(case["rows"],key=lambda r:r["dps"])
    require(job["engineRevision"]==ENGINE and job["mode"]=="full" and job["domainExhausted"]
            and job["source"]=="loot" and job["locations"]==["razorfen-downs"] and job["slots"]==[6]
            and job["scored"]==3 and job["simulationFights"]==2250 and change["oldItem"]=={}
            and confirmed(best,job["baselineDps"],0) and change["item"]=={"id":direct["id"]}
            and abs(direct["dps"]-best["dps"])<1e-8 and abs(direct["dpsPerUnit"]-best["gain"])<1e-8
            and abs(direct["standardError"]-best["gainStandardError"])<1e-8,"Wrong glove result")
    return direct["id"]


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/(name+".json"),sha)
    table = read(root,"table")["rows"]
    require(dict(read(root,"rebuilt"))=={s:r["after"] for s,r in table.items()}, "Different diagnostic build")
    preview = read(root,"preview")
    require(table.keys()==preview.keys() and len(table)==6 and preview==read(root,"replay"),
            "Missing glove controls")
    placements = []
    for r in read(root,"proof")["rows"]+read(root,"vacant")["rows"]:
        spec = r["spec"]
        require(r["after"]==r["injected"]==r["diagnostic"]==table[spec]["after"]
                and r["primary"]==r["stripped"] and r["nativeSamples"]==r["samples"]==750,
                "Unverified glove trial")
        race = {"druid-balance":"Night Elf","shaman-elemental":"Dwarf"}.get(spec,"Human")
        placements.append(f"{spec} / hands / {race}")
        a,b = (read(root/phase,spec) for phase in ("before","after"))
        ident = winner(a,read(root,"complete")["cases"][spec])
        expected = a | dict(revision=NEW)
        if ident==10760:
            native = preview[spec]["native"]
            require(a["native"]=={"unsupported":True} and native["changes"]=={"hands":10760}
                    and native["gain"]>1.96*native["standardError"],"Unconfirmed glove comparison")
            expected["native"] = native
        require(a["revision"]==OLD and b==expected,"Unexpected glove ranking change")
    rows = read(root,"target-before")
    require([r["family"] for r in rows]==[0,7] and read(root,"target-after")==[r|dict(revision=NEW) for r in rows],
            "Different family controls")
    for r in rows:
        ident = winner(r,read(root,"target-direct")["cases"][str(r["family"])])
        require(r["revision"]==OLD and not r.get("native") and ident==(10760 if r["family"] else 10765),
                "Extrapolated secondary comparison")
    repeat = read(root,"replication")
    require(repeat["samples"]==12000 and repeat["dpsPerUnit"]>1.96*repeat["standardError"],
            "Inconclusive druid replication")
    views(root,"forever-swine","paladin-retribution",NEW)
    coverage(root,{10760:placements},write,items=811,placements=2127,previous=PREVIOUS)
