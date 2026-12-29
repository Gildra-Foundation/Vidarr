//! Run one bounded batch from immutable raw inputs. A batch is complete
//! only when complete.json exists. Partial results aid failure diagnosis.
use retail_formulas::{
    fury::{
        plate::{self, Market},
        priority::Branch,
        profile::{Control, StaticProfile},
        rotation::hybrid::{Comparison, GearRow, SlayerTiming},
    },
    selection::requests,
};
use retail_market::{catalog::Catalog, dbc, intake, levels, prepared::Prepared, reservations};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    env,
    fs::{self, File},
    io::{BufWriter, Error, Read, Result, Write},
    path::Path,
    sync::OnceLock,
    time::Instant,
};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Mode {
    Audit,
    Plate,
    Control,
}

struct Job<'a> {
    snapshot: &'a str,
    realm: u32,
    budget: u64,
}

fn number<T: std::str::FromStr>(input: &str) -> Result<T> {
    input
        .parse()
        .map_err(|_| Error::other(format!("invalid number {input}")))
}
impl Job<'_> {
    fn parse(input: &str) -> Result<Job<'_>> {
        let mut parts = input.split('/');
        let snapshot = parts.next().unwrap();
        let realm = number(parts.next().unwrap_or(""))?;
        let budget = number(parts.next().unwrap_or(""))?;
        if parts.next().is_some() || realm == 0 || budget > intake::MAX_COPPER {
            return Err(Error::other(
                "expected capture/realm/copper within static coverage",
            ));
        }
        Ok(Job {
            snapshot,
            realm,
            budget,
        })
    }
}

fn save(dir: &Path, name: &str, data: &Value) -> Result<()> {
    let path = dir.join(name);
    let temp = path.with_extension("tmp");
    let mut f = BufWriter::new(File::create_new(&temp)?);
    serde_json::to_writer(&mut f, data)?;
    writeln!(f)?;
    f.flush()?;
    fs::rename(temp, path)
}

fn details(m: &Market<'_>, rows: &[GearRow], seed: u64, groups: usize) -> Value {
    let ranking = rows
        .iter()
        .map(|row| {
            let r = row.standing;
            let c = m.cart(r.index);
            let pair = row.against_pick.map(|(i, g)| {
                json!({
                    "index":m.id(i),"gap_pct":g.percent,"se_pp":g.standard_error_pp
                })
            });
            json!({"index":m.id(r.index),"lots":c.lots,"price":c.price,"dps":row.score.dps,
            "se":row.score.standard_error,"gain_pct":r.gain_pct,"se_pp":r.standard_error_pp,
            "contender":r.contender,"vs_pick":pair})
        })
        .collect::<Vec<_>>();
    json!({"seed":seed,"groups":groups,"ranking":ranking})
}

struct Actor {
    actor: StaticProfile,
    profile_sha256: String,
}
impl Actor {
    fn load(path: &str) -> Result<Self> {
        const MAX: u64 = 64 * 1024;
        let mut profile = String::new();
        File::open(path)?
            .take(MAX + 1)
            .read_to_string(&mut profile)?;
        if profile.len() as u64 > MAX {
            return Err(Error::other("profile exceeds 64 KiB"));
        }
        let actor = Control::Elkardia.load_static(&profile).map_err(debug)?;
        if !actor.excluded_omnium().is_empty() || actor.branch() != Branch::Thane {
            return Err(Error::other("requires Mountain Thane without Omnium"));
        }
        Ok(Self {
            profile_sha256: format!("{:x}", Sha256::digest(profile.as_bytes())),
            actor,
        })
    }
}

type MarketKey<'a> = (&'a str, u32, u64);
struct Shared<'a> {
    db: dbc::Tables,
    levels: levels::Levels,
    markets: HashMap<MarketKey<'a>, OnceLock<std::result::Result<Prepared, String>>>,
    mode: Mode,
    seed: u64,
    groups: usize,
}

