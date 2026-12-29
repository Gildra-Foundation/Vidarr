//! Precompute probability projections only for coarsened rage grids.
//! The optional nonuniform mesh preserves current affordability and the
//! linear pieces of Execute cost. It need not preserve future decisions
//! after further grants, or the full distribution within each piece.
use super::{Grid, Rage};
use crate::Error;
type Pair = [(Rage, f64); 2];

pub(super) enum Projection {
    Exact,
    Table(Vec<Pair>),
}

impl Projection {
    pub fn new(
        grid: Grid,
        cap: Rage,
        rampage: Rage,
        execute: Option<[Rage; 2]>,
        clap: Option<Rage>,
    ) -> Result<Self, Error> {
        // The variable horizon uses exact rage for every combination
        // of health, buffs and strength stacks. Identity needs no storage.
        if grid == Grid::Exact {
            return Ok(Self::Exact);
        }
        let max = cap.units();
        if !matches!(grid, Grid::Thresholds) {
            return Ok(Self::Table(
                (0..=max)
                    .map(|t| grid.uniform(Rage::from_units(t), cap))
                    .collect::<Result<_, _>>()?,
            ));
        }
        let step = Rage::from_points(5.)?.units();
        let mut anchors: Vec<_> = (0..=max).step_by(step as usize).collect();
        anchors.push(max);
        // APL 49/87: >= 100. APL 59: > 100.
        let boundary = Rage::from_points(100.)?.units();
        for first in [rampage.units(), boundary, boundary + 1]
            .into_iter()
            .chain(execute.into_iter().flatten().map(Rage::units))
            .chain(clap.map(Rage::units))
        {
            if first > 0 && first <= max {
                anchors.extend([first - 1, first]);
            }
        }
        anchors.sort_unstable();
        anchors.dedup();
        let mut table = Vec::with_capacity(max as usize + 1);
        for span in anchors.windows(2) {
            let (lo, hi) = (span[0], span[1]);
            for t in lo..hi {
                let w = f64::from(t - lo) / f64::from(hi - lo);
                table.push([(Rage::from_units(lo), 1. - w), (Rage::from_units(hi), w)]);
            }
        }
        table.push([(cap, 1.), (cap, 0.)]);
        Ok(Self::Table(table))
    }

    pub fn project(&self, remaining: Rage) -> Pair {
        // RageRules::balance has already applied the resource cap.
        match self {
            Self::Exact => [(remaining, 1.), (remaining, 0.)],
            Self::Table(table) => table[remaining.units() as usize],
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn rage(points: f64) -> Rage {
        Rage::from_points(points).unwrap()
    }

    #[test]
    fn exact_rage_needs_no_table_at_either_cap() {
        for cap in [rage(100.), rage(130.)] {
            let grid = Projection::new(Grid::Exact, cap, rage(80.), None, None).unwrap();
            assert!(matches!(grid, Projection::Exact));
            for t in 0..=cap.units() {
                let r = Rage::from_units(t);
                assert_eq!(grid.project(r), Grid::Exact.uniform(r, cap).unwrap());
            }
        }
    }

    #[test]
    fn cached_uniform_grid_matches_direct_projection_at_every_balance() {
        for grid in [Grid::One, Grid::Two, Grid::Five] {
            for cap in [rage(100.), rage(130.)] {
                let table = Projection::new(grid, cap, rage(80.), None, None).unwrap();
                for t in 0..=cap.units() {
                    let r = Rage::from_units(t);
                    assert_eq!(table.project(r), grid.uniform(r, cap).unwrap());
                }
            }
        }
    }

    #[test]
    fn partial_intervals_preserve_mass_mean_and_the_actual_cap() {
        for points in [100., 105., 130., 136., 136.5] {
            let cap = rage(points);
            for (grid, step) in [(Grid::One, 20), (Grid::Two, 40), (Grid::Five, 100)] {
                let table = Projection::new(grid, cap, rage(80.), None, None).unwrap();
                for tick in 0..=cap.units() {
                    let r = Rage::from_units(tick);
                    let [(a, p), (b, q)] = table.project(r);
                    assert_eq!(a.units(), tick / step * step);
                    assert_eq!(b.units(), (tick.div_ceil(step) * step).min(cap.units()));
                    assert!(p >= 0. && q >= 0. && (p + q - 1.).abs() < 1e-14);
                    assert!((a.points() * p + b.points() * q - r.points()).abs() < 1e-12);
                }
            }
        }
        let table = Projection::new(Grid::Five, rage(136.), rage(80.), None, None).unwrap();
        assert_eq!(
            table.project(rage(135.5)),
            [(rage(135.), 0.5), (rage(136.), 0.5)]
        );
    }

    #[test]
    fn expectations_affordability_and_strict_comparisons_survive_projection() {
        for cap in [100., 105., 130., 136.] {
            for (minimum, maximum) in [(20., 40.), (0., 20.), (17.5, 35.), (12.5, 37.5)] {
                let grid = Projection::new(
                    Grid::Thresholds,
                    rage(cap),
                    rage(80.),
                    Some([rage(minimum), rage(maximum)]),
                    Some(rage(10.)),
                )
                .unwrap();
                let flags = |v: f64| [v >= minimum, v >= 10., v >= 80., v >= 100., v > 100.];
                for t in 0..=rage(cap).units() {
                    let r = Rage::from_units(t);
                    let x = r.points();
                    let mut mean = 0.;
                    let mut spend = 0.;
                    let mut mass = 0.;
                    for (q, p) in grid.project(r) {
                        if p == 0. {
                            continue;
                        }
                        let y = q.points();
                        assert!(p > 0. && y <= cap);
                        assert_eq!(flags(y), flags(x));
                        mass += p;
                        mean += p * y;
                        if y >= minimum {
                            spend += p * y.min(maximum);
                        }
                    }
                    assert!((1. - mass).abs() < 1e-14);
                    assert!((mean - x).abs() < 1e-12);
                    let expected = if x >= minimum { x.min(maximum) } else { 0. };
                    assert!((spend - expected).abs() < 1e-12);
                }
            }
        }
    }
}
