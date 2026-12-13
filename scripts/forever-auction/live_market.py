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
from urllib.request import Request, urlopen


REGION = "eu"
RULESET = 2
FACTIONS = {"Alliance Auction House":1,"Horde Auction House":2,"Blackwater Auction House":3}
MAX_PRICE_AGE = 6*3600


def price_expiry(timestamp):
    return parsedate_to_datetime(timestamp).timestamp()+MAX_PRICE_AGE


def fetch(url, headers, data=None):
    req = Request(url,headers=headers,data=data)
    with urlopen(req,timeout=35) as response:
        return json.load(response),response.headers


class LiveMarket:
    def __init__(self,state):
        self.state = Path(state)
        self.lock = threading.Lock()
        self.token = ""
        self.token_expires = self.directory_expires = 0

    def get(self,path):
        if time.time() >= self.token_expires:
            key = os.environ["BATTLENET_CLIENT_ID"] + ":" + os.environ["BATTLENET_CLIENT_SECRET"]
            auth = base64.b64encode(key.encode()).decode()
            result,_ = fetch("https://oauth.battle.net/token",{"Authorization":"Basic "+auth},
                             b"grant_type=client_credentials")
            self.token = result["access_token"]
            self.token_expires = time.time() + max(0,result["expires_in"]-90)
        return fetch(f"https://{REGION}.api.blizzard.com/data/wow/ruleset/{RULESET}/auctions/{path}"
                     f"?namespace=dynamic-forever-{REGION}&locale=en_US",{"Authorization":"Bearer "+self.token})

    def houses(self):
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
        try:
            with self.snapshot_path(house,enhanced).open("rb") as f:
                if 0<=time.time()-os.fstat(f.fileno()).st_mtime<180:
                    return hashlib.file_digest(f,"sha256").hexdigest()
        except OSError:
            return None

    def snapshot(self,house,enhanced=False):
        if house not in self.houses():
            raise ValueError("Unknown EU Normal auction house")
        path=self.snapshot_path(house,enhanced)
        if path.is_file() and time.time()-path.stat().st_mtime<180:
            packed=path.read_bytes()
            self.price_digest=hashlib.sha256(packed).hexdigest()
            saved=json.loads(gzip.decompress(packed))
            del packed
            if min(price_expiry(saved[k]) for k in ("updated","commodityUpdated") if k in saved)>time.time():
                return saved
        doc,headers = self.get(str(house))
        updated = headers.get("Last-Modified")
        if doc.get("id")!=house or not updated or price_expiry(updated)<=time.time():
            raise ValueError("Blizzard has no recent price snapshot for this house")
        if not isinstance(doc.get("auctions"), list):
            raise ValueError("Auction listings unavailable. Choose another auction house.")
        snapshot = dict(updated=updated,house=house,region=REGION,ruleset=RULESET,auctions=doc["auctions"])
        if enhanced:
            products,metadata = self.get(f"{house}/commodities")
            stamp = metadata.get("Last-Modified")
            if not stamp or price_expiry(stamp)<=time.time():
                raise ValueError("No recent prices for permanent enhancements")
            if not isinstance(products.get("auctions"), list):
                raise ValueError("Enhancement prices unavailable. Try without enhancements.")
            snapshot.update(commodities=products["auctions"],commodityUpdated=stamp)
        with tempfile.NamedTemporaryFile(dir=self.state,delete=False) as tmp:
            try:
                with gzip.GzipFile(fileobj=tmp,mode="wb",compresslevel=1) as out:
                    out.write(json.dumps(snapshot,separators=(",",":")).encode())
                tmp.flush()
                tmp.seek(0)
                self.price_digest=hashlib.file_digest(tmp,"sha256").hexdigest()
                os.replace(tmp.name,path)
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return snapshot
