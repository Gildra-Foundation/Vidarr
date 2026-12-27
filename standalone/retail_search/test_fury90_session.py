from pathlib import Path
from subprocess import Popen, PIPE
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from . import fury90_session as session


class AuctionProtocol(TestCase):
    def child(self, body):
        proc = Popen(
            [sys.executable, "-u", "-c", body], text=True, stdin=PIPE, stdout=PIPE
        )
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stdin.close)
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        return proc

    def test_request_after_intake_and_eof(self):
        proc = self.child('print("intake");print(input())')
        session.exchange(proc, "intake")
        session.exchange(proc, "select")
        proc.wait(timeout=5)
        with self.assertRaises(RuntimeError):
            session.exchange(proc, "intake")

    def test_unexpected_stage_and_timeout(self):
        proc = self.child('print("verify");input()')
        with self.assertRaises(RuntimeError):
            session.exchange(proc, "intake")
        with self.assertRaises(TimeoutError):
            session.exchange(proc, "intake", timeout=0.01)

    def test_child_reaped_on_failure(self):
        proc = self.child('print("intake");input()')
        with patch.object(session.subprocess, "Popen", return_value=proc):
            with self.assertRaises(ValueError):
                with session.auctions(Path(".")):
                    raise ValueError("metadata rejected")
        self.assertIsNotNone(proc.poll())

    def test_existing_directory_refused_before_any_work(self):
        with TemporaryDirectory() as folder:
            with self.assertRaises(FileExistsError):
                session.run(None, Path(folder), None)

    def test_external_queue_remains_available_after_item_probes(self):
        from concurrent.futures import ThreadPoolExecutor
        from . import fury90_fast as fast

        requests = list(range(308))
        with ThreadPoolExecutor(max_workers=2) as pool, patch.object(
            fast, "batch", side_effect=lambda binary, template, page: page
        ) as native:
            self.assertEqual(
                list(fast.reference_rows(None, requests, 1, pool)), requests
            )
            self.assertEqual(native.call_count, 5)
            self.assertEqual(pool.submit(sum, requests).result(), sum(requests))
