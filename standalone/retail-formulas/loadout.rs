//! Retail loadout version 2. See player.cpp generate_tree_nodes and
//! parse_traits_hash. This is profile preparation, outside the fight loop.
use crate::{select_build, spec, talent, Error, Selected, Spec};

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
    parse(header(id, text)?, false)
}

/// For archived SimC inputs only. Allow extra zero digits or omitted
/// trailing unselected nodes. Never synthesize a missing rank or choice.
pub fn decode_simc(id: u16, text: &str) -> Result<Loadout, Error> {
    parse(header(id, text)?, true)
}

#[derive(Debug, PartialEq)]
pub enum PinError {
    Reference(Error),
    Invalid(Error),
    TreeMismatch,
    /// The identifiers are absent and the candidate differs from the archived text.
    UnverifiedVariant,
}

/// Read the 16 bytes in serialization order from a canonical version 2
/// export. Validate the selections as well, so a truncated reference fails.
pub fn tree_hash(id: u16, text: &str) -> Result<[u8; 16], Error> {
    let source = header(id, text)?;
    let hash = source.hash;
    parse(source, false)?;
    Ok(hash)
}

/// Compare the tree identifier before interpreting any candidate nodes.
/// The caller supplies an independent, trusted export from the same data
/// revision. A zero identifier only permits the exact archived string.
/// This checks neither talent path legality nor combat support.
pub fn decode_pinned(id: u16, text: &str, reference: &str) -> Result<Loadout, PinError> {
    decode_bound(id, text, reference, None)
}

/// Bound each selected node to the legal maximum at the actor's level.
/// The boolean marks a grant and checks the serialized purchase flag.
/// Unbound archive reads intentionally retain the original table maximum.
pub(crate) type NodeLimit<'a> = &'a dyn Fn(u32, u8) -> Result<(u8, bool), Error>;

pub(crate) fn decode_bound(
    id: u16,
    text: &str,
    reference: &str,
    limit: Option<NodeLimit<'_>>,
) -> Result<Loadout, PinError> {
    if text == reference {
        return header(id, reference)
            .and_then(|h| parse_bound(h, false, limit))
            .map_err(PinError::Reference);
    }
    let expected = tree_hash(id, reference).map_err(PinError::Reference)?;
    let candidate = header(id, text).map_err(PinError::Invalid)?;
    if candidate.hash != expected {
        return Err(PinError::TreeMismatch);
    }
    if expected == [0; 16] {
        return Err(PinError::UnverifiedVariant);
    }
    parse_bound(candidate, false, limit).map_err(PinError::Invalid)
}

struct Header {
    class: &'static Spec,
    bits: Bits,
    hash: [u8; 16],
}

