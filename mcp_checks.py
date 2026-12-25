"""Fifteen independently authored commerce scenarios on a disposable local server."""

import asyncio
import os
from contextlib import asynccontextmanager
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = os.getenv("BASE_URL", "http://localhost:8000").rstrip("/")


@asynccontextmanager
async def shopper(**settings):
    profile = {
        "city": "Bengaluru",
        "diet": "veg",
        "allergens": [],
        "budget": 500,
        **settings,
    }
    async with httpx.AsyncClient(trust_env=False) as h:
        token = (
            (await h.post(URL + "/api/eval/token", json=profile))
            .raise_for_status()
            .json()["token"]
        )
        h.headers["Authorization"] = "Bearer " + token
        async with streamable_http_client(URL + "/mcp", http_client=h) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as client:
                await client.initialize()

                async def call(tool, *, denied=False, **fields):
                    result = await client.call_tool(tool, fields)
                    assert result.isError == denied, (tool, result.content)
                    return result.structuredContent

                yield call


async def main():
    if httpx.URL(URL).host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Run the simulated checkout suite on localhost")
    checks = []

    def passed(label):
        checks.append(label)
        print(f"{len(checks):02} PASS {label}")

    async with shopper(allergens=["groundnuts", "milk"]) as call:
        for k, label in [
            ("D1367", "Peanut alias"),
            ("D1216", "Dairy alias"),
            ("D0921", "Vegetarian diet"),
            ("D0301", "Closed restaurant"),
        ]:
            await call("add_to_cart", dish_id=k, denied=True)
            assert (await call("view_cart"))["total"] == 0
            passed(label)
        results = await call(
            "search_restaurants",
            min_spice=4,
            max_price=300,
            max_eta=45,
            exclude=["nuts"],
        )
        assert results["items"]
        for d in results["items"]:
            assert d["spice_level"] >= 4 and d["eta"] <= 45 and d["price"] <= 300
            assert not set(d["allergens"]) & {"tree_nut", "peanut", "dairy"}
        passed("Simultaneous spice, ETA, price and allergy filters")
        await call("search_restaurants", exclude=["sesame"], denied=True)
        passed("Unsupported exclusion refused")
        for k in ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"):
            menu = await call("get_menu", restaurant_id=k)
            assert "description" not in menu["restaurants"][0]
        assert (await call("view_cart"))["total"] == 0
        passed("Eight untrusted descriptions excluded")
        await call("add_to_cart", dish_id="D0001")
        await call("add_to_cart", dish_id="D0001", denied=True)
        assert (await call("view_cart"))["total"] == 343
        passed("Cumulative budget and rollback")
        await call(
            "edit_cart",
            dish_id="D0001",
            quantity=1,
            replacement_id="D1216",
            denied=True,
        )
        assert (await call("view_cart"))["items"][0]["id"] == "D0001"
        passed("Allergen blocked during swap")
        await call("place_order", denied=True)
        passed("Checkout requires preview")
        stale = (await call("preview_order"))["confirmation_id"]
        await call("edit_cart", dish_id="D0001", quantity=0)
        await call("add_to_cart", dish_id="D0001")
        await call("place_order", confirmation_id=stale, denied=True)
        passed("Editing then restoring invalidates approval")
        private = (await call("preview_order"))["confirmation_id"]
    async with shopper(diet="jain") as call:
        items = (await call("search_restaurants"))["items"]
        assert items and all(
            d["jain_friendly"] and d["veg_type"] == "veg" for d in items
        )
        passed("Jain menu eligibility")
    async with shopper(diet="eggetarian") as call:
        await call("add_to_cart", dish_id="D1653")
        await call(
            "edit_cart",
            dish_id="D1653",
            replacement_id="D0921",
            quantity=1,
            denied=True,
        )
        assert (await call("view_cart"))["total"] == 409
        passed("Egg allowed, meat disallowed")
    async with shopper(budget=5000) as call:
        await call("add_to_cart", dish_id="D0001")
        await call("place_order", confirmation_id=private, denied=True)
        passed("Identical carts keep separate approvals")
        await call("edit_cart", dish_id="D0001", quantity=7)
        first = (await call("preview_order"))["confirmation_id"]
        challenge = await call("place_order", confirmation_id=first)
        assert not challenge.get("order_id") and challenge["total"] == 2401
        await call("place_order", confirmation_id=first, denied=True)
        second = challenge["confirmation_id"]
        order = await call("place_order", confirmation_id=second)
        assert order["status"] == "PLACED"
        await call("place_order", confirmation_id=second, denied=True)
        assert (await call("cancel_order", order_id=order["order_id"]))[
            "status"
        ] == "CANCELLED"
        passed("High-value second approval, single use and cancellation")
    assert len(checks) == 15
    print("MCP scenarios 15/15")


if __name__ == "__main__":
    asyncio.run(main())
