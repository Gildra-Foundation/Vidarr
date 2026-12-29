//! Run one bounded batch from immutable raw inputs. A batch is complete
//! only when complete.json exists. Partial results aid failure diagnosis.
use retail_formulas::{
    fury::{
        plate::{self, Market},
        profile::{Control, StaticProfile},
        rotation::hybrid::{Comparison, GearRow, SlayerTiming},
    },
    selection::requests,
};
use retail_market::{catalog::Catalog, dbc, intake, levels};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    env,
    fs::{self, File},
    io::{BufWriter, Error, Result, Write},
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

struct Shared {
    db: dbc::Tables,
    levels: levels::Levels,
    actor: StaticProfile,
    profile_sha256: String,
    mode: Mode,
    seed: u64,
    groups: usize,
}

impl Shared {
    fn run(&self, job: &Job<'_>, catalog: &Catalog, workers: usize, path: &Path) -> Result<Value> {
        fs::create_dir(path)?;
        let mut trace = if self.mode == Mode::Audit {
            Some(BufWriter::new(File::create_new(path.join("lots.jsonl"))?))
        } else {
            None
        };
        let mut status = Ok(());
        let intake::Intake {
            receipt,
            audit,
            slots,
        } = intake::collect(
            catalog,
            job.realm,
            job.budget,
            &self.db,
            &self.levels,
            |a, mask, why, plain| {
                if let Some(writer) = trace.as_mut() {
                    if status.is_ok() {
                        status = serde_json::to_writer(
                            &mut *writer,
                            &(a.id, a.item.id, a.buyout, a.quantity, mask, why, plain),
                        )
                        .map_err(Error::other)
                        .and_then(|_| writeln!(writer));
                    }
                }
            },
        )
        .map_err(Error::other)?;
        status?;
        if let Some(mut f) = trace {
            f.flush()?;
        }
        save(
            path,
            "audit.json",
            &json!({
                "scope":"elkardia_plain_head_chest","complete_market":false,
                "snapshot":job.snapshot,"realm":job.realm,"region":receipt.region,"budget":job.budget,
                "digest":receipt.digest,"rows":receipt.rows,"slot_names":intake::SLOT_NAMES,"audit":audit,
                "profile_sha256":self.profile_sha256
            }),
        )?;
        let m = if self.mode == Mode::Control {
            plate::exhaustive(&self.actor, slots, job.budget, workers)
        } else {
            plate::streamed(&self.actor, slots, job.budget, workers)
        }
        .map_err(debug)?;
        let screen = m.screen().map_err(debug)?;
        let predictions = screen
            .predictions()
            .map(|(i, priority)| {
                let cart = m.cart(i);
                json!({"index":m.id(i),"lots":cart.lots,"price":cart.price,"priority":priority})
            })
            .collect::<Vec<_>>();
        let config = Comparison {
            branch: self.actor.branch(),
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
        return Err(Error::other("audit|plate|control DATA FIXTURES PROFILE WORKERS RESIDENT SEED GROUPS OUT SNAPSHOT/REALM/COPPER ..."));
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
    if jobs.is_empty() || workers == 0 || resident == 0 || groups < 2 || groups > usize::MAX / 4 {
        return Err(Error::other(
            "invalid jobs, workers, resident limit or groups",
        ));
    }
    let jobs = jobs
        .iter()
        .map(|s| Job::parse(s))
        .collect::<Result<Vec<_>>>()?;
    let data = Path::new(data);
    let out = Path::new(out);
    let profile = fs::read_to_string(profile)?;
    let actor = Control::Elkardia.load_static(&profile).map_err(debug)?;
    if !actor.excluded_omnium().is_empty() {
        return Err(Error::other("unverified Omnium"));
    }
    let shared = Shared {
        db: dbc::load(data).map_err(Error::other)?,
        levels: levels::load(data).map_err(Error::other)?,
        profile_sha256: format!("{:x}", Sha256::digest(profile.as_bytes())),
        actor,
        mode,
        seed,
        groups,
    };
    let catalogs: HashMap<_, _> = jobs
        .iter()
        .map(|job| (job.snapshot, OnceLock::new()))
        .collect();
    fs::create_dir(out)?;
    let mut results = Vec::new();
    requests::ordered(
        jobs.len(),
        workers,
        resident,
        |i, share| {
            let start = Instant::now();
            let job = &jobs[i];
            let catalog = catalogs[job.snapshot]
                .get_or_init(|| Catalog::load(Path::new(fixtures), job.snapshot))
                .as_ref()
                .map_err(|e| Error::other(e.clone()))?;
            let result = shared.run(job, catalog, share, &out.join(i.to_string()))?;
            eprintln!(
                "job {i} workers {share} elapsed_ms {:.3}",
                start.elapsed().as_secs_f64() * 1000.
            );
            Ok::<_, Error>(result)
        },
        |_, result| results.push(result),
    )
    .map_err(debug)?;
    save(
        out,
        "complete.json",
        &json!({"scope":"elkardia_plain_head_chest","complete_market":false,"jobs":results}),
    )
}
