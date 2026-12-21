"""Private HTTP interface between the dev web server and the Forever auction worker."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import time
from urllib.error import URLError

from live_market import LiveMarket
from loot_sources import choices
from market_jobs import Jobs, MAX_BODY, demos, supervise, validate
from player_gear import PlayerGear
from variants import MarketCatalog


class MarketServer(ThreadingHTTPServer):
    def service_actions(self):
        # A stopped queue consumer cannot be restarted safely in-process:
        # it may have left a live scoring child and an unfinished transaction.
        # Exit the container and let Jobs.initialize recover interrupted jobs.
        if not self.worker.is_alive():
            raise RuntimeError("Forever auction queue consumer stopped")


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def send_json(self,status,data):
        encoded=json.dumps(data,allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json")
        self.send_header("Cache-Control","private, no-store")
        self.send_header("Content-Length",str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def dispatch(self):
        path = self.path
        service = self.server
        if self.command=="GET" and path=="/health":
            self.send_json(200,dict(ready=service.worker.is_alive(),revision=service.revision,gearCore=service.gear_core))
            return
        owner = self.headers.get("X-Search-Owner","")
        if not re.fullmatch("[0-9a-f]{64}",owner):
            self.send_json(403,dict(error="Missing browser session"))
            return
        try:
            if self.command=="GET" and path=="/options":
                try:
                    houses = list(service.market.houses().values())
                except (OSError,ValueError,RuntimeError):
                    houses = []
                result=dict(houses=houses,saved=service.jobs.library(owner),locations=choices(),profiles=service.profiles,latest=service.jobs.latest(owner))
            elif self.command=="POST" and path=="/jobs":
                size=int(self.headers.get("Content-Length",-1))
                if not 0<size<=MAX_BODY:
                    self.send_json(413,dict(error="Maximum JSON size is 256 KiB"))
                    return
                body=json.loads(self.rfile.read(size))
                if isinstance(body,dict) and ("precalibrate" in body or "cancelCalibration" in body):
                    cancel = "cancelCalibration" in body
                    token = body.pop("cancelCalibration" if cancel else "precalibrate")
                    if not isinstance(token,str) or not re.fullmatch("[0-9a-f]{32}",token):
                        raise ValueError("Invalid calibration token")
                    accepted = False
                    if cancel:
                        service.jobs.calibration.cancel(owner,token)
                    elif service.jobs.idle() and body.get("source")=="market":
                        # Only an accepted profile and a known public house
                        # can schedule a later background price check.
                        params = validate(body,service.catalog,getattr(service.market,"directory",{}))
                        accepted = service.jobs.calibration.request(owner,token,params)
                        if accepted:
                            service.jobs.hot.visit(params,time.monotonic())
                            service.jobs.wake.set()
                    self.send_json(202,dict(preparing=accepted))
                    return
                if isinstance(body,dict) and set(body)=={"savedId","label"}:
                    self.send_json(200,dict(saved=service.jobs.library(owner,body["savedId"],body["label"])))
                    return
                if isinstance(body,dict) and "compareRotations" in body:
                    # Replaying physical gear does not require today's auction prices.
                    house = body.get("house")
                    houses = {house: {"faction": 3}} if type(house) is int else {}
                    params = validate(body, service.catalog, houses)
                    job = service.jobs.compare_rotations(owner, params, body["compareRotations"])
                elif isinstance(body,dict) and set(body)=={"resume"} and isinstance(body["resume"],str):
                    job=service.jobs.resume(owner,body["resume"])
                else:
                    houses={} if isinstance(body,dict) and body.get("source")=="loot" else service.market.houses()
                    params=validate(body,service.catalog,houses)
                    if params["source"]!="loot":
                        params.update(houseUntil=service.market.directory_expires,houseFaction=houses[params["house"]]["faction"])
                    job=service.jobs.add(owner,params)
                    service.jobs.hot.visit(params,time.monotonic())
                self.send_json(202,service.jobs.get(job,owner))
                return
            elif self.command in ("GET","DELETE") and re.fullmatch("/jobs/[0-9a-f]{32}",path):
                job=path.split("/")[-1]
                if self.command=="DELETE":
                    service.jobs.stop(job,owner)
                result=service.jobs.get(job,owner)
                if result is None:
                    self.send_json(404,dict(error="Search not found"))
                    return
            else:
                self.send_json(404,dict(error="Unknown route"))
                return
            self.send_json(200,result)
        except OverflowError as e:
            self.send_json(429,dict(error=str(e)))
        except (ValueError,RecursionError) as e:
            self.send_json(400,dict(error=str(e)[:360]))
        except (TimeoutError,URLError):
            self.send_json(503,dict(error="Blizzard auction data is temporarily unavailable"))
        except (BrokenPipeError,ConnectionResetError):
            return

    do_GET = do_POST = do_DELETE = dispatch


def main():
    from gear_core import require_library
    native = require_library()
    from raid_engine import check_bundle, BUNDLE
    check_bundle(BUNDLE)
    from pair_release import auction_executable, effect_revision
    effect_revision(Path(__file__).with_name("reference-engine"), require_raids=True)
    auction_executable(Path(__file__).with_name("reference-engine"))
    state=Path(os.environ["FOREVER_STATE"])
    revision=Path(__file__).with_name("REVISION").read_text().strip()
    jobs=Jobs(state,revision)
    jobs.initialize()
    local = os.environ.get("VIDARR_LOCAL") == "1"
    server = MarketServer(("127.0.0.1",0) if local else ("0.0.0.0",8192),Handler)
    server.gear_core = native.gear_version()
    server.revision=revision
    server.catalog=MarketCatalog.load(Path(os.environ["FOREVER_DATABASE"]))
    server.profiles=[dict(id=k,faction=PlayerGear(p,server.catalog).faction) for k,p in demos().items()]
    server.jobs, server.market = jobs,LiveMarket(state)
    server.worker=threading.Thread(target=supervise,args=(jobs,),daemon=True)
    server.worker.start()
    if local:
        print(server.server_port, flush=True)
    with server:
        server.serve_forever()


if __name__=="__main__":
    main()