impl Shared<'_> {
    fn traced(&self, job: &Job<'_>, catalog: &Catalog, path: &Path) -> Result<intake::Intake> {
        let mut writer = BufWriter::new(File::create_new(path.join("lots.jsonl"))?);
        let mut status = Ok(());
        let input = intake::collect(
            catalog,
            job.realm,
            job.budget,
            &self.db,
            &self.levels,
            |a, mask, why, plain| {
                if status.is_ok() {
                    status = serde_json::to_writer(
                        &mut writer,
                        &(a.id, a.item.id, a.buyout, a.quantity, mask, why, plain),
                    )
                    .map_err(Error::other)
                    .and_then(|_| writeln!(writer));
                }
            },
        )
        .map_err(Error::other)?;
        status?;
        writer.flush()?;
        Ok(input)
    }

    fn run(
        &self,
        job: &Job<'_>,
        catalog: &Catalog,
        input: &Actor,
        workers: usize,
        path: &Path,
    ) -> Result<Value> {
        fs::create_dir(path)?;
        let actor = &input.actor;
        let (offers, sums) = reservations::bounds(job.snapshot, job.realm).map_err(Error::other)?;
        let check_offers = |audit: &intake::Audit| {
            if audit.ordinary[0] + audit.ordinary[3] > offers {
                return Err("more offers than reserved".to_string());
            }
            Ok(())
        };
        let traced;
        let (receipt, audit, m) = if self.mode == Mode::Audit {
            traced = self.traced(job, catalog, path)?;
            check_offers(&traced.audit).map_err(Error::other)?;
            let m = plate::streamed(actor, traced.slots, job.budget, workers);
            (&traced.receipt, traced.audit, m)
        } else {
            // Share only the immutable offers. Build-specific totals, predictions
            // and paired samples are private to each request.
            let market = self.markets[&(job.snapshot, job.realm, job.budget)]
                .get_or_init(|| {
                    let market =
                        Prepared::load(catalog, job.realm, job.budget, &self.db, &self.levels)?;
                    check_offers(&market.audit())?;
                    Ok(market)
                })
                .as_ref()
                .map_err(|e| Error::other(e.clone()))?;
            let m = if self.mode == Mode::Control {
                market.exhaustive(actor, workers)
            } else {
                market.streamed(actor, workers)
            };
            (market.receipt(), market.audit(), m)
        };
        let m = m.map_err(debug)?;
        if m.unique > sums {
            return Err(Error::other("market exceeds reserved dimensions"));
        }
        save(
            path,
            "audit.json",
            &json!({
                "scope":"elkardia_plain_head_chest","complete_market":false,
                "snapshot":job.snapshot,"realm":job.realm,"region":receipt.region,"budget":job.budget,
                "digest":receipt.digest,"rows":receipt.rows,"slot_names":intake::SLOT_NAMES,"audit":audit,
                "profile_sha256":input.profile_sha256
            }),
        )?;
        let screen = m.screen().map_err(debug)?;
        let predictions = screen
            .predictions()
            .map(|(i, priority)| {
                let cart = m.cart(i);
                json!({"index":m.id(i),"lots":cart.lots,"price":cart.price,"priority":priority})
            })
            .collect::<Vec<_>>();
        let config = Comparison {
            branch: actor.branch(),
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed: self.seed,
            groups: self.groups,
            workers,
            batch_size: 32,
        };
        save(
            path,
            "frozen.json",
            &json!({
                "feasible":m.feasible,"unique":m.unique,"predictions":predictions,
                "seed":self.seed,"groups":self.groups,"duration_us":config.duration_us,
                "width_se":2,"batch_size":config.batch_size
            }),
        )?;
        if self.mode == Mode::Audit {
            return Ok(json!({"stage":"frozen"}));
        }
        if self.mode == Mode::Control {
            // Diagnostics only. Never feed an exhaustive winner into the shortlist.
            let rows = config.rank(&m.candidates(), 2.).map_err(debug)?;
            save(
                path,
                "control.json",
                &details(&m, &rows, self.seed, self.groups),
            )?;
            return Ok(json!({"stage":"control"}));
        }
        let mut check = screen.verify_paired(config, 2.).map_err(debug)?;
        save(
            path,
            "checked.json",
            &details(&m, check.ranking(), check.seed(), check.groups()),
        )?;
        let refined = check.unresolved();
        if refined {
            check = check
                .confirm(
                    self.groups
                        .checked_mul(4)
                        .ok_or_else(|| Error::other("too many groups"))?,
                )
                .map_err(debug)?;
            save(
                path,
                "refined.json",
                &details(&m, check.ranking(), check.seed(), check.groups()),
            )?;
        }
        let leader = check.ranking()[0].standing.index;
        Ok(
            json!({"stage":if refined {"refined"} else {"checked"},"unresolved":check.unresolved(),
            "leader":m.id(leader),"no_purchase":leader==0}),
        )
    }
}

fn debug(err: impl std::fmt::Debug) -> Error {
    Error::other(format!("{err:?}"))
}

