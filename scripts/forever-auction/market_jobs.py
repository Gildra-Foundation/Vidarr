"""Durable private jobs and one interruptible combat worker on the dev site."""
from contextlib import contextmanager
import gzip
import hashlib
import struct
import statistics
import math
import json
import os
from pathlib import Path
import secrets
import select
import signal
from dataclasses import dataclass
import sqlite3
import subprocess
import sys
import time
import threading

from auctions import COPPER_PER_GOLD
from combat_batches import Battles, CombatPool
from combat_policy import compile_policy
from gear_core import pin_catalog,require_library
from encounters import settings
from improvements import market_book
from live_market import CHECK_INTERVAL, LiveMarket, price_expiry
from loot_sources import add_drops, selection
from market_search import combat_player, import_request, permitted_market, run, precalculate
from precalibration import IdleCalibration
from owned_items import BANK_FORMAT, inventory
from pair_release import auction_executable, effect_revision
from player_gear import PlayerGear, SLOTS, Worn
from reference_calibrate import CONTROLS
from variants import MarketCatalog
import raid_engine

HERE = Path(__file__).resolve().parent
ACTIVE = ("queued","running")
MAX_BODY = 256*1024


def demos():
    with gzip.open(CONTROLS) as f:
        profiles = json.load(f)
    # The upstream Fire set wears the Bind-on-Pickup Robe of the Archmage.
    profiles["mage-fire"]["raid"]["parties"][0]["players"][0].update(profession1="Engineering",profession2="Tailoring")
    return profiles


def validate(body,catalog,houses):
    if not isinstance(body,dict):
        raise ValueError("Expected a JSON object")
    house,budget,mode = (body.get(k) for k in ("house","budgetGold","mode"))
    source,locations = selection(body)
    rolls=body.get("randomProperties",False)
    if type(rolls) is not bool or (rolls and source=="market"):
        raise ValueError("Random dungeon properties require a loot source")
    if source=="loot":
        house,budget = None,0
    elif type(house) is not int or house not in houses:
        raise ValueError("Select an auction house")
    if type(budget) is not int or not 0<=budget<=10_000_000 or mode not in ("quick","full"):
        raise ValueError("Select a search mode and a whole-gold budget from 0 to 10,000,000")
    primary,comparisons = settings(body)
    enhanced = body.get("enhanced",False)
    if type(enhanced) is not bool or (enhanced and (mode!="full" or source=="loot")):
        raise ValueError("Permanent enhancements require full search")
    slots = body.get("slots")
    if slots is not None and (not isinstance(slots,list) or not slots or
          any(type(x) is not int or not 0<=x<17 for x in slots) or len(set(slots))!=len(slots)):
        raise ValueError("Invalid equipment slots")
    demo,profile = body.get("demo"),body.get("profile")
    if (demo is None)==(profile is None):
        raise ValueError("Choose one example or upload your own WoWSims JSON")
    if demo is not None:
        if body.get("inventory") is not None:
            raise ValueError("Import your own WoWSims profile first")
        if not isinstance(demo,str) or demo not in demos():
            raise ValueError("Unknown example character")
        profile = demos()[demo]
    if not isinstance(profile,dict):
        raise ValueError("Expected a WoWSims JSON profile")
    try:
        req = import_request(profile)
        # Only the rotation and explicit encounter may differ in a side-by-side comparison.
        comparison_key = hashlib.sha256(json.dumps(
            [req,source,locations,house,budget,mode,slots,enhanced,rolls,body.get("inventory")],
            sort_keys=True,separators=(",",":")).encode()).hexdigest()
        if "combatPolicy" in body:
            compile_policy(req, body["combatPolicy"])
        player = PlayerGear(req,catalog)
        owned,skipped = inventory(body.get("inventory"),player)
        p = player.player
        if p.get("database") or p.get("level",60)!=60 or len(req["encounter"]["targets"])>10:
            raise ValueError("Use a level-60 profile, the standard item database and up to ten targets")
        if not 0 <= req["encounter"].get("durationVariation",0) <= req["encounter"]["duration"]:
            raise ValueError("Invalid encounter duration variation")
        if source!="loot":
            permitted_market(player.faction,houses[house]["faction"])
    except (IndexError,KeyError,AttributeError,TypeError) as e:
        raise ValueError("Incomplete WoWSims player, equipment or encounter") from e
    inventory_format=(body.get("inventory") or {}).get("format")
    return dict(comparisonKey=comparison_key,owned=owned,skipped=skipped,manualBags=inventory_format=="wowsims-bags",bankImport=inventory_format==BANK_FORMAT,
                **({"combatPolicy":body["combatPolicy"]} if "combatPolicy" in body else {}),
                demo=demo,randomProperties=rolls,source=source,locations=locations,house=house,budget=budget*COPPER_PER_GOLD,mode=mode,slots=slots,profile=req,
                enhanced=enhanced,primary=primary,comparisons=comparisons)


# Bound overtaking to 45 seconds. Both display and dispatch use the same order.
QUEUE_ORDER = """COALESCE(json_extract(result,'$.nextTurn'),0) DESC, created + CASE WHEN json_extract(input,'$.mode')='quick'
    AND json_array_length(input,'$.slots') BETWEEN 1 AND 2 THEN 0 ELSE 45 END, rowid"""

