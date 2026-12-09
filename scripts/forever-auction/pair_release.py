"""Identify the optional DEV effect build, including the set comparator."""
import hashlib
from inventory import WOWSIMS

REVISION = "9d41fb062cec6ed1998a20ab24d83f02e7c7772e"
PAIR = {
    "score": "cb9ba6a230d370bd127af9ca7247f0d19ccf287bdd2e6980345bbb49d161b9d7",
    "set-delta": "cec2261542cf6be0ae9e4340325217651c8ef00b30fac8628fe3c547da24b926",
}


EYE_REVISION = "25715669b6084b513abc518950a487d22ebcf9bd"
EYE_PAIR = {
    "score": "91dd4f9e6057aa3b577fb81eadf6d0aa7b172e77dd91f9492b7202113078323f",
    "set-delta": "e2334248275568c543c596671cfc2486abaf38c645634b5d29fe2ddda35c5165",
}


def checksum(path):
    with path.open("rb") as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


def effect_revision(bundle):
    marker = bundle / "PAIR-RATES"
    builds = {REVISION: PAIR, EYE_REVISION: EYE_PAIR}
    if not marker.exists():
        if any((bundle/name).is_file() and checksum(bundle/name) in {pair[name] for pair in builds.values()}
               for name in PAIR):
            raise ValueError("Missing DEV effect manifest")
        return None
    revision = marker.read_text().strip()
    if (revision not in builds or
            (bundle/"WOWSIMS-REVISION").read_text().strip() != WOWSIMS or
            any(checksum(bundle/name) != digest for name, digest in builds[revision].items())):
        raise ValueError("Invalid DEV effect build")
    return revision
