"""Статистика по магазинам (задача 3.3), хранится в памяти."""

from dataclasses import asdict, dataclass


@dataclass
class StoreStats:
    store_id: str
    purchases: int = 0          # принятые покупки
    returns: int = 0            # принятые возвраты
    redeems: int = 0            # принятые оплаты баллами
    rejected: int = 0           # отклонённые операции (любого вида)
    points_accrued: int = 0     # начислено баллов за покупки
    points_returned: int = 0    # списано баллов при возвратах
    points_redeemed: int = 0    # потрачено баллов на оплату покупок


class Analytics:
    def __init__(self):
        self.stores: dict[str, StoreStats] = {}
        self.seen: set[str] = set()     # повторно доставленное событие не учитывается дважды
        self.received = 0

    def handle_event(self, event: dict) -> None:
        self.received += 1
        if event["operation_id"] in self.seen:
            return
        self.seen.add(event["operation_id"])
        store = self.stores.setdefault(event["store_id"], StoreStats(event["store_id"]))
        if event["status"] == "rejected":
            store.rejected += 1                    # суммы баллов не меняются
            return
        delta = int(event["points_delta"])
        if event["type"] == "purchase":
            store.purchases += 1
            store.points_accrued += delta
        elif event["type"] == "return":
            store.returns += 1
            store.points_returned += abs(delta)    # суммы храним неотрицательными
        elif event["type"] == "redeem":
            store.redeems += 1
            store.points_redeemed += abs(delta)

    async def handle(self, event: dict) -> None:
        self.handle_event(event)

    def all_stores(self) -> list[dict]:
        return [asdict(s) for s in sorted(self.stores.values(), key=lambda s: s.store_id)]

    def store(self, store_id: str) -> dict | None:
        s = self.stores.get(store_id)
        return asdict(s) if s else None
