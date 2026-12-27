//! M104. Trinket 1245050 uses the same 1252457 trigger and raid table as
//! embellishment 1245054, with a different item budget. Never combine both.
use crate::{enchants::Hunt, Error};
mod uptime;

#[derive(Clone, Copy, PartialEq, Eq, Hash)]
pub struct Deck(Hunt);

impl Deck {
    pub fn checked(item: u32, level: u32, bonuses: &[u32], mode: Hunt) -> Result<Self, Error> {
        match (item, level, bonuses) {
            (245829, 220, [13669]) => Ok(Self(mode)),
            _ => Err(Error::Entry),
        }
    }

    pub(crate) fn mode(self) -> Hunt {
        self.0
    }
}

// M70 dbc/generated, level 220. Class -7, effect 1245921.
// The creature type is fixed per trial, not rolled on each refresh.
pub(crate) const RATING: f64 =
    (123.95352936_f32 as f64 * 1.243891307 * 0.909298 + 0.001) as u32 as f64;

#[test]
fn one_verified_level_and_shared_trigger() {
    assert_eq!(RATING, 140.);
    assert_eq!(crate::HUNT.trigger, 1252457);
    assert_eq!(crate::HUNT.mastery_share, 5. / 8.);
    assert_eq!((crate::HUNT.duration, crate::HUNT.rate), (15000, 4.));
    assert_ne!(RATING, crate::HUNT.rating);
    for (id, level, bonus) in [
        (245829, 24, &[][..]),
        (245829, 220, &[13669, 1]),
        (245855, 220, &[13669]),
    ] {
        assert!(Deck::checked(id, level, bonus, Hunt::Raid).is_err());
    }
    assert!(Deck::checked(245829, 220, &[13669], Hunt::Raid).is_ok());
}
