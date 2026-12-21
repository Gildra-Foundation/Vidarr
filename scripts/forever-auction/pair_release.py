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


RAID_PAIR = {
    "score": "922f9347b6a86856bc776a4e4fe48d188eb777150b9a66f67252650ce403847f",
    "set-delta": "87411184d37686f2228b0c4c1fd5992e6cd67e1e4a09470267481037f946b4e5",
}


def checksum(path):
    with path.open("rb") as binary:
        return hashlib.file_digest(binary, "sha256").hexdigest()


def effect_revision(bundle, *, require_raids=False):
    marker = bundle / "PAIR-RATES"
    builds = {REVISION: PAIR, EYE_REVISION: EYE_PAIR}
    if require_raids:
        builds = {EYE_REVISION: RAID_PAIR}
    if not marker.exists():
        if require_raids:
            raise ValueError("Missing raid combat build")
        if any((bundle/name).is_file() and checksum(bundle/name) in {pair[name] for pair in (*builds.values(), RAID_PAIR)}
               for name in PAIR):
            raise ValueError("Missing DEV effect manifest")
        return None
    revision = marker.read_text().strip()
    if revision == EYE_REVISION and checksum(bundle/"score") == RAID_PAIR["score"]:
        builds[EYE_REVISION] = RAID_PAIR
    if (revision not in builds or
            (bundle/"WOWSIMS-REVISION").read_text().strip() != WOWSIMS or
            any(checksum(bundle/name) != digest for name, digest in builds[revision].items())):
        raise ValueError("Invalid DEV effect build")
    return revision


# Go 1.27.3, linux/amd64, auction-apl.patch and the pinned public demo profile.
AUCTION_SHA = "bc8850701519de6f50188158803ebe60c1e697db4f95f5cff57d0ff357daeba4"


def auction_executable(bundle):
    """The existing pair stays installed for loot, set controls and rollback."""
    path = bundle/"score-auction"
    if not path.exists():
        return bundle/"score"
    if (path.is_symlink() or not path.is_file() or not path.stat().st_mode & 0o111 or
            checksum(path)!=AUCTION_SHA or checksum(bundle/"score")!=RAID_PAIR["score"]):
        raise ValueError("Invalid auction combat build")
    return path
