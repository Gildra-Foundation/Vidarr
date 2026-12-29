//! Import one realm from a pinned, historical auction archive.
//! No filtering, bonus sorting or gear assumptions belong at this boundary.
use flate2::read::MultiGzDecoder;
use serde::{Deserialize, Deserializer, Serialize};
use sha2::{Digest, Sha256};
use std::{collections::HashSet, fs::File, io::Read, path::Path};

// Maximum observed sizes in the pinned captures are 1,468 B, 1,036,547 B
// and 11,299,741 B. Both gzip input and output are untrusted until the
// decoded digest matches the authenticated manifest.
const MANIFEST_LIMIT: u64 = 4 << 10;
const PACKED_LIMIT: u64 = 2 << 20;
const DATA_LIMIT: u64 = 12 << 20;

#[derive(Debug, Clone, PartialEq, Eq, Hash, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Modifier {
    #[serde(rename = "type")]
    pub kind: i32,
    pub value: i32,
}

#[derive(Debug, Default, Clone, PartialEq, Eq, Hash, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Item {
    pub id: i32,
    #[serde(default)]
    pub context: i32,
    #[serde(default)]
    pub bonus_lists: Vec<i32>,
    #[serde(default)]
    pub modifiers: Vec<Modifier>,
    pub pet_species_id: Option<u32>,
    pub pet_breed_id: Option<u32>,
    pub pet_level: Option<u32>,
    pub pet_quality_id: Option<u32>,
}

impl Item {
    pub fn is_pet(&self) -> bool {
        self.pet_species_id.is_some()
    }
}

