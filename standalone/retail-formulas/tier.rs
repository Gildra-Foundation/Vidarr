//! Direct DBC set membership and thresholds. Combat modules implement
//! activation and timing independently of this inventory.
use crate::{spell, Error, Spell, TIER_SETS};

pub struct TierSet {
    pub spec: u16,
    pub season: u8,
    pub id: u32,
    pub name: &'static str,
    pub items: [u32; 5],
    pub bonuses: [u32; 2],
}

pub fn find(spec: u16, season: u8) -> Option<&'static TierSet> {
    TIER_SETS
        .binary_search_by_key(&(spec, season), |s| (s.spec, s.season))
        .ok()
        .map(|i| &TIER_SETS[i])
}

impl TierSet {
    /// Count distinct item IDs. Repeating the same slot cannot activate a bonus.
    pub fn pieces(&self, equipped: &[u32]) -> usize {
        self.items.iter().filter(|id| equipped.contains(id)).count()
    }
    pub fn active(&self, equipped: &[u32]) -> Result<[Option<&'static Spell>; 2], Error> {
        let count = self.pieces(equipped);
        let mut result = [None; 2];
        for (i, &id) in self.bonuses.iter().enumerate() {
            if count >= 2 * (i + 1) {
                result[i] = Some(spell(id).ok_or(Error::Entry)?);
            }
        }
        Ok(result)
    }
}

#[test]
fn both_seasons_cover_each_spec() {
    assert_eq!(TIER_SETS.len(), 2 * crate::SPECS.len());
    for spec in crate::SPECS {
        for season in [1, 2] {
            let set = find(spec.id, season).unwrap();
            assert_eq!(set.pieces(&[set.items[0]; 4]), 1);
            let other = find(spec.id, 3 - season).unwrap();
            assert_eq!(set.pieces(&other.items), 0);
            for count in 0..=5 {
                let [two, four] = set.active(&set.items[..count]).unwrap();
                assert_eq!(two.is_some(), count >= 2);
                assert_eq!(four.is_some(), count >= 4);
            }
        }
    }
}