fn main() -> Result<()> {
    let args: Vec<_> = env::args().skip(1).collect();
    let [mode, data, fixtures, profile, workers, resident, seed, groups, out, jobs @ ..] =
        args.as_slice()
    else {
        return Err(Error::other("audit|plate|control DATA FIXTURES PROFILE WORKERS RESIDENT SEED GROUPS OUT [--memory-mib N] [--also PROFILE]... SNAPSHOT/REALM/COPPER ..."));
    };
    let mode = match mode.as_str() {
        "audit" => Mode::Audit,
        "plate" => Mode::Plate,
        "control" => Mode::Control,
        _ => return Err(Error::other("unsupported scope")),
    };
    let workers = number(workers)?;
    let resident = number(resident)?;
    let seed = number(seed)?;
    let groups = number(groups)?;
    // Reserve all disjoint sample blocks before starting a possibly long
    // request. Plate confirmation can consume four more groups per group.
    let max_groups = u32::MAX as usize / if mode == Mode::Plate { 5 } else { 1 };
    if jobs.is_empty() || workers == 0 || resident == 0 || groups < 2 || groups > max_groups {
        return Err(Error::other(
            "invalid jobs, workers, resident limit or groups",
        ));
    }
    let mut profiles = vec![profile];
    let mut mib = None;
    let mut pending = jobs;
    while pending.first().is_some_and(|s| s.starts_with("--")) {
        let [flag, value, rest @ ..] = pending else {
            return Err(Error::other("missing option value"));
        };
        match flag.as_str() {
            "--also" => profiles.push(value),
            "--memory-mib" if mib.is_none() => mib = Some(number::<usize>(value)?),
            _ => return Err(Error::other("unknown or repeated option")),
        }
        pending = rest;
    }
    let limit = mib
        .unwrap_or(256)
        .checked_mul(1024 * 1024)
        .ok_or_else(|| Error::other("memory size overflow"))?;
    let count = profiles.len();
    let jobs = pending
        .iter()
        .map(|s| Job::parse(s))
        .collect::<Result<Vec<_>>>()?;
    let n = jobs
        .len()
        .checked_mul(count)
        .filter(|&n| n <= limit / (16 * 1024) && n > 0)
        .ok_or_else(|| Error::other("empty or oversized queue"))?;
    let keys: Vec<_> = jobs
        .iter()
        .flat_map(|j| std::iter::repeat_n((j.snapshot, j.realm, j.budget), count))
        .collect();
    let plan = reservations::Plan::new(&keys, count, mode == Mode::Control, workers, limit)
        .map_err(Error::other)?;
    let memory = plan.memory();
    let data = Path::new(data);
    let out = Path::new(out);
    let actors = profiles
        .iter()
        .map(|s| Actor::load(s))
        .collect::<Result<Vec<_>>>()?;
    let shared = Shared {
        db: dbc::load(data).map_err(Error::other)?,
        levels: levels::load(data).map_err(Error::other)?,
        markets: jobs
            .iter()
            .map(|j| ((j.snapshot, j.realm, j.budget), OnceLock::new()))
            .collect(),
        mode,
        seed,
        groups,
    };
    let catalogs: HashMap<_, _> = jobs
        .iter()
        .map(|job| (job.snapshot, OnceLock::new()))
        .collect();
    fs::create_dir(out)?;
    let mut results = Vec::with_capacity(n);
    let mut grants = Vec::with_capacity(n);
    requests::bounded(
        memory,
        workers,
        resident,
        |i, share| {
            let start = Instant::now();
            let job = &jobs[i / count];
            let catalog = catalogs[job.snapshot]
                .get_or_init(|| Catalog::load(Path::new(fixtures), job.snapshot))
                .as_ref()
                .map_err(|e| Error::other(e.clone()))?;
            let result = shared.run(
                job,
                catalog,
                &actors[i % count],
                share,
                &out.join(i.to_string()),
            )?;
            eprintln!(
                "job {i} workers {share} elapsed_ms {:.3}",
                start.elapsed().as_secs_f64() * 1000.
            );
            Ok::<_, Error>((share, result))
        },
        |_, (share, result)| {
            grants.push(share);
            results.push(result);
        },
    )
    .map_err(debug)?;
    let mut preparations = 0;
    let mut retained = 0;
    for cell in shared.markets.values() {
        if let Some(Ok(prepared)) = cell.get() {
            preparations += 1;
            retained += prepared.retained_bytes();
        }
    }
    if retained > plan.prepared_bytes() || (mode != Mode::Audit && preparations != plan.markets()) {
        return Err(Error::other("prepared market reservation mismatch"));
    }
    save(
        out,
        "resources.json",
        &json!({
            "profiles":count, "markets":plan.markets(), "captures":plan.captures(),
            "preparations":preparations, "prepared_bytes":retained,
            "reserved_prepared_bytes":plan.prepared_bytes(), "shared_bytes":memory.shared_bytes,
            "request_bytes":memory.request_bytes, "limit_bytes":memory.limit_bytes, "workers":grants
        }),
    )?;
    save(
        out,
        "complete.json",
        &json!({"scope":"elkardia_plain_head_chest","complete_market":false,"jobs":results}),
    )
}
