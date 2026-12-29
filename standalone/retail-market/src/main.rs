//! Run one bounded batch from immutable raw inputs. A batch is complete
//! only when complete.json exists. Partial results aid failure diagnosis.
use retail_formulas::{
    fury::{
        plate::{self, Market, Priority},
        profile::StaticProfile,
        rotation::hybrid::{Comparison, GearCheck, GearRow, GearScreen, SlayerTiming},
    },
    selection::{
        partition, requests,
        rounds::{Plan, Round},
    },
};
use retail_market::{
    catalog::{Catalog, Wearer},
    dbc, equipment, intake, levels,
    prepared::Prepared,
    reservations,
};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    collections::HashMap,
    env,
    fs::{self, File},
    io::{BufWriter, Error, Read, Result, Write},
    path::Path,
    sync::{Mutex, OnceLock},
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
    independent: bool,
    actor: StaticProfile,
    wearer: Wearer,
    profile_sha256: String,
    sources: Vec<equipment::Source>,
}
impl Actor {
    fn scope(&self) -> &'static str {
        if !self.independent && self.wearer == Wearer::BloodElf81 {
            "elkardia_plain_head_chest"
        } else {
            "fury_plain_head_chest"
        }
    }
    fn request(path: &str, exclude_omnium: bool) -> Result<(equipment::Request, String)> {
        const MAX: u64 = 64 * 1024;
        let mut profile = String::new();
        File::open(path)?
            .take(MAX + 1)
            .read_to_string(&mut profile)?;
        if profile.len() as u64 > MAX {
            return Err(Error::other("profile exceeds 64 KiB"));
        }
        let request = equipment::Request::parse(&profile, exclude_omnium).map_err(Error::other)?;
        Ok((request, format!("{:x}", Sha256::digest(profile.as_bytes()))))
    }
}

type MarketKey<'a> = (&'a str, u32, u64);
struct Shared<'a> {
    db: dbc::Tables,
    levels: levels::Levels,
    markets: HashMap<MarketKey<'a>, OnceLock<std::result::Result<Box<[Prepared]>, String>>>,
    wearers: Vec<Wearer>,
    mode: Mode,
    grouped: bool,
    seed: u64,
    groups: usize,
    precision: Option<Plan>,
    priority: Priority,
}

