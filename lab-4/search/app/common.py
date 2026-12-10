"""Общее для всех версий сервиса: проверка параметров и ответ «поиск недоступен»."""

import re

from fastapi import HTTPException
from fastapi.responses import JSONResponse

AIRPORT_RE = re.compile(r"^[A-Z]{3}$")


def validate(origin: str, destination: str) -> None:
    if not AIRPORT_RE.match(origin) or not AIRPORT_RE.match(destination):
        raise HTTPException(422, "Код аэропорта — три латинские заглавные буквы")
    if origin == destination:
        raise HTTPException(422, "Аэропорты вылета и прилёта совпадают")


def unavailable() -> JSONResponse:
    # Не ответил ни один поставщик и в собственной базе нет рейсов на эту дату
    return JSONResponse(status_code=503,
                        content={"detail": "Поиск временно недоступен", "routes": []})

