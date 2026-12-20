"""Заполнение базы: 5 ресторанов по 10 блюд и 100 заказов во всех состояниях.

Запуск: python -m app.seed
Существующие данные удаляются, поэтому команду можно выполнять повторно.
"""
import asyncio
import random
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import text

from app import db
from app.db import OrderStatus

RESTAURANTS = [
    ("Сибирская трапеза", "ул. Ленина, 12", [
        ("Пельмени сибирские", "420.00"), ("Борщ с пампушками", "350.00"),
        ("Строганина из муксуна", "690.00"), ("Котлета по-киевски", "480.00"),
        ("Вареники с картофелем", "310.00"), ("Солянка мясная", "390.00"),
        ("Блины с икрой", "560.00"), ("Морс брусничный", "150.00"),
        ("Медовик", "260.00"), ("Оливье", "290.00"),
    ]),
    ("Траттория Обь", "Красный проспект, 25", [
        ("Пицца Маргарита", "590.00"), ("Пицца Четыре сыра", "720.00"),
        ("Паста карбонара", "540.00"), ("Лазанья", "610.00"),
        ("Ризотто с грибами", "570.00"), ("Минестроне", "380.00"),
        ("Брускетта с томатами", "320.00"), ("Тирамису", "340.00"),
        ("Панна-котта", "290.00"), ("Лимонад домашний", "190.00"),
    ]),
    ("Суши-бар Академ", "Морской проспект, 3", [
        ("Ролл Филадельфия", "650.00"), ("Ролл Калифорния", "560.00"),
        ("Суши с лососем", "180.00"), ("Суши с угрём", "220.00"),
        ("Мисо-суп", "240.00"), ("Рамен с курицей", "490.00"),
        ("Салат чука", "270.00"), ("Гёдза", "360.00"),
        ("Моти", "210.00"), ("Зелёный чай", "120.00"),
    ]),
    ("Бургерная Левый берег", "ул. Немировича-Данченко, 40", [
        ("Классический бургер", "450.00"), ("Чизбургер", "490.00"),
        ("Бургер с беконом", "560.00"), ("Вегетарианский бургер", "470.00"),
        ("Картофель фри", "190.00"), ("Луковые кольца", "210.00"),
        ("Наггетсы", "280.00"), ("Салат Цезарь", "390.00"),
        ("Молочный коктейль", "250.00"), ("Чизкейк", "300.00"),
    ]),
    ("Чайхана Восток", "ул. Гоголя, 8", [
        ("Плов узбекский", "460.00"), ("Лагман", "420.00"),
        ("Манты", "390.00"), ("Шашлык из баранины", "680.00"),
        ("Самса", "160.00"), ("Шурпа", "410.00"),
        ("Салат ачичук", "220.00"), ("Лепёшка тандырная", "90.00"),
        ("Пахлава", "240.00"), ("Чай с чабрецом", "130.00"),
    ]),
]

CUSTOMERS = [
    "Анна Смирнова", "Иван Петров", "Мария Кузнецова", "Дмитрий Соколов",
    "Елена Попова", "Сергей Лебедев", "Ольга Козлова", "Алексей Новиков",
    "Татьяна Морозова", "Павел Волков", "Наталья Зайцева", "Максим Павлов",
]
ADDRESSES = [
    "ул. Кирова, 44, кв. 12", "ул. Фрунзе, 5, кв. 81", "ул. Титова, 17, кв. 3",
    "ул. Кропоткина, 120, кв. 56", "ул. Ватутина, 31, кв. 9", "ул. Блюхера, 71, кв. 104",
    "ул. Пирогова, 2, кв. 15", "ул. Учительская, 19, кв. 47",
]
CANCEL_REASONS = [
    "Клиент передумал", "Слишком долгое ожидание", "Ошибка в адресе доставки",
    "Ресторан не может приготовить блюдо", "Заказ оформлен повторно",
]
# Распределение 100 заказов по состояниям: каждое состояние таблицы 2 присутствует.
STATUS_PLAN = {
    OrderStatus.CREATED: 15,
    OrderStatus.ACCEPTED: 15,
    OrderStatus.READY: 15,
    OrderStatus.DELIVERED: 40,
    OrderStatus.CANCELLED: 15,
}


async def seed() -> None:
    rnd = random.Random(6)
    await db.create_tables()
    async with db.Session() as session, session.begin():
        await session.execute(
            text("TRUNCATE order_items, orders, dishes, restaurants RESTART IDENTITY CASCADE")
        )

        menus: list[list[db.Dish]] = []
        for name, address, dishes in RESTAURANTS:
            restaurant = db.Restaurant(name=name, address=address)
            session.add(restaurant)
            await session.flush()
            menu = [
                db.Dish(restaurant_id=restaurant.id, name=d, price=Decimal(p))
                for d, p in dishes
            ]
            session.add_all(menu)
            menus.append(menu)
        await session.flush()

        statuses = [s for s, n in STATUS_PLAN.items() for _ in range(n)]
        rnd.shuffle(statuses)
        now = db.utcnow()
        for status in statuses:
            menu = rnd.choice(menus)
            chosen = rnd.sample(menu, rnd.randint(1, 5))
            quantities = [rnd.randint(1, 4) for _ in chosen]
            order = db.Order(
                restaurant_id=menu[0].restaurant_id,
                customer_name=rnd.choice(CUSTOMERS),
                delivery_address=rnd.choice(ADDRESSES),
                status=status,
                cancel_reason=(
                    rnd.choice(CANCEL_REASONS) if status is OrderStatus.CANCELLED else None
                ),
                total=sum((d.price * q for d, q in zip(chosen, quantities)), Decimal("0")),
                created_at=now - timedelta(minutes=rnd.randint(1, 30 * 24 * 60)),
            )
            session.add(order)
            await session.flush()
            session.add_all(
                db.OrderItem(order_id=order.id, dish_id=d.id, quantity=q, price=d.price)
                for d, q in zip(chosen, quantities)
            )

    counts = ", ".join(f"{s.value}: {n}" for s, n in STATUS_PLAN.items())
    print(f"Создано ресторанов: {len(RESTAURANTS)}, блюд: {len(RESTAURANTS) * 10}, "
          f"заказов: {len(statuses)} ({counts})")


async def main() -> None:
    try:
        await seed()
    finally:
        await db.engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