enum Outcome<'a> {
    Done(Value),
    Frozen(&'a Market<'a>, GearScreen<'a>, Comparison),
    Pending(&'a Market<'a>, GearCheck<'a>, usize),
}

fn checked_details(m: &Market<'_>, check: &GearCheck<'_>, width: f64) -> Result<(Value, bool)> {
    let rows = check.ranking();
    let mut report = details(m, rows, check.seed(), check.groups());
    let unresolved = check.directly_close(width).map_err(debug)?;
    for (row, data) in rows.iter().zip(report["ranking"].as_array_mut().unwrap()) {
        if let Some(g) = row.against_leader {
            data["vs_leader"] =
                json!({"index":m.id(g.leader),"delta_dps":g.delta_dps,"se_dps":g.standard_error});
        } else if rows.len() > 1 {
            return Err(Error::other("missing finalist contrast"));
        }
    }
    report["contrasts"] = json!({
        "width_se":width,
        "pair_count":rows.len()*(rows.len()-1)/2,
        "unresolved":unresolved,
        "fixed_reference_unresolved":check.unresolved()
    });
    Ok((report, unresolved))
}

fn summary(m: &Market<'_>, check: &GearCheck<'_>, stage: &str, unresolved: bool) -> Value {
    let leader = check.ranking()[0].standing.index;
    json!({"stage":stage,"unresolved":unresolved,
        "leader":m.id(leader),"no_purchase":leader==0})
}

impl Shared<'_> {
    fn traced(
        &self,
        job: &Job<'_>,
        catalog: &Catalog,
        wearer: Wearer,
        path: &Path,
    ) -> Result<intake::Intake> {
        let mut writer = BufWriter::new(File::create_new(path.join("lots.jsonl"))?);
        let mut status = Ok(());
        let input = intake::collect_for(
            catalog,
            job.realm,
            job.budget,
            &self.db,
            &self.levels,
            wearer,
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

    fn run<'a>(
        &self,
        job: &Job<'_>,
        catalog: &Catalog,
        input: &'a Actor,
        retained: &'a OnceLock<Market<'a>>,
        workers: usize,
        path: &Path,
    ) -> Result<Outcome<'a>> {
        fs::create_dir(path)?;
        let actor = &input.actor;
        let (offers, sums) = reservations::bounds_with_equipment(
            job.snapshot,
            job.realm,
            input.wearer,
            !input.sources.is_empty(),
        )
        .map_err(Error::other)?;
        let check_offers = |audit: &intake::Audit| {
            if audit.ordinary[0] + audit.ordinary[3] > offers {
                return Err("more offers than reserved".to_string());
            }
            Ok(())
        };
        let candidate = actor.candidate();
        let mut metadata = json!({
            "profile_sha256":input.profile_sha256,
            "race":candidate.race,"level":candidate.build.level(),"branch":format!("{:?}",actor.branch()),
            "excluded_omnium":actor.excluded_omnium(),"gear_effects":false,
            "preserve_replaced_enhancements":false,
            "equipped_stats":candidate.items.iter().map(|s|[s.strength,s.armor,s.bonus_armor,s.ratings[0],s.ratings[1],s.ratings[2],s.ratings[3]]).collect::<Vec<_>>(),
            "weapon_dps":candidate.weapons.map(|w|w.dps)
        });
        if input.independent {
            metadata["independent_profile"] = json!(true);
            metadata["full_plate"] = json!(candidate.full_plate);
            metadata["weapons"] = json!(candidate.weapons.map(|w| [w.min, w.max, w.speed, w.dps]));
            metadata["empty_slots"] = json!(intake::SLOT_NAMES
                .into_iter()
                .filter(|s| { !input.sources.iter().any(|source| source.slot() == *s) })
                .collect::<Vec<_>>());
        }
        if !input.sources.is_empty() {
            metadata["owned_variants"] = json!(input.sources);
            metadata["consumes_market_stock"] = json!(false);
        }
        save(path, "actor.json", &metadata)?;
        let traced;
        let (receipt, audit, m) = if self.mode == Mode::Audit {
            traced = self.traced(job, catalog, input.wearer, path)?;
            check_offers(&traced.audit).map_err(Error::other)?;
            let m = plate::streamed_with_priority(
                actor,
                traced.slots,
                job.budget,
                workers,
                self.priority,
            );
            (&traced.receipt, traced.audit, m)
        } else {
            // Share the immutable offers. Prices, purchase IDs and the
            // preliminary ranking remain local to each request.
            let market = self.markets[&(job.snapshot, job.realm, job.budget)]
                .get_or_init(|| {
                    Prepared::load_many(
                        catalog,
                        job.realm,
                        job.budget,
                        &self.db,
                        &self.levels,
                        &self.wearers,
                    )
                })
                .as_ref()
                .map_err(|e| Error::other(e.clone()))?
                .iter()
                .find(|m| m.wearer() == input.wearer)
                .ok_or_else(|| Error::other("missing wearer market"))?;
            check_offers(&market.audit()).map_err(Error::other)?;
            let m = if self.mode == Mode::Control {
                market.exhaustive_stat_only(actor, workers)
            } else {
                market.streamed_with_priority(actor, workers, self.priority)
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
                "scope":input.scope(),"complete_market":false,
                "snapshot":job.snapshot,"realm":job.realm,"region":receipt.region,"budget":job.budget,
                "digest":receipt.digest,"rows":receipt.rows,"slot_names":intake::SLOT_NAMES,"audit":audit,
                "profile_sha256":input.profile_sha256
            }),
        )?;
        let config = Comparison {
            branch: actor.branch(),
            timing: SlayerTiming::M70,
            duration_us: 120_000_000,
            seed: self.seed,
            groups: self.groups,
            workers,
            batch_size: ALTERNATIVES,
        };
        // Full controls never outlive their private memory reservation.
        if self.mode != Mode::Plate {
            self.freeze(&m, config, path)?;
            if self.mode == Mode::Audit {
                return Ok(Outcome::Done(json!({"stage":"frozen"})));
            }
            let rows = config.rank(&m.candidates(), 2.).map_err(debug)?;
            save(
                path,
                "control.json",
                &details(&m, &rows, self.seed, self.groups),
            )?;
            return Ok(Outcome::Done(json!({"stage":"control"})));
        }

        // At most six carts, already covered by the per-job output budget.
        // Keep their addresses stable for a possible second worker grant.
        let m = retained.get_or_init(|| m);
        let screen = self.freeze(m, config, path)?;
        if self.grouped {
            return Ok(Outcome::Frozen(m, screen, config));
        }
        let check = screen.verify_paired(config, 2.).map_err(debug)?;
        let plan = self
            .precision
            .ok_or_else(|| Error::other("missing confirmation plan"))?;
        finish(m, check, path, Round::Check, plan)
    }

    fn freeze<'a>(
        &self,
        m: &'a Market<'_>,
        config: Comparison,
        path: &Path,
    ) -> Result<GearScreen<'a>> {
        let screen = m.screen().map_err(debug)?;
        let predictions = screen
            .predictions()
            .map(|(i, priority)| {
                let cart = m.cart(i);
                json!({"index":m.id(i),"lots":cart.lots,"price":cart.price,"priority":priority})
            })
            .collect::<Vec<_>>();
        let mut frozen = json!({
            "feasible":m.feasible,"unique":m.unique,"predictions":predictions,
            "seed":self.seed,"groups":self.groups,"duration_us":config.duration_us,
            "width_se":2,"batch_size":config.batch_size
        });
        if let Some(plan) = self.precision.filter(|p| p.final_groups().is_some()) {
            frozen["final_groups"] = json!(plan.final_groups());
            frozen["final_offset"] = json!(5 * plan.initial());
            frozen["direct_width_se"] = json!(plan.width());
            if plan.focuses_final() {
                frozen["focus_final"] = json!(true);
            }
        }
        if self.priority == Priority::Enrage {
            frozen["priority_model"] = json!("enrage");
        }
        save(path, "frozen.json", &frozen)?;
        Ok(screen)
    }
}