// A missing buyout is bid-only. An explicit null is a schema error.
fn price<'de, D: Deserializer<'de>>(d: D) -> Result<Option<u64>, D::Error> {
    u64::deserialize(d).map(Some)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum TimeLeft {
    Short,
    Medium,
    Long,
    VeryLong,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Auction {
    pub id: u64,
    pub item: Item,
    #[serde(default, deserialize_with = "price")]
    pub buyout: Option<u64>,
    #[serde(default, deserialize_with = "price")]
    pub bid: Option<u64>,
    pub quantity: u32,
    pub time_left: TimeLeft,
}

impl Auction {
    fn valid(&self) -> bool {
        let i = &self.item;
        self.id > 0
            && self.quantity > 0
            && i.id > 0
            && i.context >= 0
            && self.buyout != Some(0)
            && self.bid != Some(0)
            && (self.buyout.is_some() || self.bid.is_some())
            && i.bonus_lists.iter().all(|n| (1..=1_000_000).contains(n))
            && i.modifiers.iter().all(|m| m.kind > 0 && m.value >= 0)
            && i.pet_species_id != Some(0)
            && (i.is_pet()
                || (i.pet_breed_id.is_none()
                    && i.pet_level.is_none()
                    && i.pet_quality_id.is_none()))
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Archive {
    auctions: Vec<Auction>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Manifest {
    version: u8,
    region: String,
    files: Vec<Source>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields, rename_all = "camelCase")]
struct Source {
    #[serde(deserialize_with = "Option::deserialize")]
    id: Option<u32>,
    rows: usize,
    sha256: String,
    source_updated_at: String,
    captured_at: String,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Receipt {
    pub region: String,
    /// Catalog joins use non-commodity realm digests in manifest order.
    pub sources: Vec<String>,
    pub digest: String,
    pub rows: usize,
}

fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

/// Probe one byte beyond the limit without growing the destination for it.
/// Reserve in powers of two even on short reads. The largest request for
/// an unverified realm is 16 MiB, and small realms keep their smaller caps.
pub(crate) fn bounded(reader: impl Read, limit: u64) -> Result<Vec<u8>, String> {
    let mut source = reader.take(limit + 1);
    let mut chunk = [0; 8192];
    let mut bytes = Vec::new();
    loop {
        let n = match source.read(&mut chunk) {
            Ok(0) => return Ok(bytes),
            Ok(n) => n,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e.to_string()),
        };
        let end = bytes.len() + n;
        if end as u64 > limit {
            return Err(format!("archive exceeds {limit} bytes"));
        }
        if end > bytes.capacity() {
            bytes.reserve_exact(end.next_power_of_two() - bytes.len());
        }
        bytes.extend_from_slice(&chunk[..n]);
    }
}

fn receipt(raw: &[u8], realm: u32, trusted: &str) -> Result<Receipt, String> {
    if sha256(raw) != trusted {
        return Err("manifest digest mismatch".into());
    }
    let manifest: Manifest = serde_json::from_slice(raw).map_err(|e| format!("manifest: {e}"))?;
    if manifest.version != 1
        || !matches!(manifest.region.as_str(), "eu" | "us")
        || manifest.files.is_empty()
    {
        return Err("unsupported snapshot manifest".into());
    }
    let mut ids = HashSet::new();
    let mut sources = Vec::new();
    let mut selected = None;
    for (index, file) in manifest.files.iter().enumerate() {
        if (index == 0) != file.id.is_none()
            || file.id == Some(0)
            || !ids.insert(file.id)
            || file.source_updated_at.is_empty()
            || file.source_updated_at != manifest.files[0].source_updated_at
            || file.captured_at.is_empty()
            || file.sha256.len() != 64
            || !file.sha256.bytes().all(|b| b.is_ascii_hexdigit())
        {
            return Err(format!("invalid manifest source {index}"));
        }
        if let Some(id) = file.id {
            sources.push(file.sha256.clone());
            if id == realm {
                selected = Some(file)
            }
        }
    }
    let source = selected.ok_or_else(|| format!("missing realm {realm}"))?;
    Ok(Receipt {
        region: manifest.region,
        sources,
        digest: source.sha256.clone(),
        rows: source.rows,
    })
}

/// The trust anchor is the SHA-256 of manifest.json, supplied independently
/// of the directory. All rows, including pets and bids, are validated before
/// the first callback. No callback can see a partially verified snapshot.
pub fn read(
    dir: &Path,
    realm: u32,
    trusted_manifest: &str,
    mut visit: impl FnMut(Auction),
) -> Result<Receipt, String> {
    let open = |name: &str| File::open(dir.join(name)).map_err(|e| format!("{name}: {e}"));
    let manifest = bounded(open("manifest.json")?, MANIFEST_LIMIT)?;
    let info = receipt(&manifest, realm, trusted_manifest)?;
    let mut packed = open(&format!("{realm}.json.gz"))?.take(PACKED_LIMIT + 1);
    let decoded = bounded(MultiGzDecoder::new(&mut packed), DATA_LIMIT);
    if packed.limit() == 0 {
        return Err(format!("compressed archive exceeds {PACKED_LIMIT} bytes"));
    }
    let bytes = decoded?;
    if sha256(&bytes) != info.digest {
        return Err(format!("realm {realm}: digest mismatch"));
    }
    let Archive { auctions } =
        serde_json::from_slice(&bytes).map_err(|e| format!("realm {realm}: {e}"))?;
    drop(bytes);
    if auctions.len() != info.rows {
        return Err(format!(
            "realm {realm}: expected {} rows, found {}",
            info.rows,
            auctions.len()
        ));
    }
    let mut seen = HashSet::with_capacity(info.rows);
    for row in &auctions {
        if !row.valid() || !seen.insert(row.id) {
            return Err(format!(
                "realm {realm}: invalid or duplicate auction {}",
                row.id
            ));
        }
    }
    drop(seen);
    for auction in auctions {
        visit(auction);
    }
    Ok(info)
}

#[cfg(test)]
mod tests {
    use super::*;
    use flate2::{write::GzEncoder, Compression};
    use serde_json::json;
    use std::{fs, io::Write};

    #[test]
    fn replay_every_pinned_realm_without_filtering() {
        let fixtures = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../apps/web/tests/auction/completion/fixtures");
        let regions: [(&str, &str, &[u32]); 5] = [
            (
                "eu-20261224",
                "3956973487da2adc0824c07e9d86160951614f4795c0cb159cda02d519678734",
                &[1925, 1403],
            ),
            (
                "eu-20261225-0022",
                "be8d3d38ced9deaac8994b45d3e7e19f4dd2fe2eff6b92195687ee5e72f06e02",
                &[1925, 1403],
            ),
            (
                "eu-20261225-0622",
                "55e8ec002a74794a55c772b470333421562e7b1c3af7f3c05ef1c061829e77bd",
                &[1925, 1403],
            ),
            (
                "us-20261225",
                "74235023e2cc814e344e4b57e0a0e1d96e713367a1310c625f7296c4f1e5bcc1",
                &[127, 3693, 1151],
            ),
            (
                "us-20261225-0018",
                "5d4ddd72a0e4130a174577c787c5d34bb325059be644cb76bc7c7102f95959dd",
                &[127, 3693, 1151, 11, 3676],
            ),
        ];
        let (mut total, mut pets) = (0, 0);
        for (dir, hash, realms) in regions {
            for (index, &realm) in realms.iter().enumerate() {
                let (mut rows, mut animals) = (0, 0);
                let proof = read(&fixtures.join(dir), realm, hash, |row| {
                    rows += 1;
                    animals += usize::from(row.item.is_pet());
                })
                .unwrap();
                assert_eq!(proof.rows, rows);
                assert_eq!(proof.sources.len(), realms.len());
                assert_eq!(proof.sources[index], proof.digest);
                assert!(dir.starts_with(&proof.region));
                println!("{dir} {realm} {rows} {animals} {}", proof.digest);
                total += rows;
                pets += animals;
            }
        }
        assert_eq!((total, pets), (428_022, 47_851));
    }

    fn envelope(bytes: &[u8], rows: usize) -> serde_json::Value {
        let realm = json!({"id":7,"sha256":sha256(bytes),"rows":rows,"sourceUpdatedAt":"2026-12-25T01:02:03Z","capturedAt":"2026-12-25T01:02:04Z"});
        let mut shared = realm.clone();
        shared["id"] = json!(null);
        shared["sha256"] = json!(sha256(b"shared"));
        json!({"version":1,"region":"eu","files":[shared,realm]})
    }

    #[test]
    fn reject_invalid_manifest_and_size_overrun() {
        let bytes = b"{}";
        let original = envelope(bytes, 0);
        let raw = serde_json::to_vec(&original).unwrap();
        assert!(receipt(&raw, 7, &sha256(b"other")).is_err());
        assert!(receipt(&raw, 8, &sha256(&raw)).is_err());
        for (k, v) in [
            ("id", json!(7)),
            ("sourceUpdatedAt", json!("later")),
            ("sha256", json!("")),
        ] {
            let mut changed = original.clone();
            changed["files"][0][k] = v;
            let source = serde_json::to_vec(&changed).unwrap();
            assert!(receipt(&source, 7, &sha256(&source)).is_err());
        }
        let mut dup = original.clone();
        dup["files"]
            .as_array_mut()
            .unwrap()
            .push(original["files"][1].clone());
        let data = serde_json::to_vec(&dup).unwrap();
        assert!(receipt(&data, 7, &sha256(&data)).is_err());
        assert_eq!(bounded(&bytes[..], 2).unwrap(), bytes);
        assert!(bounded(&bytes[..], 1).is_err());
        check_short_reads();
        check_archive_limits();
    }

    fn check_short_reads() {
        struct Fragments {
            left: usize,
            interrupted: bool,
        }
        impl Read for Fragments {
            fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
                if !self.interrupted {
                    self.interrupted = true;
                    return Err(std::io::ErrorKind::Interrupted.into());
                }
                let n = self.left.min(self.left % 211 + 1).min(buf.len());
                self.left -= n;
                buf[..n].fill(42);
                Ok(n)
            }
        }
        for i in 0..128 {
            let limit = (i * 499) % 32_768;
            for extra in [0, 1, 983] {
                let mut src = Fragments {
                    left: limit + extra,
                    interrupted: false,
                };
                let result = bounded(&mut src, limit as u64);
                if extra == 0 {
                    let bytes = result.unwrap();
                    assert_eq!(bytes, vec![42; limit]);
                    assert!(bytes.capacity() <= limit.next_power_of_two());
                } else {
                    assert!(result.is_err());
                    assert_eq!(src.left, extra - 1);
                }
            }
        }
    }

    fn check_archive_limits() {
        let tmp = std::env::temp_dir().join(format!("vidarr-limits-{}", std::process::id()));
        fs::create_dir(&tmp).unwrap();
        let body = br#"{"auctions":[]}"#;
        let manifest = serde_json::to_vec(&envelope(body, 0)).unwrap();
        let digest = sha256(&manifest);
        let reject = || read(&tmp, 7, &digest, |_| panic!("unexpected lot")).unwrap_err();
        fs::write(tmp.join("manifest.json"), [0; 4097]).unwrap();
        assert_eq!(reject(), "archive exceeds 4096 bytes");
        fs::write(tmp.join("manifest.json"), manifest).unwrap();

        // A valid first member must not hide a second one past either cap.
        for (size, compression, error) in [
            (
                2 << 20,
                Compression::none(),
                "compressed archive exceeds 2097152 bytes",
            ),
            (
                12 << 20,
                Compression::fast(),
                "archive exceeds 12582912 bytes",
            ),
        ] {
            let mut out = GzEncoder::new(gzip(body), compression);
            std::io::copy(&mut std::io::repeat(b' ').take(size), &mut out).unwrap();
            fs::write(tmp.join("7.json.gz"), out.finish().unwrap()).unwrap();
            assert_eq!(reject(), error);
        }
        fs::remove_dir_all(&tmp).unwrap();
    }

    fn gzip(bytes: &[u8]) -> Vec<u8> {
        let mut out = GzEncoder::new(Vec::new(), Compression::fast());
        out.write_all(bytes).unwrap();
        out.finish().unwrap()
    }

    #[test]
    fn generated_late_failures_publish_nothing_and_preserve_bonus_order() {
        let tmp = std::env::temp_dir().join(format!("vidarr-archive-{}", std::process::id()));
        fs::create_dir(&tmp).unwrap();
        let load = |data: &[u8], manifest: &serde_json::Value| {
            let raw = serde_json::to_vec(manifest).unwrap();
            fs::write(tmp.join("manifest.json"), &raw).unwrap();
            fs::write(tmp.join("7.json.gz"), data).unwrap();
            let mut output = Vec::new();
            let result = read(&tmp, 7, &sha256(&raw), |lot| output.push(lot));
            if result.is_err() {
                assert!(output.is_empty());
            }
            result.map(|_| output)
        };
        let mut state = 0x5192_0bb7u32;
        for n in 1..=64 {
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let qty = state | 1;
            let mut rows: Vec<_> = (1..=n)
                .map(|id| json!({"id":id,"item":{"id":8},"bid":1,"quantity":1,"time_left":"SHORT"}))
                .collect();
            rows.push(json!({"id":u64::MAX,"item":{"id":15,"bonus_lists":[9,3,9],"modifiers":[{"type":28,"value":7},{"type":9,"value":81}]},"buyout":u64::MAX,"quantity":qty,"time_left":"LONG"}));
            let original = serde_json::to_vec(&json!({"auctions":rows})).unwrap();
            let raw = gzip(&original);
            let manifest = envelope(&original, n + 1);
            let got = load(&raw, &manifest).unwrap();
            assert_eq!(got.len(), n + 1);
            assert!(got[..n]
                .iter()
                .all(|r| r.buyout.is_none() && r.bid == Some(1)));
            let last = &got[n];
            assert_eq!(
                (last.id, last.buyout, last.quantity),
                (u64::MAX, Some(u64::MAX), qty)
            );
            assert_eq!(last.item.bonus_lists, [9, 3, 9]);
            assert_eq!(
                last.item
                    .modifiers
                    .iter()
                    .map(|m| (m.kind, m.value))
                    .collect::<Vec<_>>(),
                [(28, 7), (9, 81)]
            );
            if n == 1 {
                assert!(load(&raw, &envelope(b"wrong", 2)).is_err());
                assert!(load(&raw, &envelope(&original, 1)).is_err());
                assert!(load(&raw, &envelope(&original, 3)).is_err());
                assert!(load(&raw[..raw.len() - 1], &manifest).is_err());
            }
            match n % 8 {
                0 => rows[n]["id"] = json!(1),
                1 => rows[n]["quantity"] = json!(0),
                2 => rows[n]["buyout"] = json!(0),
                3 => rows[n]["item"]["id"] = json!(0),
                4 => rows[n]["item"]["bonus_lists"] = json!([0]),
                5 => rows[n]["item"]["modifiers"][0]["value"] = json!(-1),
                6 => rows[n]["item"]["unknown"] = json!(true),
                _ => rows[n]["buyout"] = json!(null),
            }
            let bad = serde_json::to_vec(&json!({"auctions":rows})).unwrap();
            assert!(load(&gzip(&bad), &envelope(&bad, n + 1)).is_err());
        }
        fs::remove_dir_all(&tmp).unwrap();
    }
}
