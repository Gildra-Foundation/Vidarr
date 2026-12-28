//! Background Avatar and Burst of Power share the parent's bolt. No
//! additional Lightning check is permitted after the parent has resolved.
use super::*;
use crate::fury::rotation::Effect;

impl View<'_> {
    pub(super) fn lightning(
        &self,
        lane: &mut Lane,
        m: &Model,
        e: Effect,
        draw: &mut Option<Ticket>,
        mut visit: impl FnMut(&mut Lane, &mut Option<Ticket>) -> Result<(), Failure>,
    ) -> Result<(), Failure> {
        if e.bolts == 0 {
            return visit(lane, draw);
        }
        // One optional check per parent, plus Flashing Skies on Blast.
        // Price both with the same snapshot used by Model::effects.
        if e.bolts > 2 || self.slayer.is_some() {
            return Err(Error::Entry.into());
        }
        let proc = m.lightning[usize::from(lane.x.s.enrage > 0)];
        let a = crate::fury::rotation::storm::avatar_weights(e.bolts, proc.avatar_chance);
        // Power's own ICD permits only one refresh for the whole group.
        let b = m.power.map_or(Ok(0.), |p| p.trigger_probability(e.bolts))?;
        lane.r.gain(&mut lane.x, m, Rage::default(), e.bonus_gain)?;
        let joint = std::array::from_fn::<_, 6, _>(|i| a[i % 3] * if i < 3 { 1. - b } else { b });
        for (i, q) in weights(joint, draw).into_iter().enumerate() {
            if q == 0. {
                continue;
            }
            let mut scratch = None;
            let child = lane.child(q, draw, &mut scratch);
            let x = &mut child.x;
            let grants = (i % 3) as u32;
            if grants > 0 {
                // A background cast cannot extend an existing Avatar.
                if x.s.storm.0 != 0 || self.law.avatar_duration == 0 {
                    return Err(Error::Entry.into());
                }
                self.law.thunder.extend(
                    x,
                    self.law
                        .avatar_duration
                        .checked_mul(grants)
                        .ok_or(Error::Overflow)?,
                    self.law.timing,
                )?;
            }
            if i >= 3 {
                // Refresh even at the cap. The cooldown is reset by a
                // subsequent empowered Bloodthirst/Bloodbath, never here.
                x.s.power.count = m.power.ok_or(Error::Entry)?.max_stacks;
                x.power_left = self.law.power_duration;
            }
            visit(child, draw)?;
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::tests::thane;
    use super::*;

    const MS: u64 = 3000;

    fn close(a: f64, b: f64) {
        assert!((a - b).abs() <= 1e-10 * b.abs().max(1.), "{a} vs {b}");
    }

    #[test]
    fn one_bolt_drives_rage_and_both_grants_but_damage_is_integrated() {
        let h = thane(&[118834, 112281, 119139]);
        let law = h.variable.as_ref().unwrap();
        let hp = Health::new(1_000_000).unwrap();
        let v = law.view(&h, hp).unwrap();
        for action in [Action::RagingBlow, Action::CrushingBlow, Action::Execute] {
            for active in [false, true] {
                let mut x = Point {
                    elapsed: 900 * MS,
                    hands: [2000 * MS; 2],
                    queued: Some(action),
                    reck: if action != Action::RagingBlow {
                        1000 * MS
                    } else {
                        0
                    },
                    cooldown: 8000 * MS,
                    ..Default::default()
                };
                x.s.storm.0 = if active { 200 * MS as u32 } else { 0 };
                x.s.rage = Rage::from_points(40.).unwrap();
                x.s.bt = 555 * MS;
                let m = v.model(&x);
                let b = m.lightning[0];
                assert!(b.rage.points() > 0.);
                let mut plain = x;
                if action == Action::Execute {
                    let e = m.execute.unwrap()[0];
                    plain.gain(m, e.cost(x.s.rage).unwrap(), e.rage).unwrap();
                } else {
                    plain.gain(m, Rage::default(), m.rb_gain).unwrap();
                }
                let physical = m.effects(x.s, Some(action), None).unwrap()[0].damage * m.physical;
                let mut mass = [0.; 5];
                v.row(x, &mut None, |y, q, r| {
                    let storm = y.s.storm.0 > 100 * MS as u32;
                    let power = y.s.power.count != 0;
                    let proc = y.s.rage > plain.s.rage;
                    assert!(proc || !(storm || power));
                    assert_eq!(y.s.bt, 455 * MS);
                    assert_eq!(y.s.power.count, if power { 2 } else { 0 });
                    assert_eq!(y.power_left, if power { 14900 * MS as u32 } else { 0 });
                    assert_eq!(
                        y.s.storm.0,
                        if active {
                            100 * MS as u32
                        } else if storm {
                            3900 * MS as u32
                        } else {
                            0
                        }
                    );
                    close(
                        y.s.rage.points() - plain.s.rage.points(),
                        if proc { b.rage.points() } else { 0. },
                    );
                    close(r.lightning, b.chance * b.damage);
                    close(r.damage, physical + r.lightning);
                    close(r.final_lightning, r.lightning);
                    mass[if proc {
                        1 + usize::from(storm) + 2 * usize::from(power)
                    } else {
                        0
                    }] += q;
                    Ok(())
                })
                .unwrap();
                let (p, a, c) = (b.chance, b.avatar_chance, b.burst_chance);
                for (got, want) in mass.into_iter().zip([
                    1. - p,
                    p * (1. - a) * (1. - c),
                    p * a * (1. - c),
                    p * (1. - a) * c,
                    p * a * c,
                ]) {
                    close(got, want);
                }
            }
        }
    }

    #[test]
    fn empowered_bloodbath_and_cold_steel_share_one_critical_hit() {
        let h = thane(&[112281, 119139, 112271, 112270]);
        let v = h
            .variable
            .as_ref()
            .unwrap()
            .view(&h, Health::new(100_000).unwrap())
            .unwrap();
        for reck in [false, true] {
            let action = if reck {
                Action::Bloodbath
            } else {
                Action::Bloodthirst
            };
            let mut x = Point {
                reck: if reck { 200 * MS } else { 0 },
                cooldown: 8000 * MS,
                hands: [1000 * MS; 2],
                queued: Some(action),
                power_left: 500 * MS as u32,
                ..Default::default()
            };
            x.s.power.count = 2;
            let m = v.model(&x);
            let power = m.power.unwrap();
            let cold = m.cold.unwrap();
            let mean = m
                .effects(x.s, Some(action), None)
                .unwrap()
                .iter()
                .map(|e| e.probability * e.damage)
                .sum::<f64>();
            let mut crit = 0.;
            v.row(x, &mut None, |y, p, r| {
                assert_eq!(
                    (y.s.bt, y.s.power.count, y.power_left),
                    (0, 1, 400 * MS as u32)
                );
                close(r.damage, mean * m.physical * power.direct_multiplier);
                assert_eq!(r.lightning, 0.);
                assert_eq!(r.gushing_applications, f64::from(y.cold > 0));
                close(
                    y.s.rage.points(),
                    m.bt_gain.points()
                        + power.bonus_rage.points()
                        + cold.rage.points() * r.gushing_applications,
                );
                crit += p * r.gushing_applications;
                Ok(())
            })
            .unwrap();
            close(crit, m.strikes.bt_crit);
        }
    }

    #[test]
    fn expiry_precedes_a_tied_white_hit_and_removes_unspent_power() {
        let h = thane(&[]);
        let law = h.variable.as_ref().unwrap();
        let v = law.view(&h, Health::new(100_000).unwrap()).unwrap();
        for left in [100 * MS, 100 * MS + 1] {
            let mut x = Point {
                hands: [100 * MS, 600 * MS],
                power_left: 100 * MS as u32,
                ..Default::default()
            };
            x.s.power.count = 1;
            x.s.storm.0 = left as u32;
            x.s.bt = 2000 * MS;
            x.s.debt = 60_000 * MS;
            let white = law.white(&x, 0).damage * v.model(&x).physical;
            let mut mass = 0.;
            v.row(x, &mut None, |y, p, r| {
                close(r.damage, if left == 100 * MS { white } else { 1.2 * white });
                assert_eq!((y.power_left, y.s.power.count), (0, 0));
                mass += p;
                Ok(())
            })
            .unwrap();
            close(mass, 1.);
        }
    }
}