fn finish<'a>(
    m: &'a Market<'a>,
    check: GearCheck<'a>,
    path: &Path,
    round: Round,
    plan: Plan,
) -> Result<Outcome<'a>> {
    let (mut report, close) = checked_details(m, &check, plan.width())?;
    // A leader can change after any fresh sample. Rebuild all margins
    // including the baseline, using only observations from this round.
    let margins = check
        .ranking()
        .iter()
        .skip(1)
        .filter_map(|row| row.against_leader.map(|g| (-g.delta_dps, g.standard_error)));
    let decision = plan.decide(round, check.groups(), margins).map_err(debug)?;
    if close != decision.unresolved {
        return Err(Error::other("inconsistent confirmation decision"));
    }
    let stage = match round {
        Round::Check => "checked",
        Round::Refine => "refined",
        Round::Final => "final",
    };
    if round == Round::Check || (round == Round::Refine && plan.final_groups().is_some()) {
        report["contrasts"]["next_groups"] = json!(decision.next_groups);
    }
    if round == Round::Final && plan.focuses_final() {
        // Earlier scores and pairwise errors belong only to refined.json.
        report["scope"] = json!("retained_finalists");
    }
    save(path, &format!("{stage}.json"), &report)?;
    if let Some(groups) = decision.next_groups {
        let check = if round == Round::Refine && plan.focuses_final() {
            let focused = check.focus_final(plan).map_err(debug)?;
            let retained = focused
                .finalist_indices()
                .map(|i| m.id(i))
                .collect::<Vec<_>>();
            let excluded = focused
                .ranking()
                .iter()
                .map(|r| m.id(r.standing.index))
                .filter(|id| !retained.contains(id))
                .collect::<Vec<_>>();
            // Fix the subset before partitioning or sampling the final range.
            // Full direct contrasts vs this leader are in refined.json.
            save(
                path,
                "focus.json",
                &json!({
                    "leader":m.id(focused.ranking()[0].standing.index),
                    "retained":retained,"excluded":excluded,"width_se":plan.width(),
                    "groups":groups
                }),
            )?;
            focused
        } else {
            check
        };
        Ok(Outcome::Pending(m, check, groups))
    } else {
        let mut outcome = summary(m, &check, stage, close);
        if round == Round::Final && plan.focuses_final() {
            outcome["retained_count"] = json!(check.ranking().len());
        }
        Ok(Outcome::Done(outcome))
    }
}

