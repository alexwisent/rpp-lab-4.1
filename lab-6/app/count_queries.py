"""Подсчёт SQL-запросов при выполнении запроса A (таблица 6).

Запуск: python -m app.count_queries
Запрос A выполняется для состояний CANCELLED, READY и без состояния —
без загрузчиков (вариант задачи 4.1) и с загрузчиками (задача 4.2).
Считаются только SELECT/INSERT/UPDATE/DELETE, как при подсчёте по журналу.
"""
import asyncio

from sqlalchemy import event

from app import db
from app.schema import make_loaders, schema

QUERY_A = """
query A($status: OrderStatus) {
  orders(status: $status) {
    id status total customerName
    restaurant { name }
    items { quantity price dish { name } }
  }
}
"""

COUNTED = ("SELECT", "INSERT", "UPDATE", "DELETE")
_statements: list[str] = []


@event.listens_for(db.engine.sync_engine, "before_cursor_execute")
def _count(conn, cursor, statement, parameters, context, executemany):
    if statement.lstrip().upper().startswith(COUNTED):
        _statements.append(statement)


async def run(status: str | None, use_dataloaders: bool) -> tuple[int, int]:
    _statements.clear()
    result = await schema.execute(
        QUERY_A,
        variable_values={"status": status},
        context_value=make_loaders(use_dataloaders),
    )
    if result.errors:
        raise RuntimeError(result.errors)
    return len(result.data["orders"]), len(_statements)


async def main() -> None:
    rows = []
    for status in ("CANCELLED", "READY", None):
        orders, without = await run(status, use_dataloaders=False)
        _, with_loaders = await run(status, use_dataloaders=True)
        rows.append((status or "не указано", orders, without, with_loaders))
    await db.engine.dispose()

    print("| Состояние | Число заказов в ответе | SQL-запросов без загрузчиков "
          "| SQL-запросов с загрузчиками |")
    print("|---|---|---|---|")
    for status, orders, without, with_loaders in rows:
        print(f"| {status} | {orders} | {without} | {with_loaders} |")


if __name__ == "__main__":
    asyncio.run(main())
