"""Описание таблиц для чтения (создаёт их worker).

У api своя кодовая база, поэтому описание таблиц повторено здесь —
только нужные для чтения столбцы.
"""

from sqlalchemy import Column, DateTime, Integer, MetaData, Numeric, String, Table

metadata = MetaData()

accounts = Table(
    "accounts", metadata,
    Column("customer_id", String(64), primary_key=True),
    Column("balance", Integer),
)

operations = Table(
    "operations", metadata,
    Column("operation_id", String(64), primary_key=True),
    Column("type", String(16)),
    Column("customer_id", String(64)),
    Column("store_id", String(64)),
    Column("check_number", String(64)),
    Column("amount", Numeric(12, 2)),
    Column("points_delta", Integer),
    Column("balance_after", Integer),
    Column("status", String(16)),
    Column("reject_reason", String(32)),
    Column("occurred_at", DateTime(timezone=True)),
    Column("processed_at", DateTime(timezone=True)),
)
