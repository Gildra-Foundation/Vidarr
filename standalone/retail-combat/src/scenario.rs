//! Read a phase schedule once, before evaluating any equipment candidates.
use crate::{Encounter, Error, Phase};

#[derive(Debug, PartialEq)]
pub enum ScheduleError {
    Line(usize),
    Encounter(Error),
}

/// Each row contains duration in ms, moving (0/1), in melee (0/1),
/// then zero or more enemy IDs in priority order. Blank lines are ignored.
pub fn parse(input: &str) -> Result<Encounter, ScheduleError> {
    let phases = input
        .lines()
        .enumerate()
        .filter(|(_, s)| !s.trim().is_empty())
        .map(|(i, s)| {
            let mut fields = s.split_whitespace();
            let bad = || ScheduleError::Line(i + 1);
            let flag = |value| match value {
                Some("0") => Ok(false),
                Some("1") => Ok(true),
                _ => Err(bad()),
            };
            let duration = fields.next().ok_or_else(bad)?.parse().map_err(|_| bad())?;
            let moving = flag(fields.next())?;
            let in_melee = flag(fields.next())?;
            let enemies = fields
                .map(|v| v.parse().map_err(|_| bad()))
                .collect::<Result<_, _>>()?;
            Ok(Phase {
                duration,
                moving,
                in_melee,
                enemies,
            })
        })
        .collect::<Result<Vec<_>, _>>()?;
    Encounter::new(phases).map_err(ScheduleError::Encounter)
}

#[test]
fn route_keeps_downtime_and_target_order() {
    let route = parse("10000 0 1 4 3\n2000 1 0\n9000 1 1 3 2 1").unwrap();
    assert_eq!(route.duration(), 21000);
    assert_eq!(route.phases[0].enemies, [4, 3]);
    assert!(route.phases[1].enemies.is_empty());
    assert!(route.phases[1].moving && !route.phases[1].in_melee);
    assert!(route.phases[2].moving && route.phases[2].in_melee);
    assert_eq!(route.phases[2].enemies, [3, 2, 1]);
}

#[test]
fn invalid_schedule_fails_before_combat() {
    for s in ["1 1", "2 2 0", "1 0 1 x", "-1 0 1"] {
        assert_eq!(parse(&format!("\n{s}")).err(), Some(ScheduleError::Line(2)));
    }
    for (s, error) in [
        ("", Error::Empty),
        ("0 1 0", Error::Duration),
        ("10 1 1 2 2", Error::DuplicateTarget),
    ] {
        assert_eq!(parse(s).err(), Some(ScheduleError::Encounter(error)));
    }
}
