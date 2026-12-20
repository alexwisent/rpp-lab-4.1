# Лабораторная работа №6. Реализация GraphQL-интерфейса

Сервис доставки еды из ресторанов: GraphQL-интерфейс на FastAPI и strawberry-graphql,
данные в PostgreSQL (SQLAlchemy 2.0, asyncpg), пакетная загрузка связанных данных
через DataLoader и подписка на изменение состояния заказа по WebSocket.

## Структура

```
lab-6/
  app/
    main.py           # приложение FastAPI, GraphQLRouter на /graphql (GraphiQL включён)
    db.py             # таблицы restaurants, dishes, orders, order_items и функции чтения
    services.py       # create_order, accept, mark_ready, mark_delivered, cancel + исключения
    events.py         # subscribe / unsubscribe / publish на asyncio.Queue
    schema.py         # типы, Query, Mutation, Subscription, загрузчики, коды ошибок
    seed.py           # python -m app.seed — 5 ресторанов × 10 блюд, 100 заказов
    count_queries.py  # python -m app.count_queries — подсчёт SQL-запросов для таблицы 6
  tests/test_app.py   # тесты сервисов, схемы и подписки (нужен PostgreSQL)
  Dockerfile
  docker-compose.yml
  requirements.txt
```

Модули `db` и `services` не импортируют `strawberry`. Обработчики запросов читают данные
только через `db`, обработчики мутаций только вызывают функции `services`.

## Запуск в Docker

```bash
cd lab-6
docker compose up -d --build
docker compose run --rm api python -m app.seed
```

GraphiQL: http://localhost:8000/graphql. SQL-запросы видны в журнале: `docker compose logs -f api`.

Переменные окружения сервиса `api`:

| Переменная | По умолчанию | Назначение |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://food:food@postgres:5432/food` | подключение к PostgreSQL |
| `SQL_ECHO` | `1` | `echo=True` в `create_async_engine` — вывод SQL в журнал |
| `DATALOADERS` | `1` | `0` — связанные поля загружаются по одному идентификатору (задача 4.1) |

## Запуск без Docker

```bash
cd lab-6
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
export DATABASE_URL=postgresql+asyncpg://food:food@localhost:5432/food
python -m app.seed
uvicorn app.main:app --port 8000 --workers 1
```

## Тесты

```bash
TEST_DATABASE_URL=postgresql+asyncpg://food:food@localhost:5432/food python -m unittest -v
```

Тесты перезаполняют базу, поэтому указывайте отдельную тестовую базу.

## Ошибки (таблица 5)

| Исключение `services` | `extensions.code` |
|---|---|
| `NotFound` | `NOT_FOUND` |
| `TransitionNotAllowed` | `TRANSITION_NOT_ALLOWED` |
| `OrderValidationError` | `VALIDATION_ERROR` |
| любое другое | `INTERNAL_ERROR`, сообщение «Internal error» |

## Таблица 6. Число SQL-запросов при выполнении запроса A

```bash
docker compose run --rm -e SQL_ECHO=0 api python -m app.count_queries
```

Скрипт выполняет запрос A в обоих вариантах и считает строки SELECT/INSERT/UPDATE/DELETE,
то есть то же, что подсчёт по журналу. Результат на данных `app.seed`:

| Состояние | Число заказов в ответе | SQL-запросов без загрузчиков | SQL-запросов с загрузчиками |
|---|---|---|---|
| CANCELLED | 15 | 80 | 4 |
| READY | 15 | 74 | 4 |
| не указано | 100 | 509 | 4 |

Без загрузчиков: 1 запрос заказов + по одному запросу ресторана и позиций на каждый заказ
+ по запросу на блюдо каждой позиции, то есть 1 + 2N + число позиций. С загрузчиками
всегда 4 запроса: заказы, рестораны (`IN`), позиции (`IN`), блюда (`IN`).

Чтобы посчитать по журналу вручную, запустите `api` с `DATALOADERS=0`, выполните
запрос A в GraphiQL и посчитайте строки `SELECT` в `docker compose logs api`.

## Запросы для раздела VII

Запрос A:

```graphql
query A($status: OrderStatus) {
  orders(status: $status) {
    id status total customerName
    restaurant { name }
    items { quantity price dish { name } }
  }
}
```

Variables: `{ "status": "CANCELLED" }`, `{ "status": "READY" }` или `{}`.

7.1.1. Заказ со всеми связанными данными:

```graphql
{
  order(id: "1") {
    id status total createdAt customerName deliveryAddress cancelReason
    restaurant { id name address dishes { id name price } }
    items { quantity price amount dish { id name price } }
  }
}
```

7.1.2. Заказы в состоянии ACCEPTED:

```graphql
{ orders(status: ACCEPTED) { id status total customerName createdAt } }
```

7.2.1. Создание заказа и основной путь (блюда 1–10 принадлежат ресторану 1):

```graphql
mutation {
  createOrder(input: {
    restaurantId: "1", customerName: "Анна Смирнова", deliveryAddress: "ул. Кирова, 44, кв. 12",
    items: [{ dishId: "1", quantity: 2 }, { dishId: "8", quantity: 1 }]
  }) { id status total items { dish { name } quantity price amount } }
}
```

```graphql
mutation { acceptOrder(id: "101") { id status } }
mutation { markOrderReady(id: "101") { id status } }
mutation { markOrderDelivered(id: "101") { id status } }
```

7.2.2. Блюдо другого ресторана → `VALIDATION_ERROR`:

```graphql
mutation {
  createOrder(input: {
    restaurantId: "1", customerName: "Иван", deliveryAddress: "ул. Фрунзе, 5",
    items: [{ dishId: "11", quantity: 1 }]
  }) { id }
}
```

7.2.3. Недопустимое событие → `TRANSITION_NOT_ALLOWED`, затем проверка состояния
(идентификатор отменённого заказа возьмите из `orders(status: CANCELLED) { id }`):

```graphql
mutation { acceptOrder(id: "<id отменённого заказа>") { id status } }
```

```graphql
{ order(id: "<id отменённого заказа>") { id status cancelReason } }
```

7.2.4. Несуществующий заказ → `NOT_FOUND`:

```graphql
mutation { markOrderReady(id: "999999") { id status } }
```

7.3. Подписка (первая вкладка GraphiQL), затем мутации основного пути во второй вкладке:

```graphql
subscription {
  orderStatusChanged(orderId: "102") { id status total restaurant { name } }
}
```

Подписка сразу присылает текущее состояние `CREATED`, затем `ACCEPTED`, `READY`,
`DELIVERED` и завершается. Для заказа в конечном состоянии приходит одно сообщение.
Состояние в сообщении берётся из события `OrderStatusChanged`, поэтому при быстрых
переходах промежуточные состояния не теряются.
