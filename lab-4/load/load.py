"""Скрипт нагрузки (задача 3.5): asyncio + httpx.AsyncClient.

Режимы:
  closed — C клиентов, каждый отправляет следующий запрос сразу после ответа;
  open   — запросы приходят с заданной интенсивностью (rps), интервалы между
           ними случайные: random.expovariate(rps), ответа не ждём.
Параллельно раз в 100 мс отправляется GET /health.
Перед замером — разогрев (по умолчанию 10 с), его результаты не учитываются.

Примеры:
  python load.py --mode closed --concurrency 10
  python load.py --mode open --rps 5
"""

import argparse
import asyncio
import json
import math
import random
import time
from datetime import date, timedelta

import httpx

AIRPORTS = ["SVO", "DME", "VKO", "LED", "KZN", "OVB", "SVX", "KRR", "AER", "ROV",
            "UFA", "KUF", "CEK", "PEE", "MRV", "VOG", "KJA", "IKT", "KHV", "VVO",
            "TJM", "OMS", "SGC", "NJC", "AAQ", "MCX", "GOJ", "ARH", "MMK", "KGD"]


def percentile(values: list[float], p: float) -> float:
    """Процентиль методом ближайшего ранга: элемент с номером ceil(p/100 · n)."""
    if not values:
        return float("nan")
    ordered = sorted(values)
    rank = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[rank - 1]


class Stats:
    def __init__(self):
        self.times: list[float] = []     # длительности успешных и неуспешных запросов, мс
        self.errors = 0
        self.total = 0

    def add(self, ms: float, ok: bool):
        self.total += 1
        self.times.append(ms)
        if not ok:
            self.errors += 1

    def report(self, title: str, duration: float) -> dict:
        res = {
            "requests": self.total,
            "rps": round(self.total / duration, 2),
            "p50": round(percentile(self.times, 50), 1),
            "p95": round(percentile(self.times, 95), 1),
            "p99": round(percentile(self.times, 99), 1),
            "max": round(max(self.times), 1) if self.times else float("nan"),
            "errors_pct": round(100 * self.errors / self.total, 2) if self.total else 0.0,
        }
        print(f"{title}: запросов {res['requests']}, {res['rps']} в с, "
              f"p50 {res['p50']} мс, p95 {res['p95']} мс, p99 {res['p99']} мс, "
              f"max {res['max']} мс, ошибок {res['errors_pct']} %")
        return res


class Load:
    def __init__(self, args):
        self.args = args
        self.rnd = random.Random(args.seed)
        self.search = Stats()
        self.health = Stats()
        self.recording = False                       # False во время разогрева
        self.stop_at = 0.0
        self.pending: set[asyncio.Task] = set()

    def random_query(self) -> dict:
        origin, destination = self.rnd.sample(AIRPORTS, 2)
        day = date.fromisoformat(self.args.start_date) + timedelta(days=self.rnd.randrange(self.args.days))
        return {"origin": origin, "destination": destination, "date": day.isoformat()}

    async def one(self, client, path, params, stats):
        record = self.recording                      # учитываем запросы, начатые после разогрева
        started = time.perf_counter()
        try:
            r = await client.get(path, params=params, timeout=self.args.timeout)
            ok = r.status_code == 200
        except httpx.HTTPError:
            ok = False                               # тайм-аут 30 с или обрыв соединения
        ms = (time.perf_counter() - started) * 1000
        if record:
            stats.add(ms, ok)

    async def closed_client(self, client):
        while time.perf_counter() < self.stop_at:
            await self.one(client, "/search", self.random_query(), self.search)

    async def open_generator(self, client):
        while time.perf_counter() < self.stop_at:
            task = asyncio.create_task(self.one(client, "/search", self.random_query(), self.search))
            self.pending.add(task)
            task.add_done_callback(self.pending.discard)
            await asyncio.sleep(self.rnd.expovariate(self.args.rps))   # пуассоновский поток

    async def health_probe(self, client):
        while time.perf_counter() < self.stop_at:
            task = asyncio.create_task(self.one(client, "/health", None, self.health))
            self.pending.add(task)
            task.add_done_callback(self.pending.discard)
            await asyncio.sleep(0.1)                 # раз в 100 мс

    async def run(self):
        a = self.args
        limits = httpx.Limits(max_connections=None, max_keepalive_connections=None)
        async with httpx.AsyncClient(base_url=a.url, limits=limits) as client:
            start = time.perf_counter()
            self.stop_at = start + a.warmup + a.duration

            async def switch_on():                   # конец разогрева
                await asyncio.sleep(a.warmup)
                self.recording = True

            if a.mode == "closed":
                workers = [self.closed_client(client) for _ in range(a.concurrency)]
            else:
                workers = [self.open_generator(client)]
            await asyncio.gather(switch_on(), self.health_probe(client), *workers)
            # Дожидаемся запросов, отправленных до конца замера
            if self.pending:
                await asyncio.wait(self.pending, timeout=a.timeout + 1)

        mode = f"закрытая модель, C={a.concurrency}" if a.mode == "closed" else f"открытая модель, {a.rps} запр./с"
        print(f"=== {a.label or a.url}: {mode}, замер {a.duration} с после разогрева {a.warmup} с")
        res = {"label": a.label, "mode": a.mode, "concurrency": a.concurrency, "rps_target": a.rps,
               "search": self.search.report("/search", a.duration),
               "health": self.health.report("/health", a.duration)}
        if a.json:
            with open(a.json, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(res, ensure_ascii=False) + "\n")


def main():
    p = argparse.ArgumentParser(description="Нагрузочный тест сервиса поиска")
    p.add_argument("--url", default="http://localhost:8000")
    p.add_argument("--mode", choices=["closed", "open"], default="closed")
    p.add_argument("--concurrency", "-c", type=int, default=10, help="число клиентов (closed)")
    p.add_argument("--rps", type=float, default=5.0, help="интенсивность (open)")
    p.add_argument("--duration", type=float, default=60.0, help="длительность замера, с")
    p.add_argument("--warmup", type=float, default=10.0, help="разогрев, с")
    p.add_argument("--timeout", type=float, default=30.0, help="тайм-аут запроса, с")
    p.add_argument("--start-date", default="2027-01-01")
    p.add_argument("--days", type=int, default=120)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--label", default="")
    p.add_argument("--json", default="", help="дописать результат в файл (JSON Lines)")
    asyncio.run(Load(p.parse_args()).run())


if __name__ == "__main__":
    main()
