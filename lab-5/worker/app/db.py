"""Таблицы бонусной программы (задача 2.1, п. 1) — SQLAlchemy Core.

Таблицы создаёт worker при запуске (metadata.create_all).
"""

from sqlalchemy import (CheckConstraint, Column, DateTime, Index, Integer, MetaData,
                        Numeric, String, Table, text)

metadata = MetaData()

# Бонусные счета: идентификатор покупателя и баланс в баллах
accounts = Table(
    "accounts", metadata,
    Column("customer_id", String(64), primary_key=True),
    Column("balance", Integer, nullable=False, server_default="0"),
)

# Обработанные операции — и принятые, и отклонённые
operations = Table(
    "operations", metadata,
    Column("operation_id", String(64), primary_key=True),       # номер операции
    Column("type", String(16), nullable=False),                  # purchase / return / redeem
    Column("customer_id", String(64), nullable=False),
    Column("store_id", String(64), nullable=False),
    Column("check_number", String(64), nullable=False),
    Column("amount", Numeric(12, 2)),                            # сумма чека, NUMERIC
    Column("points_delta", Integer, nullable=False),             # изменение баллов
    Column("balance_after", Integer, nullable=False),            # баланс после операции
    Column("status", String(16), nullable=False),                # applied / rejected
    Column("reject_reason", String(32)),                         # причина отказа или NULL
    Column("occurred_at", DateTime(timezone=True), nullable=False),   # время операции на кассе
    Column("processed_at", DateTime(timezone=True), nullable=False),  # время обработки
    CheckConstraint("status IN ('applied', 'rejected')", name="ck_operations_status"),
)

# Номер чека уникален среди принятых покупок, и по одной покупке — один принятый возврат
Index("ux_applied_purchase_check", operations.c.check_number, unique=True,
      postgresql_where=text("type = 'purchase' AND status = 'applied'"))
Index("ux_applied_return_check", operations.c.check_number, unique=True,
      postgresql_where=text("type = 'return' AND status = 'applied'"))
# Последние операции покупателя (GET /accounts/{customer_id} в api)
Index("ix_operations_customer_processed", operations.c.customer_id, operations.c.processed_at.desc())
