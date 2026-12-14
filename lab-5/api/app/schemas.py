"""Проверка формата операции кассы (задача 2.1, п. 3) — только формат, без расчёта баллов."""

from decimal import Decimal
from typing import Literal

from pydantic import (AwareDatetime, BaseModel, ConfigDict, Field, StrictInt,
                      model_validator)

NonEmpty = Field(min_length=1, max_length=64)


class OperationIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    operation_id: str = NonEmpty
    type: Literal["purchase", "return", "redeem"]       # допустимые значения type
    customer_id: str = NonEmpty
    store_id: str = NonEmpty
    check_number: str = NonEmpty
    occurred_at: AwareDatetime                           # время с часовым поясом
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    points: StrictInt | None = Field(default=None, gt=0)  # целое положительное

    @model_validator(mode="after")
    def check_fields_by_type(self):
        # Сумма чека: обязательна для покупки и оплаты баллами, в возврате отсутствует
        if self.type in ("purchase", "redeem") and self.amount is None:
            raise ValueError("amount обязателен для purchase и redeem")
        if self.type == "return" and self.amount is not None:
            raise ValueError("в возврате поле amount отсутствует")
        # Баллы: обязательны только для оплаты баллами
        if self.type == "redeem" and self.points is None:
            raise ValueError("points обязателен для redeem")
        if self.type != "redeem" and self.points is not None:
            raise ValueError("points допустим только для redeem")
        return self

    def to_message(self) -> dict:
        """Тело сообщения: сумма — строкой, чтобы не потерять копейки."""
        return self.model_dump(mode="json", exclude_none=True)
