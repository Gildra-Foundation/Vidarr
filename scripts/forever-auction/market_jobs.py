"""Durable private jobs and one interruptible combat worker on the dev site."""
from contextlib import contextmanager
import gzip
import json
import os
from pathlib import Path
import secrets
import signal
import sqlite3
import subprocess
import sys
import time

from auctions import Buyouts, COPPER_PER_GOLD
from live_market import LiveMarket, price_expiry
from market_search import import_request, permitted_market, run
from player_gear import PlayerGear
from reference_calibrate import CONTROLS, Reference
from variants import MarketCatalog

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
    if type(house) is not int or house not in houses:
        raise ValueError("Select an auction house")
    if type(budget) is not int or not 0<=budget<=10_000_000 or mode not in ("quick","full"):
        raise ValueError("Select a search mode and a whole-gold budget from 0 to 10,000,000")
    slots = body.get("slots")
    if slots is not None and (not isinstance(slots,list) or not slots or
          any(type(x) is not int or not 0<=x<17 for x in slots) or len(set(slots))!=len(slots)):
        raise ValueError("Invalid equipment slots")
    demo,profile = body.get("demo"),body.get("profile")
    if (demo is None)==(profile is None):
        raise ValueError("Choose one example or upload your own WoWSims JSON")
    if demo is not None:
        if not isinstance(demo,str) or demo not in demos():
            raise ValueError("Unknown example character")
        profile = demos()[demo]
    if not isinstance(profile,dict):
        raise ValueError("Expected a WoWSims JSON profile")
    try:
        req = import_request(profile)
        player = PlayerGear(req,catalog)
        p = player.player
        if p.get("database") or p.get("level",60)!=60 or len(req["encounter"]["targets"])>10:
            raise ValueError("Use a level-60 profile, the standard item database and up to ten targets")
        if not 0 <= req["encounter"].get("durationVariation",0) <= req["encounter"]["duration"]:
            raise ValueError("Invalid encounter duration variation")
        permitted_market(player.faction,houses[house]["faction"])
    except (IndexError,KeyError,AttributeError,TypeError) as e:
        raise ValueError("Incomplete WoWSims player, equipment or encounter") from e
    return dict(house=house,budget=budget*COPPER_PER_GOLD,mode=mode,slots=slots,profile=req)


