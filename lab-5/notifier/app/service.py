"""Уведомления покупателям (задача 3.2): текст, имитация отправки, хранение в памяти."""

import asyncio
import logging
import random
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

log = logging.getLogger("notifier")


def plural_points(n: int) -> str:
    """1 балл, 2 балла, 5 баллов, 11 баллов, 21 балл."""
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return "балл"
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "балла"
    return "баллов"


def format_number(n: int) -> str:
    """1530 -> «1 530» (разряды через пробел)."""
    return f"{n:,}".replace(",", "\u00a0")


def notification_text(event: dict) -> str:
    if event["status"] == "rejected":
        return f"Операция отклонена: {event['reject_reason']}"
    delta, balance = event["points_delta"], event["balance_after"]
    verb = "Списано" if delta < 0 else "Начислено"
    return f"{verb} {format_number(abs(delta))} {plural_points(delta)}, баланс {format_number(balance)}"


@dataclass
class Notification:
    customer_id: str
    operation_id: str
    text: str
    sent_at: str


class Notifier:
    def __init__(self, unsubscribed=frozenset(), min_delay_ms=200, max_delay_ms=1500):
        self.unsubscribed = unsubscribed
        self.min_delay_ms, self.max_delay_ms = min_delay_ms, max_delay_ms
        self.notifications: dict[str, list[Notification]] = {}   # покупатель -> уведомления
        self.seen: set[str] = set()     # номера операций: повторно доставленное событие не дублируется
        self.received = 0               # получено событий
        self.sent = 0                   # отправлено уведомлений

    async def handle(self, event: dict) -> None:
        customer_id, operation_id = event["customer_id"], event["operation_id"]
        text = notification_text(event)
        self.received += 1
        if operation_id in self.seen:
            log.info("Повтор события %s — уведомление уже отправлено", operation_id)
            return
        self.seen.add(operation_id)
        if customer_id in self.unsubscribed:
            log.info("%s отписан от уведомлений, событие %s пропущено", customer_id, operation_id)
            return
        # Имитация отправки: случайная задержка и запись в журнал
        await asyncio.sleep(random.uniform(self.min_delay_ms, self.max_delay_ms) / 1000)
        note = Notification(customer_id, operation_id, text, datetime.now(timezone.utc).isoformat())
        self.notifications.setdefault(customer_id, []).append(note)
        self.sent += 1
        log.info("Уведомление %s: %s", customer_id, text)

    def for_customer(self, customer_id: str) -> list[dict]:
        return [asdict(n) for n in self.notifications.get(customer_id, [])]

    def stats(self) -> dict:
        return {"events_received": self.received, "notifications_sent": self.sent}
