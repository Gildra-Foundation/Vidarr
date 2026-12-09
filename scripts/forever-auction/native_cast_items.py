"""Limit effects to the exact measured equipment, encounter, and caster build."""
from copy import copy,deepcopy

from calibrate import digest
from native_hands import translate, with_damage
from native_sets import isolated
from native_utility import ENCOUNTER

PATCH = "fa2beaa1b348a95049faa1cfa71c7e3699162cfdd9f0330307a7e23ebca61cf0"
RECORDS = {
    11808: {
        "spec": "warrior-fury",
        "slot": "head",
        "item": "a0101fd495be581d957da1f58dfc5ea4a56ab8723fb3160fe9461b8c4975efb8",
        "row": "187313e503de096a2a67c16468170cf46a21a8dff0acaa126388d1235574406f",
        "trial": "a35767da672ca2508020ae1885a2ebbb1f393fc2bb31cf1b9056ce18c161cda8",
        "after": "c107e8d8f08368e16d1da0cd08a8bd9d437181359f6de71549a7c0f86718d5a3",
    },
    13353: {
        "spec": "warrior-fury",
        "slot": "off_hand",
        "item": "6d6ae140a4ec61d2ed5852958d9fed7dd861eba69534bca5673e63106bcb7983",
        "row": "90540a49aa54fd6d902a6d4d5f0b67fb8beca2685fe54d134fbd9388921bd055",
        "trial": "f44ccb5119d30466b0a9281826890937e893def96aa16f70e323cf72d201cd83",
        "after": "6b83e74b4acbbadee16e69492ec8c361b62753968f2fc3f19f20f95b088dc329",
    },
    13382: {
        "spec": "warrior-fury",
        "slot": "trinket2",
        "item": "9146a74bad34ed6717588aac2e4ee63446f0022df45e9362162d824e9d039113",
        "row": "f2d8dee95e140e7deee6a44863fc89177fd55f7a95d2f0f9e32bdcea8f45bc08",
        "trial": "7ade96a70deb8ad37501b94fdae06788c1c128601ac6b26546781c823954c2ea",
        "after": "9e0812db83f8f685d05bebc2d5a9da2f9e24b664499adab1b92abf14ecfc7083",
    },
    3456: {
        "spec": "warrior-fury",
        "slot": "trinket2",
        "item": "b3bd8ffa36f65c4b33e6a2a9cf08841aa5fd5cabc2d4bfa23ee1a49085728ca9",
        "row": "49379f34489e981af33cbedebfd6a5d159a00c348080cde2c409e07c39d6b615",
        "trial": "1eab8b3a483a3cdd161b54c2468c89717725af848cb91c549ee941d5fb51ae05",
        "after": "05694f5b3dd79adc96767cebafb3d0302518c88ed0e5b997be5b45013fa48db3",
    },
    9492: {
        "spec": "warrior-fury",
        "slot": "head",
        "item": "702c4b49fb8c8cbf6d5ee97f9debeff810d31a1700c5f5a77f60a649c1644804",
        "row": "1b31ad5977c80cd9b08a01bbf3baa87f12d48e8cf4c293fc24645e06e23b26d6",
        "trial": "e1adf95a24a5dd57490b20a2d6a2c38b6097c4c2594ccfa40863c06410595934",
        "after": "139ec2e7bd9488ca9521ee2e8a5d9683cfbf53107807465500146ece0256d4bf",
    },
    273840: {
        "spec": "mage-fire",
        "slot": "trinket2",
        "item": "49b6a96571bc453bcad514289bfb74f14133c22a8d6382c320c667922204f635",
        "row": "771682753e90d48d093d3d833d19e2e838afa8f1799e0eadca9bed5952db59cb",
        "trial": "198b220978e929bdc6126a9f9a2ef4a35e94ba4a0e06cd68aa503a27d8d427be",
        "after": "f194dbfa2846790e4a3c389f3cb3d72c052eb64b9a18d98f1025722ff894a6d2",
    },
    5198: {
        "spec": "mage-fire",
        "slot": "ranged",
        "item": "ac4789b1a2922ec0df21ef98ee33548994fcd7886fd3e5ae3c0a3b938c248cc2",
        "row": "c36aa783b3dbd5df564754e9cf0e3a2a7941b657d5b056c5bae0bc5bc8a38b32",
        "trial": "2484366f059d3bd625dae39e97fb0151f3323fab872ec4cc2ca42d42f00c6c49",
        "after": "5d796264d91eb3639118b2196b429d86d7af7bd37106f692bffd75cb2642e8dc",
    },
    276743: {
        "spec": "mage-fire",
        "slot": "trinket2",
        "item": "9d52e66f324f43ae3cf9df7f95d9cbf68dc8e0fce7b94ebb0113feaeef9a7d08",
        "row": "c31ea91a59ae92a5b679cf9cf76b527f3079508e624c92c302fe7bbb1aa5417f",
        "trial": "806615d9ef6213e9999464557c32fc49c84d6ebdbc30ffe0a75a81920d0fe358",
        "after": "cef414f9bf2f7b53e2427f5e9c3cd47dda28013ad8be75fa4abbb8ce9eb75b8f",
    },
    18354: {
        "spec": "warlock-destruction",
        "slot": "trinket2",
        "item": "85433fb20b58e91a0e0ca2710f7109ff83531b8d73127c231878c8333f859a5b",
        "row": "31278170c702e387d475e2ab5eac303487e1c40fb75d98510b457b7f09a6fa67",
        "trial": "9eca78b0a418d70c02cd575138f13382811c4df8bbe4d2dad4311002104da5b7",
        "after": "75c3b51600af6371338fcd7dd478f770ea067464dac12b3fde824979580e58aa",
    },
    10844: {
        "spec": "hunter-marksmanship",
        "slot": "main_hand",
        "item": "75ec267c38ccad3e0b7f5a5fe8af1004aa8bade322811cb3a4e8a32fc0eea1c6",
        "row": "fc2c972b1694d7b47f572e36d141fccf6bb905a81fb13451802ca4ad49752612",
        "trial": "9a69fb54c4768d821243f7bd7e950d2694e3d4727a68a8b74a8dcf2882c79de9",
        "after": "005a4953c409da61ed3b254cbfd41dacbc976ca85137cf531d8fed6dfa5da779",
    },
    18082: {
        "spec": "hunter-marksmanship",
        "slot": "main_hand",
        "item": "cf18bc2dcaed7218fe37084a862cd5e85618b5333d99752410e20af04441c7de",
        "row": "8d2ffd7d6084cdbd61981eec8c7a8782bc282b8b6d44fad90dab21da8a0e1222",
        "trial": "44c105a2af11b502100fb8928e3a7b1f162e75127755890939bb6b19d1e2efb7",
        "after": "242470eb5fdb281d2e37f065fe7813e37ab1e449d5d90add1ca14d564e1c5127",
    },
    18396: {
        "spec": "warrior-fury",
        "slot": "main_hand",
        "item": "db54230bc5d8dd16887e57561b83149ef447220835c6905009abbf113b485f18",
        "row": "a0c4c63ed9284e01b1b51cac604d37f16bf6c31d47beafe2beacb43463067ff7",
        "trial": "522b48204382e6b2424236d2df537d0a5bdd57ea1a8f6fbe2b43a2298cecd96d",
        "after": "afad17ec59dbacbe6859311a1b16fa7ac04fe15c04170de9a261cf4c6a8de530",
    },
    273003: {
        "spec": "warrior-fury",
        "slot": "main_hand",
        "item": "b0615307d45d31ac1b2998e4adef350bb242d02b4b67f0b4571394e9d5168c0d",
        "row": "ad3fc0514e3921912917a67e7bb61995fbab4c2f95f0d4b618f85e38f579c60e",
        "trial": "17bec66fa4f9ac73da5e3f5e38f0500781f52a6b200aa4437bcebde147573d28",
        "after": "bbbbbc9b39671e1589027ee8f40cbe1d0f34a36ee3f94b3e9b98919aca9ec6a4",
    },
    9419: {
        "spec": "warrior-fury",
        "slot": "main_hand",
        "item": "b755659b2588f84515d77eff71ad9e211c5ad542b7036217b1371e8150e2211d",
        "row": "35160a43e8dab7e4606e961efc79e954b7b4f22394d5126f0e1e78db8d8e4f5d",
        "trial": "189297d422a42b0508de0fc1493bf8f7538db6c0a93b0a41f4344b557c6f10bd",
        "after": "bd3be3bdd0d73fe38babb0173d7f2f8c5e9c5089e854a36b0d5eac3748248b67",
    },
    273041: {
        "spec": "rogue-combat",
        "slot": "waist",
        "item": "50607c12019a6dba967d1fd65c4b2d47d2b436fccd5fe63cb79621339fcc1c45",
        "row": "36b7fe05c7a62dfd5b8743c3c2318792c5b53ca90877c71bf37bbe08c5820cca",
        "trial": "c223ee31f1c452bd697b44632ecd8428d37ce86107c3e5153aaa9eb3a8bb2233",
        "after": "b11ba1d8cb7590a0b562e2431776013359f23fd94933c58f7a5ec2ec6da5cf3f",
    },
    13937: {
        "spec": "druid-balance",
        "slot": "main_hand",
        "item": "1c465f79b03dcea757b7b039c6c0b3d687b73fd83289d4a3e9ae4383579a40e4",
        "row": "a55f18fcd38f293a4ad82d20310971ce4f5dbe3affa40f8ef2e0288541c109d1",
        "trial": "732b9a68ab4ea4b33f1b11c2fb30136e6b9b8064774507f32cc6eb79469a5484",
        "after": "c299895289d56d05e35496178cbe48c396ca0cff31027008b39a4294d2201c53",
    },
    280071: {
        "spec": "hunter-marksmanship",
        "slot": "trinket2",
        "item": "8378a2fa2a11eac5949d8fcacc8160dec711a3a782e8dfa29d6c8e63a716ad5f",
        "row": "1af23c20520fece30ecb1d7fae33dcd166e149fbe4a4cceecc69633af58edd0c",
        "trial": "2ca094cee92095347e20c7e3a7c53a81b8ee3023f9ae0980ec7a4619610a3d92",
        "after": "8fb925900adbba3e1648c1abd1996a76c148e30011df78f5118568840f91ea5e",
    },
    274609: {
        "spec": "hunter-marksmanship",
        "slot": "head",
        "item": "1b52818f6f4af6dee45be964b32cf66f6ca9aa4020b1ba9d161f1fdd0d99d086",
        "row": "19d7cd51f25ce036da10cd0c692bd2e037d757553099c8378ce2302da0af8364",
        "trial": "4bbdd06afeae4e4ee0292e53b2189e622c103caaea0683040199953783accd30",
        "after": "6adbf62d5d63fa2aab8fe595763c571408e3cfc115cf8adc61b9763745fe52e2",
    },
    280032: {
        "spec": "mage-fire",
        "slot": "trinket2",
        "item": "2eea28694d0f8bd7fc4877cb8a30fba49893bcdcb5184badaafd34db7e8f2079",
        "row": "b578fee0c87e7a6bf7d18d98dd7cb04ee0d7d6102551e55a992976d6caa93815",
        "trial": "bc340b7794ae81e704b726dd79ba4f09062e0d7539f29e11d6b83d5140307131",
        "after": "84e2c58debb09a9acfe14a41af0830159a575655d2e42d6f9fa1d6505b26e3d1",
    },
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


TIMED = {
    13937: "Use: Headmaster's Charge (18264)",
    280071: "Use: Flamebreak Talisman (1315878)",
    274609: "Use: Serpentbane (1295039)",
    280032: "Equip: Grounded Electroshocks (1311505)",
}
MARKERS.update(TIMED)
EYE_PATCH = "939a23bfbb754ec0731b828be81f34a2d3f641f3b68b14eaae1b72286bc80791"
MARKERS[273840] = "Equip: Cursed Murloc Eye (1292674)"
NO_CAST = frozenset((9419,10844,18082,18396,273003))
# Only the measured Fury rotation omits these activations. Never extrapolate
# to an APL that casts cooldowns, even with identical equipment and target.
NO_USE = frozenset((3456,9492,11808,13353,13382))
FURY_ROTATION = "fdc649df49d2985918eeb73ce333c75acf245a35fb6f6efe4227692ae30cf0be"
VACANT = (3456,9492,11808,13353,13382,273840,276743,18354,273041,274159, 13515, 22268, 280071, 274609, 280032)


def project(catalog,i,spec,slot,gear):
    from native_loot import passive_row
    isolated(catalog,i,gear.values())
    item=deepcopy(catalog.items[i])
    for key in ("itemEffects","procRate","mobTypes","creatureFamilies"):
        item.pop(key,None)
    scaling=item["scalingOptions"]["0"]
    # Cookie's Stirring Rod grants Cooking speed. Validate the weapon itself
    # even though this fire mage rotation never fires a wand.
    if i == 5198:
        if item.get("rangedWeaponType") != 5 or scaling.get("stats") or slot != "ranged":
            raise ValueError("Unexpected cooking wand")
        return with_damage(dict(id=i, name=item["name"], equipSlots=["ranged"], slot="Ranged", stats={},
                                spellSchool=item["spellSchool"], subclass="Wand", effects=[]), item)
    if i==273817 and scaling.pop("mobTypeStats")!=[{"mobTypes":[8],"stats":{"14":12,"15":12}}]:
        raise ValueError("Changed undead bonus")
    if i in (13515,280032,273840):
        if set(scaling)!={"ilvl","randPropPoints"}:
            raise ValueError("Unexpected permanent stats")
        return dict(id=i,name=item["name"],equipSlots=["trinket1","trinket2"],slot="Trinket",stats={},effects=[MARKERS[i]] if i in MARKERS else [])
    plain=copy(catalog)
    plain.items=catalog.items|{i:item}
    row=translate(plain,i,"spec",i) if slot in ("main_hand","off_hand") else passive_row(plain,i,"spec",gear.values(),spec=spec,slot=slot)
    return row|dict(effects=[MARKERS[i]]) if i in MARKERS else row


def validate_rotation(i, player):
    if i in NO_USE and digest(player.get("rotation")) != FURY_ROTATION:
        raise ValueError("Unverified item activation")


def validate_pet(i, player):
    if i == 18354 and player.get("warlock",{}).get("options",{}).get("classOptions",{}).get("summon") != "Succubus":
        raise ValueError("Unverified pet for Pimgib's Collar")


def validate(bundle,i,original):
    if i in VACANT and original.get(RECORDS[i]["slot"])!=0:
        raise ValueError("Unverified caster baseline")
    marker=bundle/"CASTER-REVISION"
    if i in MARKERS and (not marker.is_file() or marker.read_text().strip()!=PATCH):
        raise ValueError("Unverified caster build")
    if i == 273840:
        eye = bundle / "EYE-REVISION"
        if not eye.is_file() or eye.read_text().strip() != EYE_PATCH:
            raise ValueError("Unverified Eye build")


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
