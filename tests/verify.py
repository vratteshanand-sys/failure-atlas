"""Run local scenario, HTTP guard, and concurrent load checks."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from http.client import HTTPConnection
import json
from statistics import median
from threading import Thread
from time import perf_counter
import unittest

from app import Handler, LIMIT, LocalServer, compare
from engine import ModelError, demo, simulate


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = LocalServer(("127.0.0.1", 0), Handler)
        cls.worker = Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join()

    def request(self, body, origin=None, headers=None):
        port = self.server.server_port
        connection = HTTPConnection("127.0.0.1", port, timeout=10)
        try:
            connection.request("POST", "/api/compare", body, {
                "Origin": origin if origin is not None else f"http://127.0.0.1:{port}",
                "Content-Type": "application/json",
                **(headers or {}),
            })
            response = connection.getresponse()
            return response.status, response.getheader("Cache-Control"), response.read()
        finally:
            connection.close()

    def test_scenarios(self):
        cases = [
            (["orders-east"], (2, 0)),
            (["identity"], (3, 3)),
            (["payment-provider"], (1, 1)),
            ([], (0, 0)),
            (["orders-east", "orders-west"], (2, 2)),
        ]
        for faults, expected in cases:
            with self.subTest(faults=faults):
                result = compare({**demo(), "faults": faults})
                actual = tuple(sum(journey["state"] == "unavailable" for journey in result[side]["journeys"])
                               for side in ("baseline", "proposal"))
                self.assertEqual(actual, expected)

    def test_dependency_thresholds(self):
        members = ["a", "b", "c", "d"]
        for rule, minimum, expected in (
            ("all", None, ("unavailable", "unavailable")),
            ("any", None, ("degraded", "degraded")),
            ("quorum", 2, ("degraded", "unavailable")),
        ):
            with self.subTest(rule=rule):
                group = {"rule": rule, "members": members}
                if minimum is not None:
                    group["minimum"] = minimum
                graph = {"nodes": [{"id": name} for name in members] +
                         [{"id": "service", "groups": [group]}]}
                states = tuple(simulate(graph, faults)["services"][-1]["state"]
                               for faults in (["a", "b"], ["a", "b", "c"]))
                self.assertEqual(states, expected)

    def test_unexpected_fields_are_rejected(self):
        payload = demo()
        payload["baseline"]["nodes"][0]["unexpected"] = "fixture"
        with self.assertRaises(ModelError):
            compare(payload)

    def test_http_guards(self):
        body = json.dumps(demo())
        status, cache, data = self.request(body)
        self.assertEqual(status, 200)
        self.assertEqual(cache, "no-store")
        self.assertEqual(json.loads(data), compare(demo()))
        self.assertEqual(self.request(body, "https://other.example")[0], 403)
        self.assertEqual(self.request(body, headers={"Host": "other.example"})[0], 403)
        self.assertEqual(self.request(body, headers={"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.request("{")[0], 400)
        self.assertEqual(self.request(" " * (LIMIT + 1))[0], 413)

    def test_concurrent_max_models(self):
        nodes = [{"id": f"n{idx}"} for idx in range(250)]
        remaining = 2000
        for idx in range(1, 250):
            count = min(idx, 10, remaining)
            if count:
                nodes[idx]["groups"] = [{"rule": "any", "members": [f"n{i}" for i in range(idx-count, idx)]}]
                remaining -= count
        self.assertEqual(remaining, 0)
        graph = {"nodes": nodes, "journeys": [f"n{i}" for i in range(200, 250)]}
        payload = {"baseline": graph, "proposal": deepcopy(graph), "faults": ["n0"]}
        expected = compare(payload)
        data = json.dumps(payload)
        self.assertLess(len(data.encode()), LIMIT)

        def run(_):
            start = perf_counter()
            status, _, body = self.request(data)
            elapsed = perf_counter() - start
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(body)["model_digest"], expected["model_digest"])
            return elapsed

        start = perf_counter()
        with ThreadPoolExecutor(max_workers=16) as pool:
            elapsed = sorted(pool.map(run, range(240)))
        duration = perf_counter() - start
        print(f"240 requests, 16 workers, {240 / duration:.1f} req/s, "
              f"p50 {median(elapsed)*1000:.1f} ms, p95 {elapsed[227]*1000:.1f} ms, "
              f"max {elapsed[-1]*1000:.1f} ms")


if __name__ == "__main__":
    unittest.main(verbosity=2)
