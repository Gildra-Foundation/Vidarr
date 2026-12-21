"""Read and cache a single version of the official EU Forever Normal auction house."""
import base64
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import zlib
from urllib.error import HTTPError
from urllib.request import Request, urlopen


REGION = "eu"
RULESET = 2
FACTIONS = {"Alliance Auction House":1,"Horde Auction House":2,"Blackwater Auction House":3}
MAX_PRICE_AGE = 2*3600
CHECK_INTERVAL = 180


def price_expiry(timestamp):
    stamp = parsedate_to_datetime(timestamp).timestamp()
    if stamp > time.time()+300:
        raise ValueError("Invalid auction timestamp")
    return stamp+MAX_PRICE_AGE


def fetch(url, headers, data=None):
    req = Request(url,headers=headers,data=data)
    try:
        response = urlopen(req,timeout=35)
    except HTTPError as error:
        if error.code != 304:
            raise
        error.close()
        return None,error.headers
    with response:
        return json.load(response),response.headers


class LiveMarket:
    def __init__(self,state):
        self.state = Path(state)
        self.lock = threading.Lock()
        self.local_file = os.environ.get("VIDARR_FOREVER_MARKET") if os.environ.get("VIDARR_LOCAL") == "1" else None
        self.token = ""
        self.token_expires = self.directory_expires = 0

    def get(self,path,since=None):
        bridge = os.environ.get("VIDARR_TOKEN_SOCKET") if os.environ.get("VIDARR_LOCAL") == "1" else None
        if bridge and time.time() >= self.token_expires:
            import socket
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(35)
                client.connect(bridge)
                with client.makefile("rb") as stream:
                    grant = json.load(stream)
            if not grant.get("access_token") or grant.get("expires_at", 0) <= time.time():
                raise RuntimeError("Blizzard authorization unavailable")
            self.token, self.token_expires = grant["access_token"], grant["expires_at"]
        elif time.time() >= self.token_expires:
            if not os.environ.get("BATTLENET_CLIENT_ID") or not os.environ.get("BATTLENET_CLIENT_SECRET"):
                raise RuntimeError("Missing Blizzard credentials")
            key = os.environ["BATTLENET_CLIENT_ID"] + ":" + os.environ["BATTLENET_CLIENT_SECRET"]
            auth = base64.b64encode(key.encode()).decode()
            result,_ = fetch("https://oauth.battle.net/token",{"Authorization":"Basic "+auth},
                             b"grant_type=client_credentials")
            self.token = result["access_token"]
            self.token_expires = time.time() + max(0,result["expires_in"]-90)
        headers = {"Authorization":"Bearer "+self.token}
        if since:
            headers["If-Modified-Since"] = since
        return fetch(f"https://{REGION}.api.blizzard.com/data/wow/ruleset/{RULESET}/auctions/{path}"
                     f"?namespace=dynamic-forever-{REGION}&locale=en_US",headers)

    def houses(self):
        if self.local_file:
            house = int(os.environ["VIDARR_HOUSE"])
            self.directory_expires = time.time() + 900
            self.directory = {house: dict(id=house, faction=int(os.environ["VIDARR_FACTION"]), name="Local")}
            return self.directory
        with self.lock:
            if time.time()>=self.directory_expires:
                result,_ = self.get("")
                self.directory = {x["id"]:dict(id=x["id"],faction=FACTIONS[x["name"]],name=x["name"])
                                  for x in result["auctions"] if x.get("name") in FACTIONS}
                if not self.directory:
                    raise RuntimeError("Forever auction directory is empty")
                self.directory_expires = time.time()+900
            return self.directory

    def snapshot_path(self,house,enhanced):
        suffix = "-enhanced" if enhanced else ""
        return self.state/f"eu-normal-{house}{suffix}.json.gz"

    def recent_digest(self,house,enhanced):
        if self.local_file:
            with open(self.local_file, "rb") as f:
                return hashlib.file_digest(f, "sha256").hexdigest()
        try:
            with self.snapshot_path(house,enhanced).open("rb") as f:
                if 0<=time.time()-os.fstat(f.fileno()).st_mtime<CHECK_INTERVAL:
                    return hashlib.file_digest(f,"sha256").hexdigest()
        except OSError:
            return None

    def _restore(self,path,house,enhanced):
        try:
            with path.open("rb") as f:
                stat=os.fstat(f.fileno())
                packed=f.read()
            saved=json.loads(gzip.decompress(packed))
            if (not isinstance(saved,dict) or saved.get("house")!=house or saved.get("region")!=REGION
                    or saved.get("ruleset")!=RULESET or ("commodities" in saved)!=enhanced
                    or ("commodityUpdated" in saved)!=enhanced):
                return None
            for field,key in [("auctions","updated")]+([("commodities","commodityUpdated")] if enhanced else []):
                if not isinstance(saved.get(field),list) or not isinstance(saved.get(key),str):
                    return None
                price_expiry(saved[key])
            return saved,stat,hashlib.sha256(packed).hexdigest()
        except (OSError, EOFError, zlib.error, ValueError, TypeError, KeyError, OverflowError):
            return None

    def snapshot(self,house,enhanced=False):
        if self.local_file:
            packed = Path(self.local_file).read_bytes()
            snap = json.loads(gzip.decompress(packed) if packed.startswith(b"\x1f\x8b") else packed)
            if (house not in self.houses() or snap.get("house", house) != house
                    or snap.get("region", REGION) != REGION or snap.get("ruleset", RULESET) != RULESET
                    or not isinstance(snap.get("auctions"), list)
                    or (enhanced and not isinstance(snap.get("commodities"), list))):
                raise ValueError("Invalid local auction snapshot")
            self.price_digest = hashlib.sha256(packed).hexdigest()
            # Keep original price dates visible. Limit only the local test session.
            return dict(snap, searchExpiry=time.time()+86400, house=house, region=REGION, ruleset=RULESET)
        if house not in self.houses():
            raise ValueError("Unknown EU Normal auction house")
        path=self.snapshot_path(house,enhanced)
        restored=self._restore(path,house,enhanced)
        previous,stat,digest=restored or ({},None,None)
        if stat and 0<=time.time()-stat.st_mtime<CHECK_INTERVAL and all(
                price_expiry(previous[k])>time.time() for k in ("updated","commodityUpdated") if k in previous):
            self.price_digest=digest
            return previous

        snapshot=dict(house=house,region=REGION,ruleset=RULESET)
        changed=False
        for field,key,endpoint in [("auctions","updated",str(house))]+(
                [("commodities","commodityUpdated",f"{house}/commodities")] if enhanced else []):
            since=previous.get(key)
            doc,headers=self.get(endpoint,since) if since else self.get(endpoint)
            if doc is None and since:
                stamp,rows=since,previous[field]
            else:
                if not isinstance(doc,dict) or (field=="auctions" and doc.get("id")!=house):
                    raise ValueError("Invalid auction house response")
                stamp,rows=headers.get("Last-Modified"),doc.get("auctions")
                if not isinstance(rows,list):
                    raise ValueError("Auction listings unavailable. Choose another auction house."
                                     if field=="auctions" else "Enhancement prices unavailable. Try without enhancements.")
                changed |= stamp!=since or rows!=previous.get(field)
            if not stamp or price_expiry(stamp)<=time.time():
                raise ValueError("Blizzard has no recent price snapshot for this house")
            snapshot[key],snapshot[field]=stamp,rows

        # Do not rotate the exact-result key when Blizzard returns the same
        # document (some endpoints ignore If-Modified-Since).
        if not changed:
            with path.open("rb") as f:
                if os.path.samestat(stat,os.fstat(f.fileno())):
                    os.utime(f.fileno(),None)
            self.price_digest=digest
            return previous

        packed=gzip.compress(json.dumps(snapshot,separators=(",",":")).encode(),compresslevel=1,mtime=0)
        with tempfile.NamedTemporaryFile(dir=self.state,delete=False) as tmp:
            try:
                tmp.write(packed)
                tmp.flush()
                os.replace(tmp.name,path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        self.price_digest=hashlib.sha256(packed).hexdigest()
        return snapshot
