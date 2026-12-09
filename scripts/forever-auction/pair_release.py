"""Identify the optional DEV effect build, including the set comparator."""
import hashlib
from inventory import WOWSIMS

REVISION = "9d41fb062cec6ed1998a20ab24d83f02e7c7772e"
PAIR = {
    "score": "cb9ba6a230d370bd127af9ca7247f0d19ccf287bdd2e6980345bbb49d161b9d7",
    "set-delta": "cec2261542cf6be0ae9e4340325217651c8ef00b30fac8628fe3c547da24b926",
}


def checksum(path):
    with path.open("rb") as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


def effect_revision(bundle):
    marker = bundle / "PAIR-RATES"
    if not marker.exists():
        if any((bundle/name).is_file() and checksum(bundle/name) == digest
               for name, digest in PAIR.items()):
            raise ValueError("Missing DEV effect manifest")
        return None
    if (marker.read_text().strip() != REVISION or
            (bundle/"WOWSIMS-REVISION").read_text().strip() != WOWSIMS or
            any(checksum(bundle/name) != digest for name, digest in PAIR.items())):
        raise ValueError("Invalid DEV effect build")
    return REVISION
