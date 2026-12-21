import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from market_jobs import Jobs
from pair_release import effect_revision, REVISION, WOWSIMS


class PairReleaseTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.marker = self.root/"PAIR-RATES"
        self.marker.write_text(REVISION)
        (self.root/"WOWSIMS-REVISION").write_text(WOWSIMS)
        hashes = {}
        for name in ("score", "set-delta"):
            (self.root/name).write_text(name)
            hashes[name] = hashlib.sha256(name.encode()).hexdigest()
        mock = patch("pair_release.PAIR", hashes)
        mock.start()
        self.addCleanup(mock.stop)

    def test_eye_build_cannot_reuse_old_comparator(self):
        from pair_release import EYE_REVISION, PAIR
        self.marker.write_text(EYE_REVISION)
        with self.assertRaises(ValueError):
            effect_revision(self.root)
        hashes = dict(PAIR, score=hashlib.sha256(b"eye").hexdigest())
        (self.root/"score").write_bytes(b"eye")
        with patch("pair_release.EYE_PAIR", hashes):
            self.assertEqual(effect_revision(self.root), EYE_REVISION)
            (self.root/"set-delta").write_bytes(b"other")
            with self.assertRaises(ValueError):
                effect_revision(self.root)
            self.marker.unlink()
            with self.assertRaises(ValueError):
                effect_revision(self.root)

    def test_raids_require_matching_binaries(self):
        from pair_release import EYE_REVISION, PAIR
        self.marker.write_text(EYE_REVISION)
        with patch("pair_release.EYE_PAIR", PAIR):
            with self.assertRaises(ValueError):
                effect_revision(self.root, require_raids=True)
        with patch("pair_release.RAID_PAIR", PAIR):
            self.assertEqual(effect_revision(self.root, require_raids=True), EYE_REVISION)
            (self.root/"set-delta").write_bytes(b"old")
            with self.assertRaises(ValueError):
                effect_revision(self.root, require_raids=True)

    def test_optional_auction_bundle_is_private_and_not_selected_for_loot(self):
        from market_jobs import combat_source
        from pair_release import PAIR,auction_executable
        jobs=Jobs(self.root,"test-revision")
        ordinary = self.root/"score"
        path = self.root/"score-auction"
        self.assertEqual(auction_executable(self.root),ordinary)
        path.write_bytes(b"candidate")
        path.chmod(0o755)
        with self.assertRaises(ValueError):
            auction_executable(self.root)
        digest = hashlib.sha256(b"candidate").hexdigest()
        with patch("pair_release.AUCTION_SHA",digest),patch("pair_release.RAID_PAIR",PAIR):
            binary,market = combat_source(self.root,True,"owner",jobs)
            self.assertEqual(binary,path)
            binary,loot = combat_source(self.root,False,"owner",jobs)
            self.assertEqual(binary,ordinary)
            self.assertNotEqual(market.release,loot.release)
            with patch("raid_engine.BUNDLE",self.root):
                self.assertEqual(combat_source(self.root,True,"owner",jobs)[0],ordinary)
            ordinary.write_bytes(b"different")
            with self.assertRaises(ValueError):
                auction_executable(self.root)

    def test_matched(self):
        self.assertEqual(effect_revision(self.root), REVISION)

    def test_mixed_or_unmarked(self):
        self.marker.unlink()
        with self.assertRaises(ValueError):
            effect_revision(self.root)
        (self.root/"score").write_text("stock")
        with self.assertRaises(ValueError):
            effect_revision(self.root)
        (self.root/"set-delta").write_text("stock")
        self.assertIsNone(effect_revision(self.root))

    def test_damaged(self):
        for name in ("score", "set-delta", "PAIR-RATES", "WOWSIMS-REVISION"):
            path = self.root/name
            original = path.read_bytes()
            path.write_text("changed")
            with self.assertRaises(ValueError, msg=name):
                effect_revision(self.root)
            path.write_bytes(original)

    def test_historical_and_new_saved_together(self):
        jobs = Jobs(self.root, "test")
        jobs.initialize()
        for name, metadata in (("old", {}), ("new", {"effectRevision":REVISION})):
            job = jobs.add("owner", {})
            with jobs.connect() as db:
                db.execute("UPDATE jobs SET state='done',result=? WHERE id=?",
                           (json.dumps(dict(engineRevision=WOWSIMS, **metadata)), job))
            jobs.library("owner", job, name)
        self.assertEqual({j["label"]:j["effectRevision"] for j in jobs.library("owner")},
                         {"old":None, "new":REVISION})
        self.assertEqual(jobs.library("other"), [])