// Count exact alternatives. Every partition pays once for equipped.
const ALTERNATIVES: usize = 32;

struct Batch<'a> {
    rows: Vec<(usize, &'a Market<'a>)>,
    screens: Vec<GearScreen<'a>>,
    config: Option<Comparison>,
    pending: Vec<(GearCheck<'a>, usize)>,
}

impl<'a> Batch<'a> {
    fn new() -> Self {
        Self {
            rows: Vec::new(),
            screens: Vec::new(),
            config: None,
            pending: Vec::new(),
        }
    }

    fn take(&mut self, i: usize, outcome: Outcome<'a>, round: Round) -> Result<()> {
        match (round, outcome) {
            (Round::Check, Outcome::Frozen(m, screen, options)) => {
                self.rows.push((i, m));
                self.screens.push(screen);
                self.config = Some(options);
            }
            (Round::Refine | Round::Final, Outcome::Pending(m, check, next)) => {
                self.rows.push((i, m));
                self.pending.push((check, next));
            }
            _ => return Err(Error::other("unexpected shortlist stage")),
        }
        Ok(())
    }

    fn evaluate(
        self,
        round: Round,
        plan: Plan,
        share: usize,
        out: &Path,
    ) -> Result<(Vec<(usize, Outcome<'a>)>, usize, usize, usize)> {
        let (before, (checks, unique, work)) = match round {
            Round::Check => {
                let mut config = self
                    .config
                    .ok_or_else(|| Error::other("missing verification config"))?;
                config.workers = share;
                let before = self.screens.iter().map(|s| 1 + s.predictions().len()).sum();
                let (checks, unique) =
                    GearScreen::verify_many(self.screens, config, 2.).map_err(debug)?;
                let work = unique
                    .checked_mul(config.groups)
                    .ok_or_else(|| Error::other("work overflow"))?;
                (before, (checks, unique, work))
            }
            Round::Refine => {
                let before = self.pending.iter().map(|(c, _)| c.ranking().len()).sum();
                (
                    before,
                    GearCheck::confirm_prefixes(self.pending, share).map_err(debug)?,
                )
            }
            Round::Final => {
                let groups = plan
                    .final_groups()
                    .ok_or_else(|| Error::other("missing final budget"))?;
                if self.pending.iter().any(|(_, n)| *n != groups) {
                    return Err(Error::other("inconsistent final budget"));
                }
                let before = self
                    .pending
                    .iter()
                    .map(|(c, _)| c.finalist_indices().len())
                    .sum();
                let checks = self.pending.into_iter().map(|(c, _)| c).collect();
                (
                    before,
                    GearCheck::confirm_aligned(checks, plan.initial(), groups, share)
                        .map_err(debug)?,
                )
            }
        };
        if checks.len() != self.rows.len() {
            return Err(Error::other("missing gear checks"));
        }
        let mut done = Vec::with_capacity(self.rows.len());
        for ((i, m), check) in self.rows.into_iter().zip(checks) {
            let path = out.join(i.to_string());
            let result = finish(m, check, &path, round, plan)?;
            done.push((i, result));
        }
        Ok((done, before, unique, work))
    }
}

struct Queue<'q> {
    profiles: usize,
    memory: requests::Memory<'q>,
    workers: usize,
    resident: usize,
    out: &'q Path,
}

