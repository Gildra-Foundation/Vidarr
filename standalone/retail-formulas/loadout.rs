//! Retail loadout version 2. See player.cpp generate_tree_nodes and
//! parse_traits_hash. This is profile preparation, outside the fight loop.
use crate::{select_build, spec, talent, Error, Selected};

struct Bits {
    values: Vec<u8>,
    head: usize,
}
impl Bits {
    fn read(&mut self, n: usize) -> Result<u16, Error> {
        let mut v = 0;
        for i in 0..n {
            let b = self.values.get(self.head / 6).ok_or(Error::Entry)?;
            v |= u16::from((b >> (self.head % 6)) & 1) << i;
            self.head += 1;
        }
        Ok(v)
    }
}

pub struct Loadout {
    /// All serialized selections, including inactive hero nodes.
    pub allocated: Vec<(u32, u8)>,
    /// Only active talents with automatic grants, including the selector.
    pub active: Vec<Selected>,
    /// Signed number of surplus bits beyond the canonical last character.
    pub padding_delta: isize,
}

/// Decode the class, specialisation and hero selections. The tree hash
/// is opaque. Import only with matching build data. Omnium is separate.
/// The caller still has to check combat support and legal talent paths.
pub fn decode(id: u16, text: &str) -> Result<Loadout, Error> {
    parse(id, text, false)
}

/// For archived SimC inputs only. Allow extra zero digits or omitted
/// trailing unselected nodes. Never synthesize a missing rank or choice.
pub fn decode_simc(id: u16, text: &str) -> Result<Loadout, Error> {
    parse(id, text, true)
}

fn parse(id: u16, text: &str, legacy: bool) -> Result<Loadout, Error> {
    let class = spec(id).ok_or(Error::Spec)?;
    if text.len() * 6 > 152 + 12 * class.nodes.len() + 5 {
        return Err(Error::Entry);
    }
    let mut bits = Bits {
        head: 0,
        values: text
            .bytes()
            .map(|b| match b {
                b'A'..=b'Z' => Ok(b - b'A'),
                b'a'..=b'z' => Ok(b - b'a' + 26),
                b'0'..=b'9' => Ok(b - b'0' + 52),
                b'+' => Ok(62),
                b'/' => Ok(63),
                _ => Err(Error::Entry),
            })
            .collect::<Result<_, _>>()?,
    };
    if bits.read(8)? != 2 {
        return Err(Error::Entry);
    }
    if bits.read(16)? != id {
        return Err(Error::Spec);
    }
    bits.head += 128;
    let mut entries = Vec::new();
    let length = bits.values.len() * 6;
    if length < 152 + class.nodes.len() {
        return Err(Error::Entry);
    }
    for &node in class.nodes {
        if legacy && bits.head >= length {
            bits.head += 1;
            continue;
        }
        if bits.read(1)? == 0 {
            continue;
        }
        let first = talent(node[0]).ok_or(Error::Entry)?;
        let choice = first.choice;
        let tiered = first.tiered;
        let max = if tiered {
            node.iter().try_fold(0u8, |n, &i| {
                n.checked_add(talent(i).ok_or(Error::Entry)?.ranks)
                    .ok_or(Error::Rank)
            })?
        } else {
            first.ranks
        };
        let mut index = 0;
        let mut rank = 1;
        if bits.read(1)? != 0 {
            rank = max;
            if bits.read(1)? != 0 {
                rank = bits.read(6)? as u8;
                if rank == 0 || rank >= max || choice {
                    return Err(Error::Rank);
                }
            }
            if bits.read(1)? != 0 {
                if !choice {
                    return Err(Error::Choice);
                }
                index = bits.read(2)? as usize;
            }
        }
        if tiered {
            for &entry in node {
                let spent = rank.min(talent(entry).ok_or(Error::Entry)?.ranks);
                entries.push((entry, spent));
                rank -= spent;
                if rank == 0 {
                    break;
                }
            }
        } else {
            entries.push((*node.get(index).ok_or(Error::Choice)?, rank));
        }
    }
    let padding_delta = length as isize - (bits.head.div_ceil(6) * 6) as isize;
    if !legacy && padding_delta != 0 {
        return Err(Error::Entry);
    }
    while bits.head < length {
        if bits.read(1)? != 0 {
            return Err(Error::Entry);
        }
    }

    // player.cpp:11368 checks the active sub-tree even when the import
    // allocates nodes in both branches. Keep these out of select_build.
    let mut hero = None;
    for &(entry, _) in &entries {
        let t = talent(entry).ok_or(Error::Entry)?;
        if t.tree == 4 && hero.replace(t.hero).is_some() {
            return Err(Error::Hero);
        }
    }
    let mut active = Vec::new();
    for &(entry, rank) in &entries {
        let t = talent(entry).ok_or(Error::Entry)?;
        if t.tree != 3 || Some(t.hero) == hero {
            active.push((entry, rank));
        }
    }
    Ok(Loadout {
        active: select_build(id, &active)?,
        allocated: entries,
        padding_delta,
    })
}

/// Import just the talent fields of a single actor. Refuse overrides which
/// would otherwise silently change the selected build. Omnium belongs to
/// the expansion effect system and is never part of the talent bit stream.
pub fn from_profile(id: u16, profile: &str) -> Result<Loadout, Error> {
    parse_profile(id, profile, decode)
}

/// Inspect an archived SimC actor with legacy zero padding. Keep all override
/// checks and Omnium validation identical to the strict player importer.
pub fn from_simc_profile(id: u16, profile: &str) -> Result<Loadout, Error> {
    parse_profile(id, profile, decode_simc)
}

fn parse_profile(
    id: u16,
    profile: &str,
    decoder: fn(u16, &str) -> Result<Loadout, Error>,
) -> Result<Loadout, Error> {
    let mut encoded = None;
    let mut omnium = None;
    for line in profile.lines() {
        let line = line.split('#').next().unwrap().trim();
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        match key.trim() {
            "talents" if encoded.is_none() => encoded = Some(value.trim()),
            "omnium_talents" if omnium.is_none() => omnium = Some(value.trim()),
            key if key.trim_end_matches('+').ends_with("talents") => return Err(Error::Entry),
            _ => {}
        }
    }
    let mut build = decoder(id, encoded.ok_or(Error::Entry)?)?;
    if let Some(fields) = omnium.filter(|s| !s.is_empty()) {
        let mut extra = Vec::new();
        for field in fields.split('/') {
            let (entry, rank) = field.split_once(':').unwrap_or((field, "1"));
            let key = entry.parse::<u32>().map_err(|_| Error::Entry)?;
            if talent(key).ok_or(Error::Entry)?.tree != 6 {
                return Err(Error::Entry);
            }
            extra.push((key, rank.parse::<u8>().map_err(|_| Error::Rank)?));
        }
        build.active.extend(crate::select(id, &extra)?);
        build.allocated.extend(extra);
    }
    Ok(build)
}

/// Node-level gaps only. Talent interactions and scenario support require separate checks.
#[derive(Debug, PartialEq)]
pub struct Coverage {
    pub unsupported: Vec<u32>,
    pub missing: Vec<u32>,
}
