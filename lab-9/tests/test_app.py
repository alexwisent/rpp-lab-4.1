"""Тесты сервиса кофейни. Запуск из каталога lab-9: python -m unittest -v"""
import io
import json
import logging
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("PAYMENT_DELAY", "0")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from fastapi.testclient import TestClient  # noqa: E402
from prometheus_client import REGISTRY  # noqa: E402

import main  # noqa: E402


def metric(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


class CoffeeTests(unittest.TestCase):
    def setUp(self):
        main.orders.clear()
        main.ORDERS_IN_PROGRESS.set(0)
        self.client = TestClient(main.app)

    def create(self, drink="cappuccino", quantity=2):
        return self.client.post("/orders", json={"drink": drink, "quantity": quantity})

    def test_create_order(self):
        resp = self.create()
        self.assertEqual(resp.status_code, 201)
        body = resp.json()
        self.assertEqual(set(body), {"id", "drink", "quantity", "total", "status"})
        self.assertEqual(body["total"], 440)
        self.assertEqual(body["status"], "in_progress")

    def test_prices(self):
        for drink, price in (("espresso", 150), ("cappuccino", 220), ("tea", 120)):
            self.assertEqual(self.create(drink, 3).json()["total"], price * 3)

    def test_validation_422(self):
        for payload in ({"drink": "latte", "quantity": 1}, {"drink": "tea", "quantity": 0},
                        {"drink": "tea", "quantity": 11}, {"drink": "tea"}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/orders", json=payload).status_code, 422)

    def test_complete_404_409(self):
        oid = self.create().json()["id"]
        self.assertEqual(self.client.post(f"/orders/{oid}/complete").json()["status"], "completed")
        self.assertEqual(self.client.post(f"/orders/{oid}/complete").status_code, 409)
        self.assertEqual(self.client.post("/orders/nope/complete").status_code, 404)

    def test_health(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})

    def test_metrics(self):
        before_created = metric("orders_created_total", drink="tea")
        before_req = metric("http_requests_total", method="POST", path="/orders/{order_id}/complete", status="200")
        before_health = metric("http_requests_total", method="GET", path="/health", status="200")
        oid = self.create("tea", 1).json()["id"]
        self.create("tea", 1)
        self.assertEqual(metric("orders_in_progress"), 2)
        self.client.post(f"/orders/{oid}/complete")
        self.client.get("/health")
        self.assertEqual(metric("orders_created_total", drink="tea") - before_created, 2)
        self.assertEqual(metric("orders_in_progress"), 1)
        self.assertEqual(
            metric("http_requests_total", method="POST", path="/orders/{order_id}/complete", status="200")
            - before_req, 1)
        self.assertEqual(metric("http_requests_total", method="GET", path="/health", status="200"),
                         before_health)  # /health исключён
        text = self.client.get("/metrics").text
        self.assertIn("http_request_duration_seconds_bucket", text)
        self.assertNotIn(oid, text)  # order_id не попадает в метки

    def test_json_logs(self):
        stream = io.StringIO()
        handler = main.logger.handlers[0]
        old = handler.setStream(stream)
        try:
            oid = self.create().json()["id"]
            self.client.post(f"/orders/{oid}/complete")
        finally:
            handler.setStream(old)
        records = [json.loads(line) for line in stream.getvalue().splitlines()]
        for r in records:
            self.assertTrue({"timestamp", "level", "event", "order_id"} <= set(r))
        events = [(r["event"], r["level"]) for r in records if r["order_id"] == oid]
        self.assertIn(("order_created", "INFO"), events)
        self.assertIn(("order_completed", "INFO"), events)

    def test_payment_failed_502(self):
        old = main.PAYMENT_FAIL_RATE
        main.PAYMENT_FAIL_RATE = 1.0
        try:
            with self.assertLogs("app", logging.ERROR):
                main.logger.propagate = True
                self.assertEqual(self.create().status_code, 502)
        finally:
            main.PAYMENT_FAIL_RATE = old
            main.logger.propagate = False
        self.assertEqual(main.orders, {})


if __name__ == "__main__":
    unittest.main()
