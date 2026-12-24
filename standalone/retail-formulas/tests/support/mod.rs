use retail_combat::{Encounter, Phase};
use retail_formulas::fury::controlled::{
    rage::{RagePlan, Weapon},
    CombatStats,
};

pub fn control(row: &[f64], extra: &[(u32, u8)], native: bool) -> (Encounter, RagePlan) {
    let mask = row[0] as u8;
    let entries: Vec<_> = [112259, 112255, 112276, 112300, 112279, 112301]
        .into_iter()
        .enumerate()
        .filter(|(i, _)| mask & (1 << i) != 0)
        .map(|(_, id)| (id, 1))
        .chain(extra.iter().copied())
        .collect();
    let mut stats = CombatStats::probe();
    if row[2] > 0. {
        stats = stats.human_ratings([row[2]; 4]).unwrap();
    }
    let prepare = if native {
        RagePlan::default_control
    } else {
        RagePlan::execute_control
    };
    let model = prepare(
        stats,
        868.,
        [Weapon {
            speed_ms: 3600,
            average: 335.5,
        }; 2],
        &entries,
    )
    .unwrap();
    let duration = (row[1] * 1000.) as u64;
    let fight = Encounter::new(vec![Phase {
        duration,
        enemies: vec![1],
        moving: false,
        in_melee: true,
    }])
    .unwrap();
    (fight, model)
}

#[allow(dead_code)]
pub fn bleed_build(mask: u8) -> Vec<(u32, u8)> {
    let mut extra: Vec<_> = [
        136735, 112198, 112284, 117417, 117383, 117381, 117407, 117385, 117406, 136074, 123770,
        117398, 136076, 112245, 112216, 112275, 112267, 112268, 112272, 136449,
    ]
    .into_iter()
    .map(|id| (id, 1))
    .collect();
    for (i, id) in [112271, 112270, 136451].into_iter().enumerate() {
        if mask & (1 << i) != 0 {
            extra.push((id, 1));
        }
    }
    extra
}
