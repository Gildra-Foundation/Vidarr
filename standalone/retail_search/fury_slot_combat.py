"""Static two-hand and armor inputs for Fury market items."""

from dataclasses import dataclass

PLATE = ("HEAD", "SHOULDER", "CHEST", "WRIST", "HANDS", "WAIST", "LEGS", "FEET")
HANDS = ("MAIN_HAND", "OFF_HAND")
# Thalassian Phoenix Oil 8052.
OIL = round(33.63146077 * 0.4757)


@dataclass(frozen=True)
class Item:
    ident: int
    strength: int
    ratings: tuple
    armor: int
    weapon: tuple
