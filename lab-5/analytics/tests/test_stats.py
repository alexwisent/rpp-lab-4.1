"""Проверки статистики магазинов."""

import unittest

from app.stats import Analytics


def event(op_id, type_, status, delta, store="S1"):
    return {"operation_id": op_id, "type": type_, "customer_id": "C1", "store_id": store,
            "status": status, "points_delta": delta, "balance_after": 0, "reject_reason": None,
            "processed_at": "2026-11-10T07:32:06+00:00"}


class StatsTest(unittest.TestCase):
    def test_store_stats(self):
        a = Analytics()
        for e in (event("1", "purchase", "applied", 124), event("2", "redeem", "applied", -50),
                  event("3", "return", "applied", -124), event("4", "redeem", "rejected", 0),
                  event("4", "redeem", "rejected", 0),          # повтор не учитывается
                  event("5", "purchase", "applied", 10, store="S2")):
            a.handle_event(e)
        s1 = a.store("S1")
        self.assertEqual((s1["purchases"], s1["returns"], s1["redeems"], s1["rejected"]), (1, 1, 1, 1))
        self.assertEqual((s1["points_accrued"], s1["points_returned"], s1["points_redeemed"]), (124, 124, 50))
        self.assertEqual([s["store_id"] for s in a.all_stores()], ["S1", "S2"])
        self.assertIsNone(a.store("S9"))
        self.assertEqual(a.received, 6)


if __name__ == "__main__":
    unittest.main()
