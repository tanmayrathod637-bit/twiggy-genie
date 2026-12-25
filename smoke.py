import asyncio, httpx, os
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

URL = os.getenv("BASE_URL", "http://127.0.0.1:8000")


async def main():
    async with httpx.AsyncClient(trust_env=False) as h:
        t = (
            await h.post(
                URL + "/api/eval/token",
                json={"city": "Bengaluru", "diet": "veg", "budget": 500},
            )
        ).json()["token"]
        h.headers["Authorization"] = "Bearer " + t
        async with streamable_http_client(URL + "/mcp", http_client=h) as (
            reader,
            writer,
            _,
        ):
            async with ClientSession(reader, writer) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                print([t.name for t in tools])
                assert all(t.outputSchema for t in tools)

                async def run(name, bad=False, **kw):
                    res = await client.call_tool(name, kw)
                    assert res.isError == bad, res.content
                    return res.structuredContent

                await run("search_restaurants")
                await run("get_menu", restaurant_id="R001")
                await run("add_to_cart", dish_id="D0001")
                await run("view_cart")
                await run("place_order", True, confirmation_id="invalid")
                k = (await run("preview_order"))["confirmation_id"]
                order = await run("place_order", confirmation_id=k)
                await run("place_order", True, confirmation_id=k)
                await run("track_order", order_id=order["order_id"])
                assert (await run("cancel_order", order_id=order["order_id"]))[
                    "status"
                ] == "CANCELLED"
                plan = await run("optimize_budget", people=2, budget=500, dessert=True)
                assert (await run("view_cart"))["total"] == 0
                new_bag = await run("add_budget_plan", plan_id=plan["plan_id"])
                assert new_bag["total"] == plan["total"] <= 500
                await run("add_budget_plan", True, plan_id=plan["plan_id"])
                print("MCP OK")


if __name__ == "__main__":
    asyncio.run(main())
