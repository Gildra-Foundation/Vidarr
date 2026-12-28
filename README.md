# Vidarr · Gear Picker

**Which upgrades are worth your gold, and which bosses are worth your time?**

Vidarr helps World of Warcraft players choose gear in **Retail** and **Forever**. It compares the equipment you wear with sets you could buy, items you already own and loot you could earn. Combat simulations estimate how each change affects your character with your talents, rotation and fight settings.

## What do you get for another 5,000 gold?

Imagine you have 10,000 gold to upgrade your neck and wrists. A necklace would use almost the entire budget. A cheaper necklace leaves enough for a pair of bracers. Vidarr can test both purchases together and compare them with keeping your current gear.

In this hypothetical Retail search, all three gains exceed the simulation’s margin of error.

| Purchase | Total cost | DPS gain over current gear | Gold per added DPS |
| --- | ---: | ---: | ---: |
| Premium necklace | 9,500g | +150 | 63.3g |
| Cheaper necklace | 3,000g | +100 | **30g** |
| Cheaper necklace and bracers | 8,000g | **+180** | 44.4g |

The **two-item set** gives the largest gain and saves 1,500g compared with the premium necklace. The **cheaper necklace alone** gives the most damage per gold. Adding the bracers costs another 5,000g for 80 DPS. You can decide whether to spend that gold now or save it for another slot.

## How Vidarr finds upgrades

1. **Measure your current gear.** Vidarr imports your character and simulates a fight with your equipped items. That result is the baseline for every comparison in the search.
2. **Find items you can use.** The picker checks the slots you selected, character restrictions, item variants and available sources. For auction searches, it checks prices and quantities against your budget.
3. **Build complete sets.** Changing one piece can change the value of another. Vidarr checks which items can be worn together and prices the whole purchase. If a set needs two copies, one cheap listing cannot cover both.
4. **Simulate the candidates.** The search engine prioritizes promising combinations. The combat simulator then measures how the candidate sets perform under the same fight conditions as your current gear.
5. **Compare the trade-offs.** The Retail auction picker tracks both the largest reliable DPS gain and the lowest cost per added DPS. A gain must clear the estimated margin of error to qualify for either recommendation.

## Where to look for gear

| | Retail | Forever |
| --- | --- | --- |
| Character | Public Battle.net profile or saved character snapshot | WoWSims character profile |
| Purchases | Connected-realm auctions with a shared budget across slots | EU Normal auctions alongside gear from your bags and bank |
| Loot | Compare individual dungeon and raid drops with the item you wear and see which boss drops them | Explore raid loot and combine potential drops with auction purchases |
| Combat simulation | SimulationCraft | WoWSims Forever and ForeverSims |

For example, the Retail loot planner can tell you what a particular boss drop would add **if you obtained it**. Each drop is compared independently with your current gear. To see how two drops work together, you need to simulate the pair. The comparison also makes no prediction about how many runs the drop will take.

## How much confidence should you put in a result?

- **Small gains can be noise.** A simulated gain of 20 DPS with a margin of ±35 DPS leaves open the possibility that your current gear performs better.
- **The fight matters.** A set that wins against a single target may rank differently against a group. Compare the scenarios you actually play.
- **Check search coverage.** Missing item data or a limited search can leave combinations untested. The strongest measured set is the best among the candidates evaluated.
- **Prices can change.** Live searches use a market snapshot. Check the listings again before spending gold.

## Inside the engine

The [experimental Fury engine](docs/gildra-engine/README.md) shares Rust formulas between an analytical solver and a selective sampler. The [Mountain Thane benchmark](docs/gildra-engine/fury-rotation/hybrid/scaling/README.md) measures one candidate and a batch across one to eight threads without an external simulator. It covers a subset of talents and is separate from the existing auction search.

Vidarr is the standalone version of [Gildra’s Gear Picker](https://github.com/Gildra-Foundation/Gildra). The [Rust core](packages/gear-core) handles gear restrictions, search and pricing. [SimulationCraft](backend/internal/rotationlab) and the [Forever simulation workers](scripts/forever-auction) run fights locally. Saved character and market inputs let you repeat a comparison after changing a rotation or search rule while holding the gear and prices constant.

[Retail search design](docs/auction-gear-planner.md) · [Loot comparisons](docs/gear-farm-planner.md) · [Combat validation](docs/reports/auction-combat) · [Benchmarks and history](DEVELOPMENT.md#benchmarks-and-history) · [Developer guide](DEVELOPMENT.md)

## License

**New original contributions are source-available for noncommercial use only.** The [Vidarr Noncommercial Share-Alike License 1.0](LICENSE) requires attribution and free access to corresponding source when you distribute covered versions or let others use them over a network. Commercial use of covered material requires separate written permission from the relevant copyright holders.

Earlier MIT and AGPL grants remain in effect. The implementation published before this change remains available under its earlier terms. See [NOTICE](NOTICE) for specific revisions, third-party licenses and Blizzard asset exclusions.
