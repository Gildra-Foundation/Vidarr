"""Offline-only validation of ordered fight seeds, action, time and random streams."""
from itertools import product


def grid():
    return product(("Warrior_Fury","Mage_Fire","Priest_Shadow"),
                   (3241701,3241702,3241703),(1,3),(32,100,750))


def trace(lines,count):
    rows = [tuple(map(int,line.split())) for line in lines]
    if len(rows)!=count or any(len(r)!=6 or r[2]<=0 or r[4]<=0 for r in rows):
        raise ValueError("Missing fight, action or RNG observations")
    return rows


def compare(reference,observed):
    for i,(before,after) in enumerate(zip(reference,observed,strict=True)):
        if before!=after:
            raise ValueError(f"Trace mismatch in fight {i}")