fn header(id: u16, text: &str) -> Result<Header, Error> {
    let class = spec(id).ok_or(Error::Spec)?;
    if text.len() > (152 + 12 * class.nodes.len() + 5) / 6 {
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
    if bits.values.len() * 6 < 152 + class.nodes.len() {
        return Err(Error::Entry);
    }
    let mut hash = [0; 16];
    for byte in &mut hash {
        *byte = bits.read(8)? as u8;
    }
    Ok(Header { class, bits, hash })
}

fn parse(source: Header, legacy: bool) -> Result<Loadout, Error> {
    parse_bound(source, legacy, None)
}

fn parse_bound(
    source: Header,
    legacy: bool,
    limit: Option<NodeLimit<'_>>,
) -> Result<Loadout, Error> {
    let Header {
        class, mut bits, ..
    } = source;
    let id = class.id;
    let mut entries = Vec::new();
    let length = bits.values.len() * 6;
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
        let paid = bits.read(1)? != 0;
        let max = if let Some(limit) = limit {
            let (allowed, free) = limit(first.node, max)?;
            if free == paid {
                return Err(Error::Entry);
            }
            if allowed == 0 || allowed > max {
                return Err(Error::Rank);
            }
            allowed
        } else {
            max
        };
        if paid {
            // FULL uses the current node maximum before splitting a tiered node.
            rank = max;
            if bits.read(1)? != 0 {
                rank = bits.read(6)? as u8;
                if rank == 0 || rank >= max || choice {
                    return Err(Error::Rank);
                }
            }
            let has_choice = bits.read(1)? != 0;
            if limit.is_some() && has_choice != choice {
                return Err(Error::Choice);
            }
            if has_choice {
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
        let extra = omnium_entries(fields)?;
        build.active.extend(crate::select(id, &extra)?);
        build.allocated.extend(extra);
    }
    Ok(build)
}

pub(crate) fn omnium_entries(fields: &str) -> Result<Vec<(u32, u8)>, Error> {
    let mut extra = Vec::new();
    for field in fields.split('/') {
        let (entry, rank) = field.split_once(':').unwrap_or((field, "1"));
        let key = entry.parse::<u32>().map_err(|_| Error::Entry)?;
        if talent(key).ok_or(Error::Entry)?.tree != 6 {
            return Err(Error::Entry);
        }
        extra.push((key, rank.parse::<u8>().map_err(|_| Error::Rank)?));
    }
    Ok(extra)
}

/// Node-level gaps only. Talent interactions and scenario support require separate checks.
#[derive(Debug, PartialEq)]
pub struct Coverage {
    pub unsupported: Vec<u32>,
    pub missing: Vec<u32>,
}

#[cfg(test)]
mod tests {
    use super::*;

    fn elkardia() -> &'static str {
        include_str!("../fury-poc/hero.simc")
            .lines()
            .find_map(|line| line.strip_prefix("talents="))
            .unwrap()
    }

    #[test]
    fn pin_checks_every_tree_bit_and_leaves_selections_intact() {
        let reference = elkardia();
        let original = decode(72, reference).unwrap().allocated;
        let hash = 0xdd6771e122ec5b9d70cfc8d1d20ec592u128;
        assert_eq!(tree_hash(72, reference), Ok(hash.to_le_bytes()));
        let alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
        for bit in 0..128 {
            let mut export = reference.as_bytes().to_vec();
            let digit = &mut export[4 + bit / 6];
            let index = alphabet.iter().position(|b| b == digit).unwrap();
            *digit = alphabet[index ^ (1 << (bit % 6))];
            let changed = std::str::from_utf8(&export).unwrap();
            assert_eq!(
                tree_hash(72, changed),
                Ok((hash ^ (1 << bit)).to_le_bytes())
            );
            assert_eq!(decode(72, changed).unwrap().allocated, original);
            assert_eq!(
                decode_pinned(72, changed, reference).err(),
                Some(PinError::TreeMismatch)
            );
        }
    }

    #[test]
    fn zero_pin_is_not_a_wildcard() {
        let valid = elkardia();
        let zero = format!("{}{}{}", &valid[..4], "A".repeat(22), &valid[26..]);
        assert_eq!(tree_hash(72, &zero), Ok([0; 16]));
        assert!(decode_pinned(72, &zero, &zero).is_ok());
        assert_eq!(
            decode_pinned(72, &format!("{zero}A"), &zero).err(),
            Some(PinError::UnverifiedVariant)
        );
    }

    #[test]
    fn pin_requires_canonical_exports_on_both_sides() {
        let valid = elkardia();
        assert_eq!(decode_pinned(72, valid, valid).unwrap().padding_delta, 0);
        let invalid = format!("{valid}A");
        assert!(decode_simc(72, &invalid).is_ok());
        assert_eq!(tree_hash(72, &invalid), Err(Error::Entry));
        assert_eq!(
            decode_pinned(72, &invalid, valid).err(),
            Some(PinError::Invalid(Error::Entry))
        );
        for candidate in [valid, &invalid] {
            assert_eq!(
                decode_pinned(72, candidate, &invalid).err(),
                Some(PinError::Reference(Error::Entry))
            );
        }
        assert_eq!(
            decode_pinned(71, valid, valid).err(),
            Some(PinError::Reference(Error::Spec))
        );
    }
}
