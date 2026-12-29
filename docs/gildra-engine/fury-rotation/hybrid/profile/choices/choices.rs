//! Generate three controlled substitutions in the original Elkardia export.
use retail_formulas::{fury::Fury, loadout::decode_pinned, talent};
use std::{fs, path::PathBuf};

fn main() {
    let output = PathBuf::from(std::env::args_os().nth(1).unwrap());
    let source = fs::read_to_string("../fury-poc/hero.simc").unwrap();
    let reference = source
        .lines()
        .find_map(|s| s.strip_prefix("talents="))
        .unwrap();
    let original = decode_pinned(72, reference, reference).unwrap();
    for mask in 1..=3 {
        let mut bytes = reference.as_bytes().to_vec();
        let mut expected = original.allocated.clone();
        for (flag, offset, old, new, from, to) in [
            (1, 55, b'2', b'W', 119112, 112267),
            (2, 70, b'N', b'F', 118834, 117389),
        ] {
            if mask & flag == 0 {
                continue;
            }
            let a = talent(from).unwrap();
            let b = talent(to).unwrap();
            assert!(a.choice && b.choice && a.node == b.node && a.hero == b.hero);
            assert_eq!(bytes[offset], old);
            bytes[offset] = new;
            *expected.iter_mut().find(|r| **r == (from, 1)).unwrap() = (to, 1);
        }
        let text = String::from_utf8(bytes).unwrap();
        let changed = decode_pinned(72, &text, reference).unwrap();
        assert_eq!(changed.allocated, expected);
        let entries = changed
            .active
            .iter()
            .filter(|s| matches!(s.talent().tree, 1..=3))
            .map(|s| (s.talent().entry, s.rank()))
            .collect::<Vec<_>>();
        assert_eq!(entries.len(), 70);
        assert!(entries.contains(&(117400, 1)));
        assert_eq!(entries.contains(&(112267, 1)), mask & 1 != 0);
        assert_eq!(entries.contains(&(117389, 1)), mask & 2 != 0);
        Fury::at_level(&entries, 81)
            .unwrap()
            .check_variable_thane_talents()
            .unwrap();
        fs::write(
            output.join(format!("build{mask}.simc")),
            source.replacen(reference, &text, 1),
        )
        .unwrap();
    }
}
