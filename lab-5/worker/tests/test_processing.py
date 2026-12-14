"""Обработка операций с настоящей базой PostgreSQL.

Запускается, только если задана TEST_DATABASE_URL, например:
  TEST_DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/loyalty_test python -m unittest
"""

import asyncio
import os
import unittest

from sqlalchemy.ext.asyncio import create_async_engine

from app.db import metadata
from app.processing import process_operation

URL = os.getenv("TEST_DATABASE_URL")


def op(op_id, type_, customer, check, amount=None, points=None):
    data = {"operation_id": op_id, "type": type_, "customer_id": customer, "store_id": "S12",
            "check_number": check, "occurred_at": "2026-11-10T14:32:05+07:00"}
    if amount is not None:
        data["amount"] = amount
    if points is not None:
        data["points"] = points
    return data


@unittest.skipUnless(URL, "нужна TEST_DATABASE_URL")
class ProcessingTest(unittest.TestCase):
    def test_scenario(self):
        asyncio.run(self.scenario())

    async def scenario(self):
        engine = create_async_engine(URL)
        async with engine.begin() as conn:
            await conn.run_sync(metadata.drop_all)
            await conn.run_sync(metadata.create_all)
        run = lambda d: process_operation(engine, d)

        e = await run(op("1", "purchase", "C1", "CHK-1", amount="2490.00"))
        self.assertEqual((e["status"], e["points_delta"], e["balance_after"]), ("applied", 124, 124))
        # повторная доставка того же сообщения: баллы не начисляются второй раз
        self.assertEqual((await run(op("1", "purchase", "C1", "CHK-1", amount="2490.00")))["balance_after"], 124)
        self.assertEqual((await run(op("2", "purchase", "C1", "CHK-1", amount="100")))["reject_reason"],
                         "duplicate_purchase")
        e = await run(op("3", "redeem", "C1", "CHK-2", amount="1000", points=100))
        self.assertEqual((e["points_delta"], e["balance_after"]), (-100, 24))
        self.assertEqual((await run(op("4", "return", "C2", "CHK-1")))["reject_reason"], "customer_mismatch")
        e = await run(op("5", "return", "C1", "CHK-1"))
        self.assertEqual((e["status"], e["points_delta"], e["balance_after"]), ("applied", -124, -100))
        self.assertEqual((await run(op("6", "return", "C1", "CHK-1")))["reject_reason"], "already_returned")
        self.assertEqual((await run(op("7", "return", "C1", "NOPE")))["reject_reason"], "purchase_not_found")
        self.assertEqual((await run(op("8", "redeem", "C1", "CHK-3", amount="1000", points=1)))["reject_reason"],
                         "insufficient_balance")
        e = await run(op("9", "purchase", "C1", "CHK-4", amount="3000"))   # +150 гасит долг -100
        self.assertEqual(e["balance_after"], 50)
        await engine.dispose()


if __name__ == "__main__":
    unittest.main()
