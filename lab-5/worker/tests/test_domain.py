"""Проверки доменного слоя worker — без брокера и базы данных."""

import unittest
from decimal import Decimal

from app.domain import (Context, InvalidOperation, Operation, OperationType as T,
                        PurchaseInfo, RejectReason as R, Status, accrual_points, decide)


def op(type_, amount=None, points=None, customer="C1"):
    return Operation("OP", type_, customer, "S1", "CHK-1",
                     Decimal(amount) if amount is not None else None, points)


class AccrualTest(unittest.TestCase):
    def test_five_percent_floor(self):
        self.assertEqual(accrual_points(Decimal("2490.00")), 124)   # 124,5 -> 124
        self.assertEqual(accrual_points(Decimal("19.99")), 0)
        self.assertEqual(accrual_points(Decimal("100")), 5)


class PurchaseTest(unittest.TestCase):
    def test_accrual_pays_off_debt_first(self):
        d = decide(op(T.PURCHASE, "1000"), Context(balance=-30))
        self.assertEqual((d.status, d.points_delta, d.balance_after), (Status.APPLIED, 50, 20))

    def test_duplicate_purchase(self):
        d = decide(op(T.PURCHASE, "1000"), Context(balance=10, purchase_exists=True))
        self.assertEqual((d.status, d.reject_reason, d.points_delta, d.balance_after),
                         (Status.REJECTED, R.DUPLICATE_PURCHASE, 0, 10))


class ReturnTest(unittest.TestCase):
    purchase = PurchaseInfo("C1", 124)

    def test_return_can_make_balance_negative(self):
        d = decide(op(T.RETURN), Context(balance=24, purchase=self.purchase))
        self.assertEqual((d.status, d.points_delta, d.balance_after), (Status.APPLIED, -124, -100))

    def test_reject_reasons_in_table_order(self):
        self.assertEqual(decide(op(T.RETURN), Context(balance=0)).reject_reason, R.PURCHASE_NOT_FOUND)
        other = PurchaseInfo("C2", 124)
        # и другой покупатель, и уже был возврат -> первая по таблице причина
        d = decide(op(T.RETURN), Context(balance=0, purchase=other, already_returned=True))
        self.assertEqual(d.reject_reason, R.CUSTOMER_MISMATCH)
        d = decide(op(T.RETURN), Context(balance=0, purchase=self.purchase, already_returned=True))
        self.assertEqual(d.reject_reason, R.ALREADY_RETURNED)


class RedeemTest(unittest.TestCase):
    def test_limit_is_30_percent(self):
        ok = decide(op(T.REDEEM, "1000", 300), Context(balance=500))
        self.assertEqual((ok.status, ok.points_delta, ok.balance_after), (Status.APPLIED, -300, 200))
        too_much = decide(op(T.REDEEM, "1000", 301), Context(balance=500))
        self.assertEqual(too_much.reject_reason, R.LIMIT_EXCEEDED)
        # 30 % от 99,99 = 29,997 -> 30 баллов уже больше лимита
        self.assertEqual(decide(op(T.REDEEM, "99.99", 30), Context(balance=500)).reject_reason, R.LIMIT_EXCEEDED)

    def test_limit_checked_before_balance(self):
        d = decide(op(T.REDEEM, "100", 50), Context(balance=10))
        self.assertEqual(d.reject_reason, R.LIMIT_EXCEEDED)

    def test_insufficient_balance(self):
        self.assertEqual(decide(op(T.REDEEM, "1000", 100), Context(balance=99)).reject_reason,
                         R.INSUFFICIENT_BALANCE)
        self.assertEqual(decide(op(T.REDEEM, "1000", 1), Context(balance=-5)).reject_reason,
                         R.INSUFFICIENT_BALANCE)


class FormatTest(unittest.TestCase):
    def test_invalid_operations(self):
        with self.assertRaises(InvalidOperation):
            op(T.PURCHASE, "0")
        with self.assertRaises(InvalidOperation):
            op(T.REDEEM, "100", None)


if __name__ == "__main__":
    unittest.main()
