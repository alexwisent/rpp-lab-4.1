"""Тесты бизнес-операций, GraphQL-схемы и подписки.

Нужна база PostgreSQL, данные в которой можно удалять:
    TEST_DATABASE_URL=postgresql+asyncpg://food:food@localhost:5432/food python -m unittest -v
Без TEST_DATABASE_URL тесты пропускаются.
"""
import asyncio
import contextlib
import io
import os
import unittest
from decimal import Decimal

TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL")
if TEST_DATABASE_URL:
    os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("SQL_ECHO", "0")

from app import db, events, services, seed  # noqa: E402
from app.db import OrderStatus  # noqa: E402
from app.schema import make_loaders, schema  # noqa: E402


@unittest.skipUnless(TEST_DATABASE_URL, "не задан TEST_DATABASE_URL")
class DbTestCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            await seed.seed()
        self.restaurants = await db.list_restaurants()
        self.menu = await db.list_dishes(self.restaurants[0].id)
        self.other_menu = await db.list_dishes(self.restaurants[1].id)

    async def asyncTearDown(self) -> None:
        await db.engine.dispose()  # у каждого теста свой цикл событий

    async def new_order(self) -> db.Order:
        return await services.create_order(
            self.restaurants[0].id,
            "Тестовый клиент",
            "ул. Тестовая, 1",
            [services.ItemInput(self.menu[0].id, 2), services.ItemInput(self.menu[1].id, 1)],
        )

    async def gql(self, query: str, **variables):
        return await schema.execute(
            query, variable_values=variables, context_value=make_loaders(True)
        )


class ReadTests(DbTestCase):
    async def test_batch_functions(self):
        ids = [r.id for r in self.restaurants[:3]] + [999_999]
        self.assertEqual(set(await db.get_restaurants(ids)), set(ids[:3]))
        orders = await db.list_orders()
        self.assertEqual(len(orders), 100)
        self.assertEqual(orders, sorted(orders, key=lambda o: o.created_at, reverse=True))
        items = await db.get_items_by_orders([o.id for o in orders[:5]])
        self.assertEqual(set(items), {o.id for o in orders[:5]})

    async def test_seed_has_every_status(self):
        for status in OrderStatus:
            self.assertTrue(await db.list_orders(status), status)
        for order in await db.list_orders(OrderStatus.CANCELLED):
            self.assertTrue(order.cancel_reason)


class ServiceTests(DbTestCase):
    async def test_create_order_fixes_prices_and_total(self):
        order = await self.new_order()
        self.assertIs(order.status, OrderStatus.CREATED)
        self.assertEqual(order.total, self.menu[0].price * 2 + self.menu[1].price)
        items = await db.get_items(order.id)
        self.assertEqual([i.price for i in items], [self.menu[0].price, self.menu[1].price])

    async def test_create_order_rules(self):
        rid = self.restaurants[0].id
        cases = [
            [],
            [services.ItemInput(d.id, 1) for d in self.menu] + [services.ItemInput(self.other_menu[0].id, 1)],
            [services.ItemInput(self.menu[0].id, 0)],
            [services.ItemInput(self.menu[0].id, 21)],
            [services.ItemInput(self.menu[0].id, 1), services.ItemInput(self.menu[0].id, 2)],
            [services.ItemInput(self.other_menu[0].id, 1)],
        ]
        for items in cases:
            with self.subTest(items=items), self.assertRaises(services.OrderValidationError):
                await services.create_order(rid, "Клиент", "Адрес", items)
        with self.assertRaises(services.NotFound):
            await services.create_order(999_999, "Клиент", "Адрес", [services.ItemInput(self.menu[0].id, 1)])
        with self.assertRaises(services.NotFound):
            await services.create_order(rid, "Клиент", "Адрес", [services.ItemInput(999_999, 1)])

    async def test_main_path_and_transitions(self):
        order = await self.new_order()
        with self.assertRaises(services.TransitionNotAllowed):
            await services.mark_ready(order.id)
        await services.accept(order.id)
        await services.mark_ready(order.id)
        with self.assertRaises(services.TransitionNotAllowed):
            await services.cancel(order.id, "Поздно отменять")
        done = await services.mark_delivered(order.id)
        self.assertIs(done.status, OrderStatus.DELIVERED)

    async def test_cancel(self):
        order = await self.new_order()
        for reason in ("ok", "x" * 201, "   "):
            with self.subTest(reason=reason), self.assertRaises(services.OrderValidationError):
                await services.cancel(order.id, reason)
        cancelled = await services.cancel(order.id, "Клиент передумал")
        self.assertEqual(cancelled.cancel_reason, "Клиент передумал")
        with self.assertRaises(services.TransitionNotAllowed):
            await services.accept(order.id)
        with self.assertRaises(services.NotFound):
            await services.accept(999_999)


