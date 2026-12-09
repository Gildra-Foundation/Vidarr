"""Audit four more items, including release and candidate proc comparisons."""
import json

from gear_regen_audit import pinned, read, require
from gear_shot_audit import NEW as OLD
from gear_trigger_audit import measured, searches
from gear_utility_audit import coverage

NEW = "fbfd10aa19830995e025ab85d5ded55088104812"
PREVIOUS = (
    ("forever-coverage","1a7b1b5e31548aa4e0b3a05e7fd40a15cc20dd4d75eb8b4cd52165fa77606c7e"),
    ("remaining","35af1305600fcf9120909a7758bf768226934d553fadc2ccb02560ca6fcf3a5b"),
)
HASHES = {
    "events.jsonl":"a3cff642ac19bb026554b4775065b2a048f1ead88158aa8c47144b7e49c0bedc",
    "native.jsonl":"c06db84d0f004c7651435630e8eaef0516d4ad3f1912915707308871361d951f",
    "soul-primary.jsonl":"365ccc894f198858ce118201fc51082ed87ccf7e317a898a2a83988b7065f197",
    "soul-native.jsonl":"fb33b7ff36b42cd324457f4af775d4fdde22c72043df1f9dcfa3ea15764fbb76",
    "matrix.json":"2a08065041f93c94f27dca93ee13174d99869be1080410fc0370766c9c0febc0",
    "preview.json":"df7223a05efee3a7590f60ecc4b4b4804b9537baa8b6c0dbfaf98286e93a84b4",
    "complete.json":"154f8d8092401ae97aa27e3f75e1e83912cd3dee0b1393da2b671b61c28a7acd",
    "table.json":"642b0c6e9b0721645ca32fe286a1cc21b890c12d26e935786978dd6248b2165f",
    "release-sim.json":"fb2c3816521a2c4e851a650e1af2e6b60f6e5ea74da0828596415b6d14764165",
    "comparison-sim.json":"73c7b6798d082a7b2b45dd826ebaa00c62af3d5bc517b6975d3045b34192e248",
    "disabled-sim.json":"42eeef9ad2c0d7b2bb2d951e236a8b3e0b6ebb36b1072076ea5ac3c7a485ae45",
}


def audit(root,write=False):
    for name,sha in HASHES.items():
        pinned(root/name,sha)
    def records(*names):
        return {(r["spec"],r["id"]):r for name in names
                for r in map(json.loads,(root/name).read_text().splitlines())}
    primary = records("events.jsonl","soul-primary.jsonl")
    native = records("native.jsonl","soul-native.jsonl")
    require(len(primary)==25 and len(native)==14,"Incomplete main hand coverage")
    domain = measured(root,primary,native,14)
    affected = set()
    for old,on,off in zip(*(read(root,name+"-sim")["rows"] for name in ("release","comparison","disabled")),strict=True):
        key = old["spec"],old["id"]
        r = primary[key]
        require(old["request"]==r["request"]==on["request"]==off["request"] and old["full"]==r["full"]==r["stripped"]
                and (on["full"]!=off["full"])==(r["main"]>0)==(key not in native),"Different version controls")
        if r["main"]:
            affected.add(key)
    require(len(affected)==6 and set(domain)=={9467,11684,13408,14576}
            and {i for (_,i),r in primary.items() if r["full"]!=r["stripped"]}=={9467,11684},
            "Unexpected proc registration")
    searches(root,OLD,NEW)
    coverage(root,domain,write,items=835,placements=2186,previous=PREVIOUS)
