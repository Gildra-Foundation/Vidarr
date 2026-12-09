"""The active Book control is specific to the measured Combat rogue rotation."""
from calibrate import digest
from native_cast_items import project
from native_utility import ENCOUNTER

ITEM = 13353
SPEC = "rogue-combat"
PATCH = "7ecf805360b7c2b3697bccd11de5106e5d8530dd11ef91a3dcfcece0f202630f"
ROTATION = "81b5dd6482fac28d993f3e463587bc059f80bf81cc306fbfe789498cafd09c7e"
SOURCE = "6d6ae140a4ec61d2ed5852958d9fed7dd861eba69534bca5673e63106bcb7983"
TRIAL = "85333aa2efe50e44ab07aefdb00e4e60681be99d3f861f87a1450ac8cef9c7d6"
ROW = "d81c158321734a39600a060fad99ff23305eee26035992a05f0bafedf7183e70"
AFTER = "1df4c0ba899565817cde454b7fa289163897ea76ea3d8590c53e70beb0b651e9"


def validate(bundle, original, player):
    marker = bundle/"BOOK-REVISION"
    if not marker.is_file() or marker.read_text().strip()!=PATCH:
        raise ValueError("Unverified guardian build")
    if (original.get("off_hand")!=0 or player.get("distanceFromTarget")!=5
            or digest(player.get("rotation"))!=ROTATION):
        raise ValueError("Unverified guardian activation")


def checked_row(catalog,spec,engine,gear,slot,trial,encounter):
    if (spec!=SPEC or engine!="spec" or slot!="off_hand" or gear.get(slot)!=ITEM
            or digest(trial)!=TRIAL or digest(encounter)!=ENCOUNTER):
        raise ValueError("Unverified guardian trial")
    if digest(catalog.items[ITEM])!=SOURCE:
        raise ValueError("Different guardian item")
    row = project(catalog,ITEM,spec,slot,gear) | {"effects":["Use: Summon Skeleton (17490)"]}
    if digest(row)!=ROW:
        raise ValueError("Different guardian projection")
    return row,AFTER
