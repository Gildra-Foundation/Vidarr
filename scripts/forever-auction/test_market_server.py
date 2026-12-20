import threading
import unittest

from serve_market import Handler, MarketServer


class MarketServerTest(unittest.TestCase):
    def test_dead_consumer_exits_service_for_container_recovery(self):
        stop = threading.Event()
        with MarketServer(("127.0.0.1", 0), Handler) as server:
            server.worker = threading.Thread(target=stop.wait, daemon=True)
            server.worker.start()
            try:
                server.service_actions()
            finally:
                stop.set()
                server.worker.join(timeout=2)
            with self.assertRaisesRegex(RuntimeError, "queue consumer stopped"):
                server.service_actions()
