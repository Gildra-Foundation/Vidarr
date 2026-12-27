//! M91. Emit the ordered wakes, impacts and exact damage bits of the M82
//! equipped Slayer. Compare stdout across engine revisions using the same build.
//! The second schedule inserts phase boundaries between ordinary event times.
use retail_combat::{Actor, Encounter, Event, Output, Phase, Sink, Window};
use retail_formulas::fury::controlled::{
    rage::{EquipmentEffects, PlateSlots, SlayerTalents, Weapon},
    ProbeRace,
};
use retail_formulas::raid::{Bloodlust, Raid, Skyfury};

struct Trace;
impl Sink for Trace {
    fn record(&mut self, time: u64, event: Event) {
        println!(
            "{} {} {} {} {:?} {:x}",
            time,
            event.source,
            event.target,
            event.spell,
            event.kind,
            event.amount.to_bits()
        );
    }
}

struct Inspect<A>(A);
impl<A: Actor> Actor for Inspect<A> {
    fn step<S: Sink>(
        &mut self,
        now: u64,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<u64>, retail_combat::Error> {
        let next = self.0.step(now, w, out)?;
        println!("wake {now} {next:?}");
        Ok(next)
    }
}

fn main() {
    let slayer = SlayerTalents::from_profile("talents=CgEASWsDSHNyPDXnbxuIhH3ZdDAAAAAAgGDzMmZ2MzMzMDjZmZGzYmlZmxMzMbmZmBAAixy2ALgJYGmAzwGwMDjNAAYmhxYYMYM").unwrap();
    let (stats, ap) = ProbeRace::MagharOrc
        .stats(
            1766.
                + retail_formulas::FURY_FOOD_STRENGTH
                + retail_formulas::FURY_AUGMENTATION_STRENGTH,
            [
                599.,
                976.,
                1009. + retail_formulas::FURY_FLASK_MASTERY_RATING,
                181.,
            ],
            [141.94444, 125.69444],
        )
        .unwrap();
    for start in [0, 7583] {
        let p = slayer
            .prepare_with_raid(
                stats,
                ap,
                [511., 452.5].map(|average| Weapon {
                    speed_ms: 3600,
                    average,
                }),
                2167.,
                PlateSlots([
                    271456, 271454, 271459, 272262, 271457, 159442, 271455, 268260,
                ]),
                EquipmentEffects {
                    keeper_level: Some(321),
                    weapon_enchants: [None, Some(7983)],
                    guillotine_level: Some(318),
                    venomfang_level: Some(334),
                    opening_potion: true,
                    ..Default::default()
                },
                Raid {
                    bloodlust: Some(Bloodlust::at(start).unwrap()),
                    skyfury: Skyfury::Full,
                    ..Raid::PASSIVES
                },
            )
            .unwrap();
        let phase = |duration| Phase {
            duration,
            enemies: vec![1],
            moving: false,
            in_melee: true,
        };
        for phases in [
            vec![phase(120000)],
            vec![phase(37104), phase(25110), phase(57786)],
        ] {
            let fight = Encounter::new(phases).unwrap();
            for trial in 0..16 {
                let mut actor = Inspect(p.start(171301, trial));
                fight.run(&mut actor, &mut Trace).unwrap();
            }
        }
    }
}
