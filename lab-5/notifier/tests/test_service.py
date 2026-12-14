"""Проверки текста уведомлений и учёта отписавшихся."""

import asyncio
import unittest

from app.service import Notifier, notification_text, plural_points


def event(op_id, customer="C1", status="applied", delta=124, balance=1530, reason=None):
    return {"operation_id": op_id, "type": "purchase", "customer_id": customer, "store_id": "S1",
            "status": status, "points_delta": delta, "balance_after": balance,
            "reject_reason": reason, "processed_at": "2026-11-10T07:32:06+00:00"}


class TextTest(unittest.TestCase):
    def test_texts(self):
        self.assertEqual(notification_text(event("1")), "Начислено 124 балла, баланс 1\u00a0530")
        self.assertEqual(notification_text(event("1", delta=-21, balance=5)), "Списано 21 балл, баланс 5")
        self.assertEqual(notification_text(event("1", status="rejected", delta=0, reason="limit_exceeded")),
                         "Операция отклонена: limit_exceeded")

    def test_plural(self):
        self.assertEqual([plural_points(n) for n in (1, 2, 5, 11, 12, 21, 22, 25, 111)],
                         ["балл", "балла", "баллов", "баллов", "баллов", "балл", "балла", "баллов", "баллов"])


class NotifierTest(unittest.TestCase):
    def test_unsubscribed_and_duplicates(self):
        n = Notifier(frozenset({"C2"}), 0, 0)
        for e in (event("1"), event("1"), event("2", customer="C2")):
            asyncio.run(n.handle(e))
        self.assertEqual(n.stats(), {"events_received": 3, "notifications_sent": 1})
        self.assertEqual(len(n.for_customer("C1")), 1)
        self.assertEqual(n.for_customer("C2"), [])


if __name__ == "__main__":
    unittest.main()