class HotMarkets:
    """Only public routing facts cross from the HTTP server to idle preparation."""
    def __init__(self):
        self.lock=threading.Lock()
        self.hot={}

    def visit(self,body,now):
        if not body.get("house"):
            return
        key=(body["house"],body.get("enhanced",False),raid_engine.required(body))
        with self.lock:
            due=self.hot.pop(key,(0,0))[1]
            self.hot[key]=(now+1800,due)
            if len(self.hot)>3:
                del self.hot[next(iter(self.hot))]

    def due(self,now):
        with self.lock:
            self.hot={k:v for k,v in self.hot.items() if v[0]>now}
            for key,(until,due) in reversed(self.hot.items()):
                if due<=now:
                    self.hot[key]=(until,now+CHECK_INTERVAL)
                    return key

    def checked(self,key,path,success):
        # A restored file can already be almost due. Never start a second
        # three-minute window just because the standby has been replaced.
        delay=60
        if success:
            try:
                delay=min(CHECK_INTERVAL,max(1,path.stat().st_mtime+CHECK_INTERVAL-time.time()))
            except OSError:
                pass
        with self.lock:
            if key in self.hot:
                self.hot[key]=(self.hot[key][0],time.monotonic()+delay)

    def reset(self):
        # A new disposable process needs its own native index. The disk
        # validator prevents the restore from triggering extra downloads.
        with self.lock:
            self.hot={k:(v[0],0) for k,v in self.hot.items()}


@dataclass
class ReadyMarket:
    digest: str
    meta: dict
    count: int
    packed: bytes
    book: object


class MarketShelf:
    """The standby owns up to three public indexes, consumed by exactly one job."""
    def __init__(self,market,catalogs):
        self.market,self.catalogs=market,catalogs
        self.ready={}

    def refresh(self,key):
        house,enhanced,raid=key
        old=self.ready.get(key)
        market=self.market
        if old and old.digest==market.recent_digest(house,enhanced) and expiry(old.meta)>time.time():
            return
        snap=market.snapshot(house,enhanced)
        faction=market.houses()[house]["faction"]
        if old and old.digest==market.price_digest and old.meta["faction"]==faction:
            return
        snap["faction"]=faction
        raw=json.dumps(snap,separators=(",",":")).encode()
        public={k:v for k,v in snap.items() if k not in ("auctions","commodities")}
        count=len(snap["auctions"])
        del snap
        book=market_book(public,self.catalogs[int(raid)],enhanced,encoded=raw)
        entry=ReadyMarket(market.price_digest,public,count,gzip.compress(raw,compresslevel=1,mtime=0),book)
        self.ready.pop(key,None)
        self.ready[key]=entry
        if len(self.ready)>3:
            del self.ready[next(iter(self.ready))]

    def take(self,key):
        row=self.ready.pop(key,None)
        if row and expiry(row.meta)>time.time() and row.digest==self.market.recent_digest(*key[:2]):
            return row


