//! Global multipliers on critical damage are distinct from changes to
//! critical chance and from action-specific multipliers on bonus damage.
use crate::Error;

#[derive(Clone, Copy, Debug, PartialEq)]
pub struct CriticalDamage(f64);
impl Default for CriticalDamage {
    fn default() -> Self {
        Self(1.)
    }
}
impl CriticalDamage {
    pub fn with_diamond(self, colors: u8) -> Result<Self, Error> {
        if colors > 4 {
            return Err(Error::Entry);
        }
        Ok(Self(
            self.0 * (1. + f64::from(colors) * crate::MID2.diamond),
        ))
    }
    /// Lash Out 1238623#1. All-school player crit multiplier, before the
    /// attack-specific modifier on the bonus portion of a critical hit.
    pub(crate) fn lash_out() -> Self {
        Self(1.01)
    }

    pub fn mountain() -> Self {
        Self(crate::MOUNTAIN_CRIT)
    }

    /// Enchantment IDs, with one optional entry per equipped ring.
    pub fn with_rings(mut self, enchants: [Option<u32>; 2]) -> Result<Self, Error> {
        for id in enchants.into_iter().flatten() {
            self.0 *= crate::RING_CRIT
                .iter()
                .find(|r| r.0 == id)
                .ok_or(Error::Entry)?
                .1;
        }
        Ok(self)
    }

    /// Equivalent to action_t::total_crit_bonus for ordinary PvE attacks.
    /// Apply action-specific bonus multipliers after this step.
    pub fn bonus(self) -> f64 {
        2. * self.0 - 1.
    }
    pub fn expected(self, chance: f64) -> f64 {
        1. + chance * self.bonus()
    }
}

#[test]
fn stacking_matches_live_charge_and_auto_attack_traces() {
    let normal = CriticalDamage::default();
    let dwarf = CriticalDamage::mountain();
    let rings = [Some(7967), Some(7967)];
    for (profile, expected) in [
        (normal, 1.),
        (normal.with_rings([Some(7967), None]).unwrap(), 1.04),
        (normal.with_rings(rings).unwrap(), 1.0808),
        (dwarf, 1.04),
        (dwarf.with_rings(rings).unwrap(), 1.122416),
        (normal.with_rings([Some(7966), Some(7967)]).unwrap(), 1.0604),
    ] {
        assert!((profile.bonus() - expected).abs() < 1e-10);
        assert_eq!(profile.expected(0.), 1.);
        assert!((profile.expected(1.) - 1. - expected).abs() < 1e-10);
    }
    assert!(normal.with_rings([Some(8041), None]).is_err());
}
