"""Priced permanent consumables, separate from the recipes teaching those spells."""
from collections import Counter, defaultdict
import json
from pathlib import Path

from auctions import Buyouts, positive_int
from player_gear import Worn

# Blizzard static-forever-eu item_class 0, subclass 6 (permanent) and scopes
# from 0/14, joined to the pinned WoWSims effect and equipment type. The two
# identically named Agility bracer scrolls give +9 (273597) and +5 (273614).
PERMANENT = {int(k):v for k,v in json.loads(Path(__file__).with_name("permanent-items.json").read_bytes()).items()}


class Improvements:
    def __init__(self, rows, catalog):
        self.prices = defaultdict(list)
        self.options = defaultdict(list)
        self.effects = {}
        seen = set()
        for lot in rows:
            item = lot["item"]
            product = item["id"]
            if product not in PERMANENT or set(item)!={"id"}:
                continue
            price,ident,qty = lot.get("unit_price"),lot["id"],lot["quantity"]
            if ident in seen or not all(map(positive_int,(ident,price,qty))):
                raise ValueError("Invalid enhancement price or quantity")
            seen.add(ident)
            effect,kind,name = PERMANENT[product]
            matches = [e for e in catalog.enchants.get(effect,[]) if e["type"]==kind]
            if not matches:
                continue
            e = matches[0]
            if product not in self.effects:
                self.effects[product] = e
                for target in (kind,*e.get("extraTypes",())):
                    self.options[target].append(product)
            self.prices[product].append((price,ident,qty))
        for offers in self.prices.values():
            offers.sort()
        self.by_equipment = {}

    @classmethod
    def from_index(cls, products, catalog):
        native = cls([], catalog)
        native.indexed = True
        for product,effect,prices in products:
            native.effects[product] = effect
            native.prices[product] = list(map(tuple,prices))
            for kind in (effect["type"],*effect.get("extraTypes",())):
                native.options[kind].append(product)
        return native

    def choices(self,player,w):
        key = (player.class_name,frozenset(player.professions),w.base)
        if key not in self.by_equipment:
            item = player.catalog.items[w.base]
            mapping = {}
            for product in self.options[item["type"]]:
                effect = self.effects[product]
                if player.enchant_fits(effect,item):
                    mapping.setdefault(effect["effectId"],[]).append(product)
            self.by_equipment[key] = mapping
        return self.by_equipment[key]

    def expand(self,player,result,budget):
        for slot,gear in result.items():
            for w in tuple(gear):
                if not w.base:
                    continue
                for effect,products in self.choices(player,w).items():
                    if any(self.prices[p][0][0]<=budget for p in products):
                        gear.add(Worn(w.base,w.suffix,effect))

    def payment(self,player,gear,market,budget,details=False):
        # Keep exact enchanted copies first. Leftover copies may be overwritten,
        # but never move an enchant independently or strip one for free.
        worn = Counter(x for x in gear if x.base)
        surplus = Counter()
        for w,n in (player.owned-worn).items():
            surplus[w.variant] += n
        bare,upgraded,required = Counter(),Counter(),Counter()
        for w,n in (worn-player.owned).items():
            if not w.enchant:
                bare[w.variant] += n
                continue
            products = self.choices(player,w).get(w.enchant)
            if not products:
                return None
            required[tuple(sorted(products))] += n
            upgraded[w.variant] += n
        cost,ids,lines = 0,[],[]
        for variant,n in (bare+(upgraded-surplus)).items():
            quote = market.quote(variant,n)
            if not quote:
                return None
            cost += quote[0]
            ids.extend(quote[1])
        used = Counter()
        for products,need in required.items():
            offers = sorted((price,ident,qty,p) for p in products for price,ident,qty in self.prices[p])
            for price,ident,qty,p in offers:
                take = min(need,qty-used[ident])
                if not take:
                    continue
                used[ident] += take
                cost += price*take
                ids.append(ident)
                if details:
                    lines.append(dict(id=ident,name=PERMANENT[p][2],quantity=take,copper=price*take,enhancement=True))
                need -= take
                if not need:
                    break
            if need:
                return None
        if cost>budget:
            return None
        return lines if details else (cost,tuple(sorted(ids)))


def market_book(snap, catalog, enhanced, *, encoded=None):
    import gear_core
    if gear_core.library():
        if encoded is None:
            encoded = {"auctions":snap["auctions"]}
            if enhanced:
                encoded["commodities"] = snap["commodities"]
        return gear_core.buyouts(encoded,catalog,enhanced)
    book = Buyouts(snap["auctions"], catalog.resolve)
    if enhanced:
        book.improvements = Improvements(snap["commodities"],catalog)
        book.counts["permanentProducts"] = len(book.improvements.effects)
    return book