class Jobs:
    def __init__(self,state,revision=None):
        self.revision=revision
        self.path = Path(state)/"jobs.sqlite"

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
            db.execute("CREATE TABLE IF NOT EXISTS drain(revision TEXT PRIMARY KEY)")
            db.execute("DELETE FROM drain WHERE revision=?",(self.revision,))
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT NOT NULL, created REAL NOT NULL,
                       state TEXT NOT NULL, input TEXT, result TEXT NOT NULL, reason TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS weights(owner TEXT NOT NULL, digest TEXT NOT NULL, created REAL NOT NULL,
                       result TEXT NOT NULL, PRIMARY KEY(owner,digest))""")
            db.execute("UPDATE jobs SET state='interrupted',input=NULL,reason='Worker restarted' WHERE state='running'")

    def add(self,owner,body):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM jobs WHERE created<? AND state NOT IN ('running','queued')",(time.time()-7*86400,))
            if db.execute("SELECT id FROM jobs WHERE owner=? AND state IN ('queued','running')",(owner,)).fetchone():
                raise OverflowError("You already have an active search")
            if db.execute("SELECT COUNT(*) FROM jobs WHERE state IN ('queued','running')").fetchone()[0]>=12:
                raise OverflowError("Search queue is full")
            job = secrets.token_hex(16)
            db.execute("INSERT INTO jobs VALUES (?,?,?,'queued',?,'{}',NULL)",
                       (job,owner,time.time(),json.dumps(body,allow_nan=False)))
            return job

    def latest(self,owner):
        with self.connect() as db:
            row=db.execute("SELECT id FROM jobs WHERE owner=? AND created>? ORDER BY created DESC LIMIT 1",
                           (owner,time.time()-7*86400)).fetchone()
            return row[0] if row else None

    def get(self,job,owner):
        with self.connect() as db:
            row = db.execute("SELECT state,result,reason,created FROM jobs WHERE id=? AND owner=?",(job,owner)).fetchone()
            if row:
                ahead = db.execute("SELECT COUNT(*) FROM jobs WHERE created<? AND state IN ('queued','running')",
                                   (row["created"],)).fetchone()[0] if row["state"]=="queued" else 0
                return dict(id=job,state=row["state"],reason=row["reason"],ahead=ahead,**json.loads(row["result"]))

    def stop(self,job,owner):
        with self.connect() as db:
            db.execute("UPDATE jobs SET state='cancelled',input=NULL WHERE id=? AND owner=? AND state IN ('queued','running')",
                       (job,owner))

    def finish(self,job,state,reason=None):
        with self.connect() as db:
            db.execute("UPDATE jobs SET state=?,input=NULL,reason=? WHERE id=? AND state='running'",(state,reason,job))

    def checkpoint(self,job,result):
        with self.connect() as db:
            cur=db.execute("UPDATE jobs SET result=? WHERE id=? AND state='running'",(json.dumps(result,allow_nan=False),job))
            if not cur.rowcount:
                raise InterruptedError()

    def take(self):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if self.revision and db.execute("SELECT 1 FROM drain WHERE revision=?",(self.revision,)).fetchone():
                return None
            row = db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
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
            db.execute("DELETE FROM weights WHERE created<?",(time.time()-7*86400,))
            db.execute("INSERT OR REPLACE INTO weights VALUES(?,?,?,?)",(self.owner,self.release+digest,
                       time.time(),json.dumps(rows,allow_nan=False)))


def work(job):
    state = Path(os.environ["FOREVER_STATE"])
    jobs = Jobs(state)
    with jobs.connect() as db:
        row=db.execute("SELECT input,owner FROM jobs WHERE id=? AND state='running'",(job,)).fetchone()
    if not row:
        return
    try:
        body = json.loads(row[0])
        jobs.checkpoint(job,dict(stage="market"))
        market = LiveMarket(state)
        house = body["house"]
        faction = market.houses()[house]["faction"]
        snap = market.snapshot(house)
        catalog = MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
        book = Buyouts(snap["auctions"],catalog.resolve)
        meta = dict(house=house,region=snap["region"],ruleset=snap["ruleset"],marketUpdated=snap["updated"],
                    totalListings=len(snap["auctions"]),revision=(HERE/"REVISION").read_text().strip())
        del snap
        expires = price_expiry(meta["marketUpdated"])
        def publish(result):
            jobs.checkpoint(job,{**result,**meta})
            if time.time()>=expires:
                raise TimeoutError("Auction prices expired")
        with Reference(HERE/"reference-engine/score") as engine:
            run(engine,body["profile"],catalog,book,faction,body["budget"],body["slots"],body["mode"],publish=publish,
                weight_cache=WeightCache(jobs,row["owner"],meta["revision"]))
        jobs.finish(job,"done")
    except InterruptedError:
        pass
    except TimeoutError as e:
        jobs.finish(job,"interrupted",str(e))
    except Exception as e:
        jobs.finish(job,"error",str(e)[:360])


def supervise(jobs):
    while True:
        job = jobs.take()
        if not job:
            time.sleep(.5)
            continue
        proc = subprocess.Popen([sys.executable,__file__,job],start_new_session=True)
        deadline=time.monotonic()+6*3600
        while proc.poll() is None:
            time.sleep(.4)
            with jobs.connect() as db:
                state = db.execute("SELECT state FROM jobs WHERE id=?",(job,)).fetchone()[0]
            if state not in ACTIVE or time.monotonic()>=deadline:
                if state in ACTIVE:
                    jobs.finish(job,"interrupted","Time limit reached")
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                proc.wait()
        jobs.finish(job,"error","Combat worker exited before completing")


if __name__=="__main__":
    work(sys.argv[1])
