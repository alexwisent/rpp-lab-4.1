"""Проверки формата операции в api (без брокера и базы)."""

import unittest

from pydantic import ValidationError

from app.schemas import OperationIn

BASE = {"operation_id": "S12-K03-000154", "customer_id": "C1042", "store_id": "S12",
        "check_number": "S12-000154", "occurred_at": "2026-11-10T14:32:05+07:00"}


class SchemaTest(unittest.TestCase):
    def ok(self, **kw):
        return OperationIn(**{**BASE, **kw})

    def bad(self, **kw):
        with self.assertRaises(ValidationError):
            OperationIn(**{**BASE, **kw})

    def test_valid(self):
        self.assertEqual(self.ok(type="purchase", amount="2490.00").to_message()["amount"], "2490.00")
        self.ok(type="return")
        self.ok(type="redeem", amount="1000", points=300)

    def test_invalid(self):
        self.bad(type="gift", amount="10")            # недопустимый type
        self.bad(type="purchase")                     # нет amount
        self.bad(type="purchase", amount="-5")        # отрицательная сумма
        self.bad(type="return", amount="10")          # amount в возврате
        self.bad(type="redeem", amount="100")         # нет points
        self.bad(type="redeem", amount="100", points=0)
        self.bad(type="redeem", amount="100", points=1.5)
        self.bad(type="purchase", amount="10", points=5)
        self.bad(type="purchase", amount="10", occurred_at="2026-11-10T14:32:05")  # без пояса
        data = {**BASE, "type": "purchase", "amount": "10"}
        del data["store_id"]
        with self.assertRaises(ValidationError):
            OperationIn(**data)


if __name__ == "__main__":
    unittest.main()