impl Queue<'_> {
    fn check_batches<'a>(
        &self,
        outcomes: &mut [Outcome<'a>],
        round: Round,
        grants: &mut [usize],
        plan: Plan,
    ) -> Result<Vec<Value>> {
        let Self {
            profiles,
            memory,
            workers,
            resident,
            out,
        } = *self;
        // Independent plans per actor. Rebuild on the sparse set of pending
        // checks so an earlier boundary cannot force duplicate confirmations.
        let mut batches = Vec::new();
        for actor in 0..profiles {
            let mut ids = Vec::new();
            let mut keys = Vec::new();
            for i in (actor..outcomes.len()).step_by(profiles) {
                let alternatives = match (round, &outcomes[i]) {
                    (Round::Check, Outcome::Frozen(_, screen, _)) => screen.plate_keys(),
                    (Round::Refine | Round::Final, Outcome::Pending(_, check, _)) => {
                        check.plate_keys()
                    }
                    (Round::Refine | Round::Final, Outcome::Done(_)) => continue,
                    _ => return Err(Error::other("unexpected shortlist stage")),
                };
                keys.push(alternatives.map_err(debug)?);
                ids.push(i);
            }
            for block in partition(&keys, ALTERNATIVES).map_err(debug)? {
                let mut batch = Batch::new();
                for &i in &ids[block] {
                    let outcome = std::mem::replace(&mut outcomes[i], Outcome::Done(Value::Null));
                    batch.take(i, outcome, round)?;
                }
                batches.push(batch);
            }
        }
        // Keep dispatch and memory grants in original request order.
        batches.sort_unstable_by_key(|batch| batch.rows[0].0);
        let charges: Vec<_> = batches
            .iter()
            .map(|batch| {
                batch
                    .rows
                    .iter()
                    .map(|&(i, _)| memory.request_bytes[i])
                    .max()
                    .unwrap()
            })
            .collect();
        if batches.is_empty() {
            return Ok(Vec::new());
        }
        let batches = batches
            .into_iter()
            .map(|b| Mutex::new(Some(b)))
            .collect::<Vec<_>>();
        let mut stats = Vec::with_capacity(batches.len());
        requests::bounded(
            requests::Memory {
                request_bytes: &charges,
                ..memory
            },
            workers,
            resident,
            |slot, share| {
                let start = Instant::now();
                let batch = batches[slot]
                    .lock()
                    .map_err(debug)?
                    .take()
                    .ok_or_else(|| Error::other("repeated batch"))?;
                let (done, before, unique, work) = batch.evaluate(round, plan, share, out)?;
                let report = json!({
                    "jobs":done.iter().map(|(i,_)|*i).collect::<Vec<_>>(),
                    "workers":share,"before":before,"candidates":unique,
                    "reserved_bytes":charges[slot], "vector_groups":work
                });
                let ms = start.elapsed().as_secs_f64() * 1000.;
                match round {
                    Round::Check => {
                        eprintln!("batch {slot} checked workers {share} elapsed_ms {ms:.3}")
                    }
                    Round::Refine if done.len() == 1 => eprintln!(
                        "job {} refined workers {share} elapsed_ms {ms:.3}",
                        done[0].0
                    ),
                    Round::Refine => {
                        eprintln!("batch {slot} refined workers {share} elapsed_ms {ms:.3}")
                    }
                    Round::Final => {
                        eprintln!("batch {slot} final workers {share} elapsed_ms {ms:.3}")
                    }
                }
                Ok::<_, Error>((done, share, report))
            },
            |_, (done, share, report)| {
                for (i, result) in done {
                    outcomes[i] = result;
                    if round != Round::Check {
                        grants[i] = share;
                    }
                }
                stats.push(report);
            },
        )
        .map_err(debug)?;
        Ok(stats)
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
        return Err(Error::other("audit|plate|control DATA FIXTURES PROFILE WORKERS RESIDENT SEED GROUPS OUT [--exclude-omnium] [--memory-mib N] [--final-groups N [--focus-final]] [--priority fixed|enrage] [--also PROFILE]... SNAPSHOT/REALM/COPPER ..."));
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
    let mut final_groups = None;
    let mut focus = false;
    let mut priority = None;
    let mut exclude_omnium = false;
    let mut pending = jobs;
    while pending.first().is_some_and(|s| s.starts_with("--")) {
        if pending[0] == "--focus-final" {
            if mode != Mode::Plate || focus {
                return Err(Error::other(
                    "expected a single --focus-final in plate mode",
                ));
            }
            focus = true;
            pending = &pending[1..];
            continue;
        }
        if pending[0] == "--exclude-omnium" && !exclude_omnium {
            exclude_omnium = true;
            pending = &pending[1..];
            continue;
        }
        let [flag, value, rest @ ..] = pending else {
            return Err(Error::other("missing option value"));
        };
        match flag.as_str() {
            "--also" => profiles.push(value),
            "--priority" if mode != Mode::Control && priority.is_none() => {
                priority = Some(match value.as_str() {
                    "fixed" => Priority::Fixed,
                    "enrage" => Priority::Enrage,
                    _ => return Err(Error::other("expected fixed or enrage priority")),
                })
            }
            "--final-groups" if mode == Mode::Plate && final_groups.is_none() => {
                final_groups = Some(number::<usize>(value)?)
            }
            "--memory-mib" if mib.is_none() => mib = Some(number::<usize>(value)?),
            _ => return Err(Error::other("unknown or repeated option")),
        }
        pending = rest;
    }
    let precision = (mode == Mode::Plate)
        .then(|| {
            let plan = Plan::new(groups, final_groups)?;
            if focus {
                plan.with_final_focus()
            } else {
                Ok(plan)
            }
        })
        .transpose()
        .map_err(|why| Error::other(format!("invalid confirmation budget: {why:?}")))?;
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
    reservations::Plan::check_profiles(count, limit).map_err(Error::other)?;
    let data = Path::new(data);
    let out = Path::new(out);
    let (requests, hashes): (Vec<_>, Vec<_>) = profiles
        .iter()
        .map(|s| Actor::request(s, exclude_omnium))
        .collect::<Result<Vec<_>>>()?
        .into_iter()
        .unzip();
    let wearers = requests
        .iter()
        .map(equipment::Request::wearer)
        .collect::<Vec<_>>();
    let changes = requests
        .iter()
        .map(equipment::Request::changed)
        .collect::<Vec<_>>();
    let plan = reservations::Plan::for_equipment(
        &keys,
        &wearers,
        &changes,
        mode == Mode::Control,
        workers,
        limit,
    )
    .map_err(Error::other)?;
    let memory = plan.memory();
    let db = dbc::load(data).map_err(Error::other)?;
    let levels = levels::load(data).map_err(Error::other)?;
    let resolved = equipment::resolve_all(requests, Path::new(fixtures), &db, &levels, &plan)
        .map_err(Error::other)?;
    let actors = resolved
        .into_iter()
        .zip(hashes)
        .enumerate()
        .map(|(i, (r, profile_sha256))| Actor {
            independent: r.independent,
            actor: r.actor,
            wearer: wearers[i],
            profile_sha256,
            sources: r.sources,
        })
        .collect::<Vec<_>>();
    let shared = Shared {
        wearers,
        db,
        levels,
        markets: jobs
            .iter()
            .map(|j| ((j.snapshot, j.realm, j.budget), OnceLock::new()))
            .collect(),
        mode,
        grouped: mode == Mode::Plate && jobs.len() > 1,
        precision,
        priority: priority.unwrap_or(Priority::Fixed),
        seed,
        groups,
    };
    let catalogs: HashMap<_, _> = jobs
        .iter()
        .map(|job| (job.snapshot, OnceLock::new()))
        .collect();
    fs::create_dir(out)?;
    let mut outcomes = Vec::with_capacity(n);
    let mut grants = Vec::with_capacity(n);
    let retained = (0..n).map(|_| OnceLock::new()).collect::<Vec<_>>();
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
                &retained[i],
                share,
                &out.join(i.to_string()),
            )?;
            let stage = match mode {
                Mode::Audit => "audit",
                Mode::Control => "control",
                Mode::Plate if shared.grouped => "frozen",
                Mode::Plate => "checked",
            };
            eprintln!(
                "job {i} {stage} workers {share} elapsed_ms {:.3}",
                start.elapsed().as_secs_f64() * 1000.
            );
            Ok::<_, Error>((share, result))
        },
        |_, (share, result)| {
            grants.push(share);
            outcomes.push(result);
        },
    )
    .map_err(debug)?;
    drop(catalogs);
    let mut preparations = 0;
    let mut retained = 0;
    let mut views = 0;
    for cell in shared.markets.values() {
        if let Some(Ok(prepared)) = cell.get() {
            preparations += 1;
            views += prepared.len();
            retained += prepared.iter().map(Prepared::retained_bytes).sum::<usize>();
        }
    }
    if retained > plan.prepared_bytes() || (mode != Mode::Audit && preparations != plan.markets()) {
        return Err(Error::other("prepared market reservation mismatch"));
    }
    let grouped = shared.grouped;
    drop(shared);
    let queue = Queue {
        profiles: count,
        memory,
        workers,
        resident,
        out,
    };
    let mut refinement_workers = vec![0; n];
    let mut verification_batches = Vec::new();
    let mut refinement_batches = Vec::new();
    let mut final_stage = None;
    if let Some(plan) = precision {
        if grouped {
            verification_batches =
                queue.check_batches(&mut outcomes, Round::Check, &mut refinement_workers, plan)?;
        }
        if outcomes.iter().any(|o| matches!(o, Outcome::Pending(..))) {
            refinement_batches =
                queue.check_batches(&mut outcomes, Round::Refine, &mut refinement_workers, plan)?;
        }
        if plan.final_groups().is_some() {
            let mut final_workers = vec![0; n];
            let batches =
                queue.check_batches(&mut outcomes, Round::Final, &mut final_workers, plan)?;
            final_stage = Some((batches, final_workers));
        }
    }
    let results = outcomes
        .into_iter()
        .map(|o| match o {
            Outcome::Done(value) => Ok(value),
            _ => Err(Error::other("unchecked shortlist")),
        })
        .collect::<Result<Vec<_>>>()?;
    if results.len() != n || results.iter().any(Value::is_null) {
        return Err(Error::other("incomplete confirmation"));
    }
    let mut resources = json!({
        "profiles":count, "markets":plan.markets(), "captures":plan.captures(),
        "preparations":preparations, "wearer_views":views, "prepared_bytes":retained,
        "reserved_prepared_bytes":plan.prepared_bytes(), "shared_bytes":memory.shared_bytes,
        "request_bytes":memory.request_bytes, "limit_bytes":memory.limit_bytes,
        "verification_batches":verification_batches, "refinement_batches":refinement_batches, "workers":grants, "refinement_workers":refinement_workers
    });
    if let Some((batches, grants)) = final_stage {
        resources["final_batches"] = json!(batches);
        resources["final_workers"] = json!(grants);
    }
    save(out, "resources.json", &resources)?;
    let scope = if actors.iter().all(|a| a.scope() == actors[0].scope()) {
        actors[0].scope()
    } else {
        "fury_plain_head_chest"
    };
    save(
        out,
        "complete.json",
        &json!({"scope":scope,"complete_market":false,"jobs":results}),
    )
}
