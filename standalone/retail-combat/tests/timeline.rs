use retail_combat::*;
fn phase(duration: Ms, ids: &[Unit]) -> Phase {
    Phase {
        duration,
        enemies: ids.to_vec(),
        moving: false,
        in_melee: true,
    }
}
#[derive(Default)]
struct Cleave {
    ready: Ms,
}
impl Actor for Cleave {
    fn step<S: Sink>(
        &mut self,
        now: Ms,
        w: &Window<'_>,
        out: &mut Output<'_, S>,
    ) -> Result<Option<Ms>, Error> {
        if w.phase.moving || !w.phase.in_melee || w.phase.enemies.is_empty() {
            return Ok(None);
        }
        if now >= self.ready {
            for &target in &w.phase.enemies {
                let event = Event {
                    source: 1,
                    target,
                    spell: 2,
                    kind: Kind::Damage,
                    amount: 100.,
                };
                out.emit(event)?;
                out.emit(Event {
                    kind: Kind::Healing,
                    target: 1,
                    ..event
                })?;
            }
            self.ready = now + 1000;
        }
        Ok(Some(self.ready))
    }
}
#[test]
fn phases_keep_cooldown_and_include_downtime() {
    let mut movement = phase(400, &[3]);
    movement.moving = true;
    let e = Encounter::new(vec![
        phase(600, &[2]),
        phase(1100, &[2, 3]),
        phase(900, &[]),
        movement,
        phase(1000, &[4]),
    ])
    .unwrap();
    // 0: one target, 1000: two, 3000: one. End at 4000 is excluded.
    assert_eq!(e.dps(&mut Cleave::default()), Ok(100.));
}
#[test]
fn reject_invalid_scenarios() {
    assert!(matches!(Encounter::new(vec![]), Err(Error::Empty)));
    assert!(matches!(
        Encounter::new(vec![phase(1, &[2, 2])]),
        Err(Error::DuplicateTarget)
    ));
    for n in [0, Ms::MAX] {
        assert!(matches!(
            Encounter::new(vec![phase(n, &[]), phase(1, &[])]),
            Err(Error::Duration)
        ));
    }
}
#[test]
fn reject_stalled_clock_and_invalid_events() {
    struct Broken(Unit, f64);
    impl Actor for Broken {
        fn step<S: Sink>(
            &mut self,
            t: Ms,
            _: &Window<'_>,
            o: &mut Output<'_, S>,
        ) -> Result<Option<Ms>, Error> {
            o.emit(Event {
                source: 1,
                target: self.0,
                spell: 1,
                kind: Kind::Damage,
                amount: self.1,
            })?;
            Ok(Some(t))
        }
    }
    let e = Encounter::new(vec![phase(1000, &[2])]).unwrap();
    assert_eq!(e.dps(&mut Broken(2, 0.)), Err(Error::NonAdvancing));
    assert_eq!(e.dps(&mut Broken(3, 10.)), Err(Error::InvalidTarget));
    assert_eq!(e.dps(&mut Broken(2, f64::NAN)), Err(Error::InvalidAmount));
}

#[test]
fn continuous_boss_health_across_phases() {
    #[derive(Default)]
    struct Probe(Vec<f64>);
    impl Actor for Probe {
        fn step<S: Sink>(
            &mut self,
            now: Ms,
            w: &Window<'_>,
            _: &mut Output<'_, S>,
        ) -> Result<Option<Ms>, Error> {
            self.0.push(w.linear_boss_percent(now));
            Ok(None)
        }
    }
    let fight = Encounter::new(vec![
        phase(117000, &[1]),
        phase(27000, &[1]),
        phase(36000, &[1]),
    ])
    .unwrap();
    let mut probe = Probe::default();
    fight.dps(&mut probe).unwrap();
    assert_eq!(probe.0, [100., 35., 20.]);
}
