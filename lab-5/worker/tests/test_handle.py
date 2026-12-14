"""Порядок действий worker для одного сообщения: транзакция -> событие -> ack.

Брокер заменён тестовыми двойниками, база — настоящая (нужна TEST_DATABASE_URL).
"""

import asyncio
import json
import os
import unittest

from sqlalchemy.ext.asyncio import create_async_engine

from app import main as worker
from app.db import metadata

URL = os.getenv("TEST_DATABASE_URL")


class FakeMessage:
    def __init__(self, data, log):
        self.body = json.dumps(data).encode() if isinstance(data, dict) else data
        self.message_id = "m"
        self.log = log

    async def ack(self):
        self.log.append("ack")

    async def nack(self, requeue=True):
        self.log.append(f"nack requeue={requeue}")

    async def reject(self, requeue=False):
        self.log.append(f"reject requeue={requeue}")


class FakeExchange:
    def __init__(self, log, fail=False):
        self.log, self.fail = log, fail

    async def publish(self, message, routing_key, mandatory=True):
        if self.fail:
            raise ConnectionError("брокер недоступен")
        self.log.append(("publish", json.loads(message.body)["operation_id"], message.delivery_mode))


@unittest.skipUnless(URL, "нужна TEST_DATABASE_URL")
class HandleTest(unittest.TestCase):
    def test_order(self):
        asyncio.run(self.scenario())

    async def scenario(self):
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
            await conn.run_sync(metadata.create_all)
        data = {"operation_id": "OP-1", "type": "purchase", "customer_id": "C1", "store_id": "S1",
                "check_number": "CHK-1", "amount": "1000.00", "occurred_at": "2026-11-10T14:32:05+07:00"}

        log = []   # событие опубликовано и подтверждено -> только потом ack
        await worker.handle(FakeMessage(data, log), engine, FakeExchange(log))
        self.assertEqual([x if isinstance(x, str) else x[0] for x in log], ["publish", "ack"])
        self.assertEqual(log[0][2], 2)                          # delivery_mode=2

        log = []   # публикация не удалась -> сообщение возвращается в очередь, ack нет
        data2 = {**data, "operation_id": "OP-2", "check_number": "CHK-2"}
        await worker.handle(FakeMessage(data2, log), engine, FakeExchange(log, fail=True))
        self.assertEqual(log, ["nack requeue=True"])
        log = []   # повторная доставка: операция уже в базе, событие публикуется без пересчёта
        await worker.handle(FakeMessage(data2, log), engine, FakeExchange(log))
        self.assertEqual([x if isinstance(x, str) else x[0] for x in log], ["publish", "ack"])

        log = []   # испорченное сообщение -> reject без возврата
        await worker.handle(FakeMessage(b"not json", log), engine, FakeExchange(log))
        self.assertEqual(log, ["reject requeue=False"])
        await engine.dispose()


if __name__ == "__main__":
    unittest.main()