class Jobs:
    def __init__(self,state,revision=None):
        self.revision=revision
        self.wake = threading.Event()
        self.calibration = IdleCalibration()
        self.hot = HotMarkets()
        self.path = Path(state)/"jobs.sqlite"
        # A single supervisor writes immutable samples, HTTP threads only read.
        self.recent_seconds = ()
        self.started = None

    def wait_seconds(self, ahead):
        samples = self.recent_seconds
        if not ahead or len(samples) < 3:
            return None
        typical = statistics.median(samples)
        started = self.started
        spent = 0 if started is None else max(0, time.monotonic() - started)
        # Once the running job exceeds the median there is no useful countdown.
        if spent >= typical:
            return None
        return 15 * math.ceil((typical * ahead - spent) / 15)


    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path,timeout=8)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def initialize(self):
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""CREATE TABLE IF NOT EXISTS completed_loot(
                owner TEXT, digest TEXT, job TEXT, until REAL, PRIMARY KEY(owner,digest))""")
            db.execute("CREATE TABLE IF NOT EXISTS saved(job TEXT PRIMARY KEY, label TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS drain(revision TEXT PRIMARY KEY)")
            db.execute("DELETE FROM drain WHERE revision=?",(self.revision,))
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL NOT NULL,
                       state TEXT NOT NULL, input TEXT, result TEXT NOT NULL, reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS weights(owner TEXT NOT NULL, digest TEXT NOT NULL, created REAL NOT NULL,
                       result TEXT NOT NULL, PRIMARY KEY(owner,digest))""")
            db.execute("""CREATE TABLE IF NOT EXISTS fights(owner TEXT NOT NULL, digest TEXT NOT NULL, created REAL NOT NULL,
                       samples BLOB NOT NULL, PRIMARY KEY(owner,digest))""")
            db.execute("CREATE INDEX IF NOT EXISTS fights_age ON fights(created)")
            db.execute("CREATE TABLE IF NOT EXISTS snapshots(digest TEXT PRIMARY KEY,expiry REAL,data BLOB)")
            db.execute("CREATE TABLE IF NOT EXISTS resume(job TEXT PRIMARY KEY,input TEXT,digest TEXT,expiry REAL,revision TEXT)")
            # Replay a pinned loot checkpoint once. Never rerun a crash loop,
            # a different engine release or a purchase on an old price table.
            db.execute("""UPDATE jobs SET state='queued',result=json_set(result,'$.restarted',1)
                WHERE state='running' AND json_extract(input,'$.source')='loot'
                AND json_extract(result,'$.restarted') IS NULL AND id IN
                (SELECT job FROM resume WHERE revision=? AND expiry>?)""",(self.revision,time.time()))
            db.execute("UPDATE jobs SET state='interrupted',input=NULL,reason='Worker restarted' WHERE state='running'")

    def pin(self,job,snapshot,expiry,revision,*,reset=None):
        raw = json.dumps(snapshot,separators=(",",":")).encode()
        encoded = gzip.compress(raw,compresslevel=1,mtime=0)
        self.pin_packed(job,encoded,expiry,revision,reset=reset)
        return raw

    def pin_packed(self,job,encoded,expiry,revision,*,reset=None):
        digest = hashlib.sha256(encoded).hexdigest()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if reset is not None:
                # The new prices and the cleared traversal must survive a
                # crash together. Never resume old offsets on a new domain.
                changed=db.execute("UPDATE jobs SET result=? WHERE id=? AND state='running'",
                                   (json.dumps(reset,allow_nan=False),job))
                if not changed.rowcount:
                    raise InterruptedError()
            db.execute("INSERT OR IGNORE INTO snapshots VALUES(?,?,?)",(digest,expiry,encoded))
            db.execute("""INSERT OR REPLACE INTO resume SELECT id,input,?,?,? FROM jobs
                       WHERE id=? AND state='running'""",(digest,expiry,revision,job))

    def resume(self,owner,job):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""SELECT r.input,r.digest,r.expiry,r.revision,j.result FROM jobs j
                JOIN resume r ON j.id=r.job WHERE j.owner=? AND j.id=? AND j.state IN ('interrupted','cancelled')
                AND r.expiry>? AND r.revision=?""",(owner,job,time.time(),self.revision)).fetchone()
            if not row:
                raise ValueError("Search unavailable or prices expired")
            self.check_queue(db,owner)
            new = secrets.token_hex(16)
            # A user-requested continuation gets a new CPU time window.
            # Automatic queue turns keep the original cumulative deadline.
            checkpoint=json.loads(row["result"])
            checkpoint["elapsedSeconds"]=0
            checkpoint.pop("restarted",None)
            db.execute("INSERT INTO jobs VALUES (?,?,?,'queued',?,?,NULL)",
                       (new,owner,time.time(),row["input"],json.dumps(checkpoint)))
            db.execute("UPDATE resume SET job=? WHERE job=?",(new,job))
        self.wake.set()
        return new

    def pinned(self,job):
        raw = self.pinned_bytes(job)
        return json.loads(raw) if raw is not None else None

    def pinned_bytes(self, job):
        with self.connect() as db:
            row = db.execute("""SELECT s.data,r.expiry,r.revision FROM resume r JOIN snapshots s ON s.digest=r.digest
                             WHERE r.job=?""",(job,)).fetchone()
        if row:
            if row["expiry"]<=time.time() or row["revision"]!=self.revision:
                raise TimeoutError("Search version changed or auction prices expired")
            return gzip.decompress(row["data"])

    def check_queue(self,db,owner,*,replay=False):
        if db.execute("SELECT id FROM jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone():
            raise OverflowError("You already have an active search")
        if not replay and db.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]>=12:
            raise OverflowError("Search queue is full")

    def cleanup(self):
        with self.connect() as db:
            now = time.time()
            db.execute("DELETE FROM resume WHERE expiry<=? OR revision!=?",(now,self.revision))
            db.execute("DELETE FROM snapshots WHERE expiry<=? OR digest NOT IN (SELECT digest FROM resume)",(now,))
            db.execute("DELETE FROM fights WHERE created<?",(now-86400,))
            db.execute("DELETE FROM saved WHERE job NOT IN (SELECT id FROM jobs)")
            db.execute("DELETE FROM weights WHERE created<?",(now-7*86400,))
            db.execute("DELETE FROM completed_loot WHERE until<=?",(now,))
            db.execute("DELETE FROM jobs WHERE created<? AND state NOT IN ('running','queued')",(now-7*86400,))

    def result_key(self,body,prices):
        # Auction inputs require a live snapshot, even for a zero budget.
        if not self.revision or (body.get("source")!="loot" and not prices):
            return None
        payload=json.dumps([self.revision,prices,{k:v for k,v in body.items() if k!="houseUntil"}],sort_keys=True,allow_nan=False,separators=(",",":"))
        return hashlib.sha256(payload.encode()).hexdigest()

    def add(self,owner,body):
        prices=None
        if body.get("source") in ("market","combined") and body.get("house"):
            prices=LiveMarket(self.path.parent).recent_digest(body["house"],body.get("enhanced",False))
        key=self.result_key(body,prices)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM jobs WHERE created<? AND state NOT IN ('running','queued')",(time.time()-7*86400,))
            job = secrets.token_hex(16)
            now=time.time()
            cached=key and db.execute("""SELECT j.result FROM completed_loot c JOIN jobs j ON c.job=j.id
                WHERE c.owner=? AND j.owner=c.owner AND c.digest=? AND c.until>? AND j.state='done'""",
                (owner,key,now)).fetchone()
            # A fully enumerated small loot preview has already paid for both
            # engines. Only the same owner, revision and identical inputs qualify.
            if not cached and key and body.get("source")=="loot" and body.get("mode")=="full":
                quick=self.result_key(dict(body,mode="quick"),None)
                cached=db.execute("""SELECT j.result FROM completed_loot c JOIN jobs j ON c.job=j.id
                    WHERE c.owner=? AND j.owner=c.owner AND c.digest=? AND c.until>? AND j.state='done'
                    AND json_extract(j.result,'$.directSearch')=1
                    AND json_extract(j.result,'$.domainExhausted')=1
                    AND json_extract(j.result,'$.iterations')=750
                    AND CAST(json_extract(j.result,'$.domainSize') AS INTEGER) BETWEEN 1 AND 24""",
                    (owner,quick,now)).fetchone()
            self.check_queue(db,owner,replay=bool(cached))
            if cached:
                result=json.loads(cached["result"])
                if body.get("mode")=="full" and result.get("mode")=="quick":
                    result.update(mode="full",cursor=result["domainSize"],
                                  quickComparison={k:result[k] for k in ("bestDps","bestValue","scored")})
                result.update(resultReused=True,elapsedSeconds=0)
                db.execute("INSERT INTO jobs VALUES (?,?,?,'done',NULL,?,NULL)",
                           (job,owner,now,json.dumps(result)))
                return job
            db.execute("INSERT INTO jobs VALUES (?,?,?,'queued',?,'{}',NULL)",
                       (job,owner,now,json.dumps(body,allow_nan=False)))
        self.wake.set()
        return job

    def compare_rotations(self, owner, body, ids):
        # Finished jobs deliberately discard the profile. Revalidate the submitted
        # original, and take gear and policy exclusively from this owner's receipts.
        if not isinstance(ids, list) or len(ids) != 2 or "combatPolicy" in body:
            raise ValueError("Invalid pair")
        # A plain receipt still denotes maximum DPS. Older servers reject
        # structured value requests instead of silently replaying maximum DPS.
        selections = []
        for ref in ids:
            if isinstance(ref, dict) and set(ref) == {"id", "goal"} and ref["goal"] == "bestValue":
                key, goal = ref["id"], "bestValue"
            else:
                key, goal = ref, "bestDps"
            if not isinstance(key, str) or len(key) != 32 or (key, goal) in selections:
                raise ValueError("Invalid pair")
            selections.append((key, goal))
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.check_queue(db, owner)
            pair = []
            for key, goal in selections:
                row = db.execute("""SELECT result FROM jobs WHERE id=? AND owner=?
                    AND state='done' AND json_extract(result,'$.rotationComparison') IS NULL AND created>?""", (key, owner, time.time()-7*86400)).fetchone()
                result = json.loads(row[0]) if row else {}
                if (not body.get("comparisonKey") or result.get("comparisonKey") != body["comparisonKey"]
                        or result.get("revision") != self.revision or not result.get(goal)):
                    raise ValueError("Incompatible searches")
                pair.append(dict(policy=result.get("combatPolicy"), primary=result.get("primary"),
                                 changes=result[goal]["changes"]))
            job = secrets.token_hex(16)
            db.execute("INSERT INTO jobs VALUES (?,?,?,'queued',?,?,NULL)",
                       (job, owner, time.time(), json.dumps(dict(body, rotationPair=pair), allow_nan=False),
                        json.dumps(dict(rotationComparison=True))))
        self.wake.set()
        return job

    def library(self,owner,job=None,label=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            cutoff = time.time()-7*86400
            sql = """SELECT j.id,s.label,j.created,j.result FROM jobs j JOIN saved s ON j.id=s.job
                     WHERE owner=? AND created>? ORDER BY created DESC"""
            if job is not None:
                if not isinstance(job,str) or not db.execute(
                        "SELECT 1 FROM jobs WHERE id=? AND owner=? AND state='done' AND json_extract(result,'$.rotationComparison') IS NULL AND created>?",
                        (job,owner,cutoff)).fetchone():
                    raise ValueError("Search not found")
                if label is None:
                    db.execute("DELETE FROM saved WHERE job=?",(job,))
                else:
                    if not isinstance(label,str) or not label.strip() or len(label)>48:
                        raise ValueError("Invalid name")
                    if len(db.execute(sql,(owner,cutoff)).fetchall())>=6:
                        raise ValueError("Six saved searches maximum")
                    db.execute("INSERT OR REPLACE INTO saved VALUES (?,?)",(job,label.strip()))
            result = []
            for row in db.execute(sql,(owner,cutoff)):
                data = json.loads(row["result"])
                result.append(dict(id=row["id"],label=row["label"],created=row["created"],
                    **{k:data.get(k) for k in ("engineRevision","effectRevision","profileKey","scenarioKey","baselineDps",
                                               "bestDps","manualBags","bankImport","marketUpdated","slots","budgetCopper")}))
            return result

    def latest(self,owner):
        with self.connect() as db:
            row=db.execute("SELECT id FROM jobs WHERE owner=? AND json_extract(result,'$.rotationComparison') IS NULL AND created>? ORDER BY created DESC LIMIT 1",
                           (owner,time.time()-7*86400)).fetchone()
            return row[0] if row else None

    def get(self,job,owner):
        with self.connect() as db:
            row = db.execute("SELECT state,result,reason,created FROM jobs WHERE id=? AND owner=?",(job,owner)).fetchone()
            if row:
                ahead = 0
                if row["state"]=="queued":
                    ordered = db.execute(f"""SELECT id FROM jobs WHERE state IN ('queued','running')
                        ORDER BY state='queued', {QUEUE_ORDER}""")
                    ahead = next((i for i,r in enumerate(ordered) if r[0]==job),0)
                can_resume = row["state"] in ("cancelled","interrupted") and bool(db.execute(
                    "SELECT 1 FROM resume WHERE job=? AND expiry>? AND revision=?",(job,time.time(),self.revision)).fetchone())
                result=json.loads(row["result"])
                provisional=result.pop("provisional",None)
                if provisional and row["state"]=="running":
                    result.update(provisional)
                wait = self.wait_seconds(ahead)
                if wait:
                    result["waitSeconds"] = wait
                return dict(id=job,canResume=can_resume,state=row["state"],reason=row["reason"],ahead=ahead,**result)

    def stop(self,job,owner):
        with self.connect() as db:
            db.execute("UPDATE jobs SET state='cancelled',input=NULL WHERE id=? AND owner=? AND state IN ('queued','running')",
                       (job,owner))

    def finish(self,job,state,reason=None,*,prices=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if state=="done":
                row=db.execute("SELECT owner,input,result FROM jobs WHERE id=? AND state='running'",(job,)).fetchone()
                if row:
                    key=self.result_key(json.loads(row["input"]),prices)
                    result=json.loads(row["result"])
                    if (key and result.get("revision")==self.revision and result.get("stage")=="done"
                            and not any((result.get(k) or {}).get("unavailable") for k in ("native","nativeValue"))):
                        until=min(time.time()+3600,result.get("expiresAt",0))
                        db.execute("INSERT OR REPLACE INTO completed_loot VALUES (?,?,?,?)",
                                   (row["owner"],key,job,until))
            updated = db.execute("UPDATE jobs SET state=?,input=NULL,reason=? WHERE id=? AND state='running'",(state,reason,job))

            if updated.rowcount and state in ("done","error"):
                db.execute("DELETE FROM resume WHERE job=?",(job,))

    def checkpoint(self,job,result):
        with self.connect() as db:
            cur=db.execute("UPDATE jobs SET result=? WHERE id=? AND state='running'",(json.dumps(result,allow_nan=False),job))
            if not cur.rowcount:
                raise InterruptedError()

    def yield_turn(self,job):
        # Called only after committing a complete enumeration window. Give
        # one short request the next turn even when the long job has aged.
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM drain WHERE revision=?",(self.revision,)).fetchone():
                return False
            short=db.execute("""SELECT id FROM jobs WHERE state='queued'
                AND json_extract(input,'$.mode')='quick'
                AND json_array_length(input,'$.slots') BETWEEN 1 AND 2
                ORDER BY created,rowid LIMIT 1""").fetchone()
            if not short:
                return False
            changed=db.execute("""UPDATE jobs SET state='queued' WHERE id=? AND state='running'
                AND json_extract(input,'$.mode')='full' AND id IN
                (SELECT job FROM resume WHERE revision=? AND expiry>?)""",(job,self.revision,time.time()))
            if not changed.rowcount:
                return False
            db.execute("UPDATE jobs SET result=json_set(result,'$.nextTurn',1) WHERE id=?",(short[0],))
            return True

    def idle(self):
        with self.connect() as db:
            return not db.execute("""SELECT 1 FROM jobs WHERE state IN ('queued','running')
                UNION ALL SELECT 1 FROM drain WHERE revision=? LIMIT 1""",(self.revision,)).fetchone()

    def take(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.revision and db.execute("SELECT 1 FROM drain WHERE revision=?",(self.revision,)).fetchone():
                return None
            row = db.execute(f"SELECT id FROM jobs WHERE state='queued' ORDER BY {QUEUE_ORDER} LIMIT 1").fetchone()
            if row:
                db.execute("UPDATE jobs SET state='running' WHERE id=?",(row[0],))
                return row[0]


class WeightCache:
    def __init__(self,jobs,owner,release):
        self.jobs,self.owner,self.release = jobs,owner,release

    def get_weights(self,digest):
        with self.jobs.connect() as db:
            row=db.execute("SELECT result FROM weights WHERE owner=? AND digest=? AND created>?",
                           (self.owner,self.release+digest,time.time()-7*86400)).fetchone()
            return json.loads(row[0]) if row else None

    def put_weights(self,digest,rows):
        with self.jobs.connect() as db:
            db.execute("DELETE FROM saved WHERE job NOT IN (SELECT id FROM jobs)")
            db.execute("DELETE FROM weights WHERE created<?",(time.time()-7*86400,))
            db.execute("INSERT OR REPLACE INTO weights VALUES(?,?,?,?)",(self.owner,self.release+digest,
                       time.time(),json.dumps(rows,allow_nan=False)))


    def get_fights(self,keys):
        if not keys:
            return {}
        with self.jobs.connect() as db:
            marks = ",".join("?" for _ in keys)
            rows = db.execute(f"""SELECT digest,samples FROM fights WHERE owner=? AND created>?
                               AND digest IN ({marks})""",(self.owner,time.time()-86400,*(self.release+k for k in keys)))
            return {k[len(self.release):]:list(struct.unpack("<%dd"%(len(data)//8),data)) for k,data in rows}

    def put_fights(self,samples):
        with self.jobs.connect() as db:
            now = time.time()
            db.executemany("INSERT OR REPLACE INTO fights VALUES (?,?,?,?)",
                [(self.owner,self.release+k,now,struct.pack("<%dd"%len(v),*v)) for k,v in samples.items()])
            db.execute("""DELETE FROM fights WHERE rowid IN
                (SELECT rowid FROM fights ORDER BY created DESC,rowid DESC LIMIT -1 OFFSET 8192)""")

def purchases_current(result,original,current):
    # Equipment and commodity auction IDs belong to separate namespaces.
    for field in ("auctions","commodities"):
        ids={line["id"] for label in ("bestDps","bestValue")
             for line in (result.get(label) or {}).get("purchases",[])
             if bool(line.get("enhancement")) == (field=="commodities")}
        if not ids:
            continue
        def selected(snapshot):
            return [(row["id"],row["item"],row["quantity"],row.get("buyout"),row.get("unit_price"))
                    for row in snapshot.get(field,[]) if row["id"] in ids]
        old,new=selected(original),selected(current)
        if len(old)!=len(ids) or len(new)!=len(ids) or sorted(old,key=lambda x:x[0])!=sorted(new,key=lambda x:x[0]):
            return False
    return True


def ordinary_catalog(catalog):
    # The legacy combat binary cannot equip these new items.
    effects = raid_engine.raid_effects()
    for item in effects["items"] + effects["owned"]:
        catalog.items.pop(item["id"], None)
    return catalog


def combat_source(bundle,market,owner,jobs):
    binary = auction_executable(bundle) if market and bundle!=raid_engine.BUNDLE else bundle/"score"
    scope = jobs.revision+bundle.name
    if binary.name=="score-auction":
        scope += ":auction-v1:"
    return binary,WeightCache(jobs,owner,scope)


def work(job,prepared=None,shelf=None):
    if search_turn(job,prepared,shelf):
        # Release the old price book before restoring the new one. Combat
        # samples remain scoped to owner, engine, profile, gear and scenario.
        search_turn(job,prepared,None)


def score_rotation_pair(engine, catalog, body, cache):
    # A fresh seed avoids selecting winners and assessing them on the same samples.
    iterations = 750
    counts = dict(batches=0, simulationFights=0, cacheHits=0)
    rows = []
    first = body["rotationPair"][0]
    for entry in body["rotationPair"]:
        # Same seed, input profile and ordered gear pair for both rows.
        if rows and entry["policy"] == first["policy"] and entry["primary"] == first["primary"]:
            rows.append(rows[0])
            continue
        profile = import_request(body["profile"])
        if entry["policy"] is not None:
            compile_policy(profile, entry["policy"])
        _, player = combat_player(profile, catalog, entry["primary"], iterations, 7641293)
        gears = []
        for candidate in body["rotationPair"]:
            items = list(player.original)
            for change in candidate["changes"]:
                items[SLOTS.index(change["slot"])] = Worn.from_item(change["item"])
            gears.append(tuple(items))
        samples = Battles(engine, player, cache, counts).measure(gears, iterations)
        delta = [b-a for a,b in zip(*samples, strict=True)]
        if len(delta) != iterations:
            raise ValueError("Incomplete simulation samples")
        rows.append(dict(dps=list(map(statistics.mean, samples)), delta=statistics.mean(delta),
                         se=statistics.stdev(delta)/math.sqrt(iterations)))
    return dict(rotationComparison=True, rows=rows, iterations=iterations, **counts)


def search_turn(job,prepared,shelf):
    state = Path(os.environ["FOREVER_STATE"])
    revision = (HERE/"REVISION").read_text().strip()
    jobs = Jobs(state,revision)
    with jobs.connect() as db:
        row=db.execute("SELECT input,owner,result FROM jobs WHERE id=? AND state='running'",(job,)).fetchone()
    if not row:
        return
    try:
        body = json.loads(row["input"])
        previous = json.loads(row["result"])
        if "rotationPair" in body:
            raid = raid_engine.required(body)
            bundle = raid_engine.BUNDLE if raid else HERE/"reference-engine"
            if prepared:
                catalog = prepared[int(raid)]
            else:
                catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
                if raid:
                    catalog = raid_engine.combat_catalog(bundle, catalog)
                else:
                    ordinary_catalog(catalog)
            binary, cache = combat_source(bundle, body["source"] == "market", row["owner"], jobs)
            with CombatPool(binary) as engine:
                jobs.checkpoint(job, score_rotation_pair(engine, catalog, body, cache))
            jobs.finish(job, "done")
            return
        house = body["house"]
        enhanced = body.get("enhanced",False)
        prices=ready=None
        encoded = jobs.pinned_bytes(job)
        snap = json.loads(encoded) if encoded is not None else None
        source = body.get("source","market")
        if not snap and source=="loot":
            snap = dict(auctions=[],faction=3,searchExpiry=time.time()+86400)
            encoded = jobs.pin(job,snap,expiry(snap),revision)
        if not snap:
            if previous.get("marketUpdated"):
                raise TimeoutError("Original auction snapshot expired")
            jobs.checkpoint(job,dict(stage="market"))
            market = LiveMarket(state)
            # Reuse the server-validated directory only within its original TTL.
            if body.get("houseUntil",0)>time.time():
                market.directory={house:{"faction":body["houseFaction"]}}
                market.directory_expires=body["houseUntil"]
            faction = market.houses()[house]["faction"]
            if shelf:
                ready=shelf.take((house,enhanced,raid_engine.required(body)))
            if ready and ready.meta["faction"]==faction:
                snap,prices=ready.meta,ready.digest
                jobs.pin_packed(job,ready.packed,expiry(snap),revision)
            else:
                ready=None
                snap = market.snapshot(house,enhanced)
                prices=market.price_digest
                snap["faction"] = faction
                encoded = jobs.pin(job,snap,expiry(snap),revision)
        faction = snap["faction"]
        expires = expiry(snap)
        catalog = prepared[0] if prepared else MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
        bundle = HERE/"reference-engine"
        if raid_engine.required(body):
            bundle = raid_engine.BUNDLE
            catalog = prepared[1] if prepared else raid_engine.combat_catalog(bundle, catalog)
        elif not prepared:
            ordinary_catalog(catalog)
        book = ready.book if ready else market_book(snap,catalog,enhanced,encoded=encoded)
        del encoded
        if source!="market":
            add_drops(book,body["locations"],PlayerGear(body["profile"],catalog).faction,
                      random_properties=body.get("randomProperties",False))
        book.inventory = body.get("owned",[])
        meta = dict(manualBags=body.get("manualBags",False),bankImport=body.get("bankImport",False),
                    randomProperties=body.get("randomProperties",False),inventoryCount=len(book.inventory),inventorySkipped=body.get("skipped",0),source=source,locations=body.get("locations",[]),house=house,
                    region=snap.get("region"),ruleset=snap.get("ruleset"),marketUpdated=snap.get("updated"),
                    commodityUpdated=snap.get("commodityUpdated"),enhanced=enhanced,expiresAt=expires,
                    totalListings=ready.count if ready else len(snap["auctions"]),marketIndexReused=bool(ready),revision=revision)
        if body.get("comparisonKey"):
            meta.update(comparisonKey=body["comparisonKey"],combatPolicy=body.get("combatPolicy"))
        if bundle != raid_engine.BUNDLE and (rates := effect_revision(bundle)):
            meta["effectRevision"] = rates
        del snap
        turn_start=time.monotonic()
        carry=previous.get("repriced") and "earlyCursor" not in previous
        def receipt(result):
            saved={**result,**meta}
            if previous.get("restarted"):
                saved["restarted"]=1
            if previous.get("repriced"):
                saved["repriced"]=True
            if carry:
                for key in ("elapsedSeconds","simulationFights","cacheHits"):
                    saved[key]=previous.get(key,0)+result.get(key,0)
            return saved

        def publish(result):
            # A completed traversal still needs authoritative cost validation.
            if result["stage"]!="done":
                jobs.checkpoint(job,receipt(result))
            if (body["mode"]=="full" and result["stage"]=="simulate"
                    and int(result.get("cursor",0))>int(previous.get("cursor",0))
                    and int(result["cursor"])<int(result["domainSize"])
                    and time.monotonic()-turn_start>=20 and jobs.yield_turn(job)):
                raise InterruptedError()
            if time.time()>=expires:
                raise TimeoutError("Auction prices expired")
        binary,cache = combat_source(bundle,source=="market",row["owner"],jobs)
        with CombatPool(binary) as engine:
            result = run(engine,body["profile"],catalog,book,faction,body["budget"],body["slots"],body["mode"],publish=publish,
                weight_cache=cache,set_bundle=bundle,direct_small=True,
                primary=body.get("primary"),
                comparisons=body.get("comparisons",[]),resume=previous if "earlyCursor" in previous else None)
        if source!="loot" and (not prices or prices!=LiveMarket(state).recent_digest(house,enhanced)):
            live=LiveMarket(state)
            current=live.snapshot(house,enhanced)
            if live.houses()[house]["faction"]!=faction:
                jobs.checkpoint(job,dict(stage="market"))
                raise ValueError("Auction house changed. Run the search again.")
            prices=live.price_digest
            original=jobs.pinned(job)
            # Even unchanged leaders can lose to a new or discounted lot.
            # Compare both namespaces, including quantities and modifiers.
            if any(original.get(k)!=current.get(k) for k in ("auctions","commodities")):
                if previous.get("repriced"):
                    jobs.checkpoint(job,dict(stage="market"))
                    if not purchases_current(result,original,current):
                        raise ValueError("Auction offers changed again. Run the search again.")
                    raise ValueError("Auction prices changed again. Run the search again.")
                reset=dict(stage="market",repriced=True,elapsedSeconds=result["elapsedSeconds"],
                           simulationFights=result["simulationFights"],cacheHits=result["cacheHits"])
                current["faction"]=faction
                del original
                jobs.pin(job,current,expiry(current),revision,reset=reset)
                return True
            meta.update(marketUpdated=current.get("updated"),commodityUpdated=current.get("commodityUpdated"),
                        expiresAt=expiry(current))
            del original,current
        checks=native_checks(body,catalog,book,result)
        if time.time()>=meta["expiresAt"]:
            raise TimeoutError("Auction prices expired")
        jobs.checkpoint(job,receipt(dict(result,**checks)))
        jobs.finish(job,"done",prices=prices)
    except InterruptedError:
        pass
    except TimeoutError as e:
        jobs.finish(job,"interrupted",str(e))
    except Exception as e:
        jobs.finish(job,"error",str(e)[:360])


def native_profile(player,*,allow_creature=False):
    from mob_placements import matches_encounter
    # A class alone does not distinguish e.g. Fire and Frost. Only show a
    # separate native control for a known specialization, talent layout and
    # encounter. Never feed an uploaded APL to the other simulator.
    talents = player.player.get("talentsString")
    if not talents:
        return None
    matches = []
    for name,control in demos().items():
        public = control["raid"]["parties"][0]["players"][0]
        if (player.spec in public and public.get("talentsString")==talents
                and (player.request["encounter"]==control["encounter"] or
                     allow_creature and matches_encounter(player.request["encounter"],control["encounter"]))):
            matches.append(name)
    return matches[0] if len(matches)==1 else None


def native_checks(body,catalog,book,result):
    if body.get("source","market")=="market" or body.get("primary") or "combatPolicy" in body:
        return {}
    from native_loot import compare
    player = PlayerGear(body["profile"],catalog)
    default_spec = native_profile(player)
    checks = {}
    for goal,field in (("bestDps","native"),("bestValue","nativeValue")):
        winner = result.get(goal)
        if not winner or not winner["changes"]:
            continue
        spec = default_spec
        if not spec:
            # Relax only the target type and only for a single conditional
            # piece. Other changes still need the exact original encounter.
            swaps = winner["changes"]
            if len(swaps)!=1 or not catalog.items.get(swaps[0]["item"].get("id"),{}).get("mobTypes"):
                continue
            spec = native_profile(player,allow_creature=True)
            if not spec:
                continue
        if goal=="bestValue" and winner==result["bestDps"]:
            checks[field] = checks["native"]
            continue
        try:
            checks[field] = compare(HERE/"engine",spec,player,book,winner["changes"],
                                    winner=winner,budget=body["budget"],slots=body.get("slots"))
        except ValueError:
            checks[field] = dict(unsupported=True)
        except (OSError,RuntimeError):
            # Failure of the secondary engine must not discard the primary run.
            checks[field] = dict(unsupported=True,unavailable=True)
    return checks


def expiry(snap):
    if "searchExpiry" in snap:
        return snap["searchExpiry"]
    return min(price_expiry(snap[k]) for k in ("updated","commodityUpdated") if k in snap)


def report_search(state, seconds, total=None):
    # No owner, input, character, job ID or exception text in service logs.
    print(json.dumps(dict(event="gear_search", game="forever", state=state,
                          activeMs=round(1000*seconds),
                          totalMs=None if total is None else round(1000*max(0,total)))),
          file=sys.stderr, flush=True)


def warm_worker(data,prepared):
    body = data["body"]
    raid = raid_engine.required(body)
    bundle = raid_engine.BUNDLE if raid else HERE/"reference-engine"
    jobs = Jobs(Path(os.environ["FOREVER_STATE"]),(HERE/"REVISION").read_text().strip())
    if not jobs.idle():
        return
    binary,cache = combat_source(bundle,True,data["owner"],jobs)
    with CombatPool(binary) as engine:
        fights = precalculate(engine,body["profile"],prepared[int(raid)],body["primary"],cache,body["weapons"])
        print(json.dumps(dict(event="auction_calibration",fights=fights)),flush=True)


def warm_standby(jobs,proc,lease):
    # Reuse the disposable standby and its existing combat pool. Interrupt
    # the whole private process group, including the two scoring children.
    payload = (json.dumps(dict(owner=lease["owner"],body=lease["body"]),allow_nan=False)+"\n").encode()
    try:
        while jobs.calibration.allowed(lease) and jobs.idle():
            try:
                proc.communicate(payload,timeout=.1)
                return
            except subprocess.TimeoutExpired:
                payload = None
    finally:
        jobs.calibration.finish(lease)
        if proc.poll() is None:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()


def refresh_standby(jobs,proc,key):
    # The standby acknowledges one public command at a time. A private job
    # never queues behind a slow network read or an unresponsive provider.
    try:
        proc.stdin.write((json.dumps({"refresh":key})+"\n").encode())
        proc.stdin.flush()
        while True:
            if select.select([proc.stdout],[],[],.15)[0]:
                status=proc.stdout.readline().strip()
                if status in (b"ready",b"failed"):
                    path=LiveMarket(jobs.path.parent).snapshot_path(*key[:2])
                    jobs.hot.checked(key,path,status==b"ready")
                    print(json.dumps(dict(event="auction_market",state=status.decode(),house=key[0])),flush=True)
                    return proc
                break
            if jobs.wake.is_set():
                break
    except BrokenPipeError:
        pass
    if proc.poll() is None:
        proc.kill()
    proc.wait()
    return None


def supervise(jobs):
    cleanup_at = 0
    standby = None
    while True:
        if time.monotonic()>=cleanup_at:
            jobs.cleanup()
            cleanup_at = time.monotonic()+300
        jobs.wake.clear()
        job = jobs.take()
        if not job:
            # One disposable process. No job input or player data in standby.
            if standby is None or standby.poll() is not None:
                standby=subprocess.Popen([sys.executable,__file__,"--standby"],stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE,start_new_session=True)
                jobs.hot.reset()
            lease = jobs.calibration.take()
            if lease:
                warm_standby(jobs,standby,lease)
                standby = None
                continue
            key=jobs.hot.due(time.monotonic())
            if key and jobs.idle():
                standby=refresh_standby(jobs,standby,key)
                continue
            jobs.wake.wait(1)
            continue
        jobs.started = last_progress = time.monotonic()
        next_check = last_progress + 30
        previous = None
        warned = False
        proc,standby=standby,None
        if proc is not None and proc.poll() is None:
            try:
                with proc.stdin:
                    proc.stdin.write((job+"\n").encode())
            except BrokenPipeError:
                proc.wait()
                proc=None
        else:
            proc=None
        if proc is None:
            proc=subprocess.Popen([sys.executable,__file__,job],start_new_session=True)
        with jobs.connect() as db:
            elapsed=db.execute("SELECT json_extract(result,'$.elapsedSeconds') FROM jobs WHERE id=?",(job,)).fetchone()[0]
        deadline=time.monotonic()+6*3600-(elapsed or 0)
        while proc.poll() is None:
            try:
                proc.wait(timeout=.4)
                break
            except subprocess.TimeoutExpired:
                pass
            with jobs.connect() as db:
                state = db.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()[0]
            now = time.monotonic()
            if now >= next_check and state == "running":
                next_check = now + 30
                with jobs.connect() as db:
                    marker = db.execute("""SELECT json_extract(result,'$.stage'),
                        json_extract(result,'$.elapsedSeconds') FROM jobs WHERE id=?""", (job,)).fetchone()
                if marker and tuple(marker) != previous:
                    previous, last_progress, warned = tuple(marker), now, False
                elif not warned and now-last_progress >= 120:
                    report_search("stalled", now-jobs.started)
                    warned = True
            if state not in ACTIVE or now>=deadline:
                if state in ACTIVE:
                    jobs.finish(job,"interrupted","Time limit reached")
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                proc.wait()
        jobs.finish(job,"error","Combat worker exited before completing")
        seconds = time.monotonic()-jobs.started
        jobs.started = None
        with jobs.connect() as db:
            final = db.execute("SELECT state,created FROM jobs WHERE id=?", (job,)).fetchone()
        if final:
            if final[0] == "done":
                jobs.recent_seconds = (*jobs.recent_seconds[-29:], seconds)
            report_search(final[0], seconds, time.time()-final[1])


if __name__=="__main__":
    require_library()
    if sys.argv[1]=="--standby":
        base=MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
        raid=raid_engine.combat_catalog(raid_engine.BUNDLE,base)
        ordinary_catalog(base)
        with pin_catalog(base), pin_catalog(raid):
            shelf=MarketShelf(LiveMarket(os.environ["FOREVER_STATE"]),(base,raid))
            while True:
                job=sys.stdin.readline().strip()
                if not job.startswith("{") or "refresh" not in (cmd:=json.loads(job)):
                    break
                try:
                    shelf.refresh(tuple(cmd["refresh"]))
                    print("ready",flush=True)
                except Exception:
                    print("failed",flush=True)
            # stdout was the acknowledgement pipe. Private work only logs
            # aggregate diagnostics to the container's normal error stream.
            sys.stdout=sys.stderr
            if job.startswith("{"):
                try:
                    warm_worker(json.loads(job),(base,raid))
                except Exception:
                    # No profile, token or engine error text in service logs.
                    print('{"event":"auction_calibration_failed"}',flush=True)
            elif job:
                work(job,(base,raid),shelf)
    else:
        work(sys.argv[1])
