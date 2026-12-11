"""Маршруты api с тестовым двойником брокера и настоящей базой (нужна TEST_DATABASE_URL).

В рабочей системе таблицы создаёт worker; тест создаёт их сам и кладёт две операции.
"""

import asyncio
from datetime import datetime, timedelta, timezone

import json
import os
import unittest

URL = os.getenv("TEST_DATABASE_URL")


class FakeExchange:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    async def publish(self, message, routing_key, mandatory=True, timeout=None):
        if self.fail:
            raise TimeoutError("нет подтверждения")
        self.sent.append((routing_key, message.message_id, message.delivery_mode, json.loads(message.body)))


class Closed:
    is_closed = False


@unittest.skipUnless(URL, "нужна TEST_DATABASE_URL")
class RoutesTest(unittest.TestCase):
    def setUp(self):
        os.environ.setdefault("DATABASE_URL", URL)
        os.environ.setdefault("RABBITMQ_URL", "amqp://x")
        from fastapi.testclient import TestClient
        from sqlalchemy.ext.asyncio import create_async_engine
        from sqlalchemy.pool import NullPool
        from app.main import app
        self.app = app
        app.state.engine = create_async_engine(URL, poolclass=NullPool)
        app.state.amqp = app.state.channel = Closed()
        app.state.exchange = FakeExchange()
        self.client = TestClient(app)          # без with: lifespan с брокером не запускается
        asyncio.run(self.seed())

    async def seed(self):
        from sqlalchemy import text
        from app.db import accounts, metadata, operations
        now = datetime.now(timezone.utc)
        row = dict(type="purchase", customer_id="C1", store_id="S1", check_number="CHK-1", amount=None,
                   points_delta=50, balance_after=50, status="applied", reject_reason=None,
                   occurred_at=now, processed_at=now)
        async with self.app.state.engine.begin() as conn:
            await conn.execute(text("DROP TABLE IF EXISTS operations, accounts"))
            await conn.run_sync(metadata.create_all)
            await conn.execute(accounts.insert().values(customer_id="C1", balance=50))
            await conn.execute(operations.insert().values(operation_id="OP-1", **row))
            await conn.execute(operations.insert().values(
                operation_id="OP-2", **{**row, "type": "redeem", "status": "rejected", "points_delta": 0,
                                        "reject_reason": "limit_exceeded",
                                        "processed_at": now + timedelta(seconds=1)}))

    def test_post_and_get(self):
        body = {"operation_id": "NEW-1", "type": "purchase", "customer_id": "C9", "store_id": "S1",
                "check_number": "X-1", "amount": "2490.00", "occurred_at": "2026-11-10T14:32:05+07:00"}
        r = self.client.post("/operations", json=body)
        self.assertEqual((r.status_code, r.json()), (202, {"operation_id": "NEW-1"}))
        key, msg_id, mode, payload = self.app.state.exchange.sent[0]
        self.assertEqual((key, msg_id, mode, payload["amount"]), ("operation", "NEW-1", 2, "2490.00"))

        self.assertEqual(self.client.post("/operations", json={**body, "type": "gift"}).status_code, 422)
        self.app.state.exchange = FakeExchange(fail=True)
        self.assertEqual(self.client.post("/operations", json=body).status_code, 503)

        r = self.client.get("/operations/OP-1")
        self.assertEqual((r.status_code, r.json()["status"], r.json()["points_delta"]), (200, "applied", 50))
        self.assertEqual(self.client.get("/operations/NONE").status_code, 404)
        acc = self.client.get("/accounts/C1").json()
        self.assertEqual(acc["customer_id"], "C1")
        self.assertEqual([o["operation_id"] for o in acc["operations"]], ["OP-2", "OP-1"])  # от новых к старым
        self.assertEqual(self.client.get("/accounts/NOBODY").status_code, 404)
        self.assertEqual(self.client.get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
