"""Limit effects to the exact measured equipment, encounter, and caster build."""
from copy import copy,deepcopy

from calibrate import digest
from native_hands import translate
from native_sets import isolated
from native_utility import ENCOUNTER

PATCH = "435581c09b7e62be89acfbdff742118c3ff67c84943245fe42c5a7f324218127"
RECORDS = {
    11750: {
        "spec": "druid-balance",
        "slot": "main_hand",
        "item": "3eed75e19e19af5bcbc256b1f625a11f55f11a8ad9cffb0d34a26bd1abc8294d",
        "row": "9306a89447bdfb88ea071c1ee0916445e23217aeafbdfd024125adb2c81258a5",
        "trial": "aee8275cf2f2d9342a174e75281223edd3c36e425f81d738717a530749e9a64e",
        "after": "28606bf46f8fc06767a82a23e3c374bfab88e895deefc7fe36400a7001eb7c64",
    },
    17780: {
        "spec": "mage-fire",
        "slot": "main_hand",
        "item": "d2426b215d4e7d57d1d118f2ed143f1a7b3a0115342e9f5764a555957208b03f",
        "row": "57fee6cea2d4857aa75efe96086fb80832ec733ff8f5e62186c8a02bfb9a8b4c",
        "trial": "2f591d7d9effd96049e296dea92f094f1cbcf030374c825911cbe1a4a91ffca1",
        "after": "261938e69eb6eb53f993fc8a0a5f969adf3aa1962429469cbc1f8ec1221e236a",
    },
    22268: {
        "spec": "mage-fire",
        "slot": "trinket2",
        "item": "ac81bac94ec9e022f2bd4153568692e39dc9a79d4611ab17df380b86d1a8f604",
        "row": "e616b90e04a7c31377bd96648285fdca51e8b40ca42cd1ff74779eddca11d8fe",
        "trial": "116d972320fb67bc9027503d9bd9afbe25d727665d24d1fb992721c5581c606b",
        "after": "dc263aa19df49daf711eda04dc35e948ad6eb9c9ea973252740ff71f5439587e",
    },
    11625: {
        "spec": "warrior-fury",
        "slot": "off_hand",
        "item": "4e91f90423f521d74754cb689ebfc4c030052e4f32cbc58f68b085a316496a41",
        "row": "0076bc352aa624666c5429a084a34956be6f9519b7a46920bb94046b84798bb1",
        "trial": "5afa2c2bef1c2d28a3fa2b9ad3e9951aea5e8e99afd20ea27ee53e62b869c32e",
        "after": "212ef55a2eb1dfe64213b02ad0323ed99c410a3f33e4a2f066213c81767134e2",
    },
    13515: {
        "spec": "mage-fire",
        "slot": "trinket2",
        "item": "ab85dd7a23e3776029433fa5f0a9fa73ef603d6689c9cf0dab749654e9c0fe33",
        "row": "d05f6e9a6e3ab9a6052cd7e0f03a00c1dcd74d399d19065a0f8231e0bafb5a9f",
        "trial": "9d8ce0407d923ea58109c724727afbf59a52f4127c324c12cf9eee6679a1b317",
        "after": "0bf67363ba893d6ea2d9148159649264ce2d810acae86d658e2a41e99b4701c4",
    },
    22332: {
        "spec": "mage-fire",
        "slot": "main_hand",
        "item": "5d4c46b63591e9c565891678b6856a5d377e41af81fbd8d46c92da13ad017681",
        "row": "aa6e23b000c1dd04ff5472636ee8e3ed1f78d566366eb11db7994dd500bcd3e4",
        "trial": "365446269486f987b9619d1feb0fb7ea6a5fbdfc0153b650dc758ee2cc7db2d4",
        "after": "4a58ded5b403a8b23e75a144aafdfc0e8c4cefa33f1590e999a5d65ea31bd661",
    },
    273817: {
        "spec": "druid-balance",
        "slot": "main_hand",
        "item": "89aaa193b7d5e9e19ba49c1c720e4f3f5433076208628c436c37dc933a0e89f1",
        "row": "5d07610db44522dd08cd0d61267861f3ba75892fb53e42c51f9a9acc6bc12326",
        "trial": "a2b232490cb5a97179d3925bec244858918da42d1fe823af249a2c26c3bf704f",
        "after": "ac14ae5ee523d4eb300b6c35ce4e415b6393432e6006d97dd4a2791ecd352c7d",
    },
    274159: {
        "spec": "shaman-elemental",
        "slot": "hands",
        "item": "353c88e01e7375dd858aa36cb6e18074589eb8eb789d9b59111421de027037c3",
        "row": "0f9cd0c42e285d12575f57a7f8a19efa41ffefe9ed9a02e2e31f445139a015c6",
        "trial": "ec169668a3e5fcb4fcc6bb6748e3727d46a6adf83d0e39c07e9866dc03368e5d",
        "after": "a784c598a265d6e069c31a6e9c7aa0466c52f9b61fe349732935cd43e8ab25ec",
    },
    9449: {
        "spec": "druid-balance",
        "slot": "main_hand",
        "item": "16f166e560c0ef7264855119d6c232fa8284fab50ec292b43bc2c440f045fa7a",
        "row": "a337cffd91650c2694f6b6080d5a9d036e15558e09a8d7a4b01c0daadd5114c7",
        "trial": "c92e31a35762eded93ef762e416bbe812899a6de22299c3b49ead745b0b60d7b",
        "after": "6f9bfc92f9d103e003d257ba3450e1f786cdc976771e49c4387a956664627fac",
    },
}

