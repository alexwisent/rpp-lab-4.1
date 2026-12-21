"""Тесты балансировщика и сервиса.

Запуск из каталога lab-7:
    python -m unittest -v
С базой PostgreSQL (таблицы counters и job_runs будут очищены):
    TEST_DATABASE_URL=postgresql://lab7:lab7@localhost:5432/lab7 python -m unittest -v
"""
import os
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "service"), str(ROOT / "balancer")]

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("COUNTER_STORAGE", "memory")

import app as service  # noqa: E402
import balancer  # noqa: E402


class RoundRobinTests(unittest.TestCase):
    def setUp(self):
        self.pool = balancer.Pool(["a:1", "b:2", "c:3"])

    def test_order_n_mod_k(self):
        picked = [self.pool.next().address for _ in range(9)]
        self.assertEqual(picked, ["a:1", "b:2", "c:3"] * 3)

    def test_unhealthy_excluded_and_returned(self):
        b = self.pool.snapshot()[1]
        self.pool.set_health(b, False)
        self.assertEqual({self.pool.next().address for _ in range(4)}, {"a:1", "c:3"})
        self.pool.set_health(b, True)
        self.assertIn("b:2", {self.pool.next().address for _ in range(3)})

    def test_no_active(self):
        for i in self.pool.snapshot():
            self.pool.set_health(i, False)
        self.assertIsNone(self.pool.next())

    def test_parse_address(self):
        self.assertEqual(balancer.parse_address("service1:5000"), ("service1", 5000))
        with self.assertRaises(ValueError):
            balancer.parse_address("service1")


class BalancerRoutesTests(unittest.TestCase):
    def setUp(self):
        self.pool = balancer.Pool(["a:1", "b:2"])
        self.client = balancer.create_app(self.pool).test_client()

    def test_instances_crud(self):
        with mock.patch.object(balancer, "check", return_value=False):
            resp = self.client.post("/instances", json={"host": "c", "port": 3})
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(self.client.post("/instances", json={"host": "c", "port": 3}).status_code, 409)
        states = {i["address"]: i["state"] for i in self.client.get("/instances").get_json()}
        self.assertEqual(states, {"a:1": "доступен", "b:2": "доступен", "c:3": "недоступен"})
        self.assertEqual(self.client.delete("/instances/c:3").status_code, 204)
        self.assertEqual(self.client.delete("/instances/c:3").status_code, 404)

    def test_health_check_marks_instances(self):
        def fake_get(url, timeout):
            if "b:2" in url:
                raise balancer.requests.ConnectionError("refused")
            return mock.Mock(status_code=200)

        with mock.patch.object(balancer.requests, "get", side_effect=fake_get):
            balancer.check_all(self.pool)
        self.assertEqual([i.healthy for i in self.pool.snapshot()], [True, False])

    def test_proxy_round_robin(self):
        def fake_request(method, url, **kwargs):
            return mock.Mock(status_code=200, content=url.encode(), headers={})

        with mock.patch.object(balancer.requests, "request", side_effect=fake_request):
            bodies = [self.client.get("/process").data.decode() for _ in range(4)]
        self.assertEqual(bodies, ["http://a:1/process", "http://b:2/process"] * 2)

    def test_proxy_503_without_active(self):
        for i in self.pool.snapshot():
            self.pool.set_health(i, False)
        self.assertEqual(self.client.get("/process").status_code, 503)


class ServiceMemoryTests(unittest.TestCase):
    def test_endpoints(self):
        with mock.patch.object(service, "counter", service.MemoryCounter()):
            client = service.app.test_client()
            self.assertEqual(client.get("/health").get_json()["status"], "ok")
            self.assertEqual(client.get("/process").get_json()["instance_id"], service.INSTANCE_ID)
            for _ in range(3):
                client.post("/visits")
            self.assertEqual(client.get("/visits").get_json()["visits"], 3)

    def test_slot(self):
        self.assertEqual(service.current_slot(1764140407.9), 1764140400)


@unittest.skipUnless(TEST_DATABASE_URL, "не задан TEST_DATABASE_URL")
class DatabaseTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        service.init_db()

    def setUp(self):
        with service.connect() as conn:
            conn.execute("TRUNCATE job_runs")
            conn.execute("UPDATE counters SET value = 0 WHERE name = 'visits'")

    def test_db_counter_concurrent(self):
        counter = service.DbCounter()
        threads = [threading.Thread(target=lambda: [counter.increment() for _ in range(10)])
                   for _ in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(counter.get(), 30)

    def test_job_runs_once_per_slot(self):
        with service.connect() as c1, service.connect() as c2:
            self.assertEqual(service.run_job_once(c1, slot=1000), "executed")
            self.assertEqual(service.run_job_once(c2, slot=1000), "done")
            self.assertEqual(service.run_job_once(c2, slot=1010), "executed")

    def test_job_skipped_when_lock_taken(self):
        with service.connect() as holder, service.connect() as other:
            with holder.transaction():
                holder.execute("SELECT pg_advisory_xact_lock(%s)", (service.JOB_LOCK_KEY,))
                self.assertEqual(service.run_job_once(other, slot=2000), "skipped")
            self.assertEqual(service.run_job_once(other, slot=2000), "executed")


if __name__ == "__main__":
    unittest.main()