class GraphQLTests(DbTestCase):
    async def test_order_query_with_relations(self):
        order = await self.new_order()
        result = await self.gql(
            """query($id: ID!) { order(id: $id) {
                 id status total createdAt cancelReason
                 restaurant { name dishes { id name price } }
                 items { quantity price amount dish { name restaurant { name } } } } }""",
            id=str(order.id),
        )
        self.assertIsNone(result.errors)
        data = result.data["order"]
        self.assertEqual(data["status"], "CREATED")
        self.assertEqual(len(data["restaurant"]["dishes"]), 10)
        self.assertEqual(Decimal(data["items"][0]["amount"]), self.menu[0].price * 2)
        missing = await self.gql('{ order(id: "999999") { id } }')
        self.assertIsNone(missing.errors)
        self.assertIsNone(missing.data["order"])

    async def test_orders_by_status(self):
        result = await self.gql("{ orders(status: ACCEPTED) { status } }")
        self.assertEqual({o["status"] for o in result.data["orders"]}, {"ACCEPTED"})

    async def test_mutation_errors(self):
        order = await self.new_order()
        await services.cancel(order.id, "Клиент передумал")
        cases = [
            (f'mutation {{ acceptOrder(id: "{order.id}") {{ id }} }}', "acceptOrder", "TRANSITION_NOT_ALLOWED"),
            ('mutation { markOrderReady(id: "999999") { id } }', "markOrderReady", "NOT_FOUND"),
            (f'mutation {{ cancelOrder(id: "{order.id}", reason: "no") {{ id }} }}', "cancelOrder", "VALIDATION_ERROR"),
            (
                f'mutation {{ createOrder(input: {{ restaurantId: "{self.restaurants[0].id}", '
                f'customerName: "К", deliveryAddress: "А", '
                f'items: [{{ dishId: "{self.other_menu[0].id}", quantity: 1 }}] }}) {{ id }} }}',
                "createOrder",
                "VALIDATION_ERROR",
            ),
        ]
        for query, field, code in cases:
            with self.subTest(field=field):
                result = await self.gql(query)
                self.assertEqual(result.data, {field: None})
                self.assertEqual(result.errors[0].extensions["code"], code)
                self.assertEqual(result.errors[0].path, [field])
        state = await self.gql(f'{{ order(id: "{order.id}") {{ status }} }}')
        self.assertEqual(state.data["order"]["status"], "CANCELLED")

    async def test_create_order_and_main_path(self):
        result = await self.gql(
            """mutation($input: CreateOrderInput!) { createOrder(input: $input) { id status total } }""",
            input={
                "restaurantId": str(self.restaurants[0].id),
                "customerName": "Анна",
                "deliveryAddress": "ул. Кирова, 1",
                "items": [{"dishId": str(self.menu[2].id), "quantity": 3}],
            },
        )
        self.assertIsNone(result.errors)
        oid = result.data["createOrder"]["id"]
        self.assertEqual(Decimal(result.data["createOrder"]["total"]), self.menu[2].price * 3)
        for field, status in (("acceptOrder", "ACCEPTED"), ("markOrderReady", "READY"),
                              ("markOrderDelivered", "DELIVERED")):
            step = await self.gql(f'mutation {{ {field}(id: "{oid}") {{ status }} }}')
            self.assertEqual(step.data[field]["status"], status)


class SubscriptionTests(DbTestCase):
    SUB = "subscription($id: ID!) { orderStatusChanged(orderId: $id) { id status } }"

    async def collect(self, order_id) -> list:
        gen = await schema.subscribe(self.SUB, variable_values={"id": str(order_id)},
                                     context_value=make_loaders(True))
        return [r async for r in gen]

    async def test_every_transition_delivered_then_finished(self):
        order = await self.new_order()
        task = asyncio.create_task(self.collect(order.id))
        while events.subscriber_count(order.id) == 0:
            await asyncio.sleep(0.01)
        await asyncio.sleep(0.05)  # подписка успела прочитать текущее состояние
        # быстрые переходы подряд: промежуточные состояния не теряются
        await services.accept(order.id)
        await services.mark_ready(order.id)
        await services.mark_delivered(order.id)
        results = await asyncio.wait_for(task, 5)
        self.assertEqual(
            [r.data["orderStatusChanged"]["status"] for r in results],
            ["CREATED", "ACCEPTED", "READY", "DELIVERED"],
        )
        self.assertEqual(events.subscriber_count(order.id), 0)

    async def test_final_order_sent_once(self):
        order = (await db.list_orders(OrderStatus.DELIVERED))[0]
        results = await asyncio.wait_for(self.collect(order.id), 5)
        self.assertEqual([r.data["orderStatusChanged"]["status"] for r in results], ["DELIVERED"])

    async def test_not_found(self):
        results = await asyncio.wait_for(self.collect(999_999), 5)
        self.assertEqual(results[0].errors[0].extensions["code"], "NOT_FOUND")
        self.assertEqual(events.subscriber_count(999_999), 0)


if __name__ == "__main__":
    unittest.main()