MARKERS={11750:"Equip: Ignition (1300781)",17780:"Equip: Engulfing Shadows (21978)",22268:"Equip: Draconic Infused Emblem (1318931)"}


def project(catalog,i,spec,slot,gear):
    from native_loot import passive_row
    isolated(catalog,i,gear.values())
    item=deepcopy(catalog.items[i])
    for key in ("itemEffects","procRate","mobTypes","creatureFamilies"):
        item.pop(key,None)
    scaling=item["scalingOptions"]["0"]
    if i==273817 and scaling.pop("mobTypeStats")!=[{"mobTypes":[8],"stats":{"14":12,"15":12}}]:
        raise ValueError("Changed undead bonus")
    if i==13515:
        if set(scaling)!={"ilvl","randPropPoints"}:
            raise ValueError("Unexpected permanent stats")
        return dict(id=i,name=item["name"],equipSlots=["trinket1","trinket2"],slot="Trinket",stats={},effects=[])
    plain=copy(catalog)
    plain.items=catalog.items|{i:item}
    row=translate(plain,i,"spec",i) if slot in ("main_hand","off_hand") else passive_row(plain,i,"spec",gear.values(),spec=spec,slot=slot)
    return row|dict(effects=[MARKERS[i]]) if i in MARKERS else row


def validate(bundle,i,original):
    if i in (274159,13515,22268) and original.get(RECORDS[i]["slot"])!=0:
        raise ValueError("Unverified caster baseline")
    marker=bundle/"CASTER-REVISION"
    if i in MARKERS and (not marker.is_file() or marker.read_text().strip()!=PATCH):
        raise ValueError("Unverified caster build")


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    i=gear[slot]
    r=RECORDS.get(i)
    if (type(i) is not int or not r or engine!="spec" or r["spec"]!=spec or r["slot"]!=slot
            or digest(encounter)!=ENCOUNTER or digest(trial)!=r["trial"]):
        raise ValueError("Unverified effect profile")
    if digest(catalog.items[i])!=r["item"]:
        raise ValueError("Changed effect item")
    row=project(catalog,i,spec,slot,gear)
    if digest(row)!=r["row"]:
        raise ValueError("Changed effect translation")
    return row,r["after"]
