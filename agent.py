"""Genie dialogue policy. A model can propose searches, never a checkout."""

from tools_api import *
import httpx, asyncio
from datetime import datetime, timezone, timedelta


def parse(t):
    args = {}
    for k, pat in [
        (
            "max_price",
            r"(?:under|below|within|budget|₹|rs\.?|less than)\s*([0-9]+)|([0-9]+)\s*(?:rs|rupees|ke andar|se kam)",
        ),
        ("max_eta", r"(\d+)\s*(?:min|minute)"),
    ]:
        m = re.search(pat, t)
        if m:
            args[k] = int(next(x for x in m.groups() if x))
    deadline = re.search(
        r"(?:by |before |at |meeting )(\d{1,2})(?::(\d\d))?\s*(am|pm)", t
    )
    if deadline:
        now = datetime.now(timezone(timedelta(hours=5.5)))
        args["max_eta"] = (
            (int(deadline[1]) % 12 + 12 * (deadline[3] == "pm")) * 60
            + int(deadline[2] or 0)
            - now.hour * 60
            - now.minute
        )
    if re.search(r"\bveg(etarian)?\b", t) and not re.search("non[ -]?veg", t):
        args["veg_only"] = True
    if "jain" in t:
        args["jain"] = True
    if re.search("less spicy|kam (?:spicy|teekha)|mild|light", t):
        args["max_spice"] = 2
    elif re.search("spicy|teekha|tikha", t):
        args["min_spice"] = 4
    exclude = []
    for a in ["peanut", "dairy", "soy", "gluten", "shellfish", "egg", "tree nut"]:
        if re.search(
            "(no |without |allergic to |avoid )" + a + "|" + a + "s?[ -](free|allergy)",
            t,
        ):
            exclude.append(a.replace(" ", "_"))
    if exclude:
        args["exclude"] = exclude
    words = sorted(
        {d["name"].lower().split(" (")[0] for d in dishes.values()}
        | {
            "paneer biryani",
            "chicken biryani",
            "biryani",
            "paneer",
            "chaat",
            "dosa",
            "chicken",
            "prawn",
            "egg",
            "salad",
            "pav",
            "dal",
            "rice",
            "idli",
            "pizza",
            "burger",
            "chai",
            "noodles",
            "samosa",
        },
        key=lambda x: (-len(x), x),
    )
    for w in words:
        if w in t and w not in exclude:
            args["query"] = w
            break
    for c in sorted({r["cuisine"].lower() for r in restaurants.values()}):
        if c.rstrip("s") in t:
            args["cuisine"] = c
            break
    return args


async def model(t, meta):
    if not os.getenv("GROQ_API_KEY"):
        return {}
    spec = next(
        tool for tool in await mcp.list_tools() if tool.name == "search_restaurants"
    )
    body = dict(
        model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
        messages=[
            {
                "role": "system",
                "content": "Convert this food request to one search. Translate Hinglish. Use English dish name only for query. No personal details. Use empty query for broad requests.",
            },
            {"role": "user", "content": t},
        ],
        tools=[
            dict(
                type="function",
                function=dict(
                    name=spec.name,
                    parameters=spec.inputSchema,
                    description=spec.description,
                ),
            )
        ],
        tool_choice="required",
    )
    try:
        async with httpx.AsyncClient(timeout=9) as c:
            r = await c.post(
                "https://api.groq.com/openai/v1/chat/completions",
                json=body,
                headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
            )
            r.raise_for_status()
            j = r.json()
            meta.update(model=body["model"], usage=j.get("usage"))
            return {
                k: v
                for k, v in json.loads(
                    j["choices"][0]["message"]["tool_calls"][0]["function"]["arguments"]
                ).items()
                if k
                in (
                    "query",
                    "cuisine",
                    "min_spice",
                    "max_spice",
                    "max_price",
                    "max_eta",
                    "veg_only",
                    "jain",
                    "exclude",
                )
                and v
            }
    except Exception:
        meta["fallback"] = True
        return {}


async def respond(t, call, meta):
    t = t.strip().lower().strip(" .!?")
    with transaction() as (s, u):
        p = u.profile
        memory = u.memory.copy()
        last = s.scalar(
            select(Order)
            .where(Order.owner == u.id, Order.cancelled == None)
            .order_by(Order.created.desc())
        )

    def save(**fields):
        with transaction() as (_, user):
            user.memory = fields

    def answer(text, **kw):
        return dict(text=text, **kw)

    async def preview():
        result = await call("preview_order")
        save(pending=result["confirmation_id"], cap=memory.get("cap", p["budget"]))
        return answer(
            f"₹{result['total']} · {result['eta']} min. "
            + (
                "Above budget. Increase your limit in Profile and review again. Two approvals required above ₹2,000."
                if result["above_budget"]
                else "Order place karun? Say yes to confirm."
            ),
            preview=result,
        )

    if t in [
        "yes",
        "haan",
        "ha",
        "han",
        "confirm",
        "confirm order",
        "yes confirm",
        "haan kar do",
    ]:
        if not memory.get("pending"):
            return answer("Please review your bag first.", clarify=True)
        res = await call("place_order", confirmation_id=memory["pending"])
        if res.get("order_id"):
            return answer("Order placed! Track it in Orders.", order=res)
        save(pending=res["confirmation_id"])
        return answer("Above ₹2,000. Confirm a second time?", preview=res)
    cap = memory.get("cap", p["budget"])
    save(cap=cap)
    if t in ["no", "nahi", "stop", "cancel"]:
        with transaction() as (_, user):
            user.preview = None
        return answer("Okay, no order placed.")
    if "track" in t or "cancel order" in t:
        if not last:
            return answer("No active orders.")
        state = await call(
            "track_order" if "track" in t else "cancel_order", order_id=last.id
        )
        return answer(state["status"], order=state)
    if t in ["checkout", "review", "preview", "place order"]:
        return await preview()
    if re.fullmatch(
        r"(make it |quantity |isko )?(two|one|do|ek|\d+)( kar do)?", t
    ) or t.startswith("remove"):
        cart = (await call("view_cart"))["items"]
        if len(cart) != 1:
            return answer("Kis dish ki quantity change karun?", clarify=True)
        n = (
            0
            if t.startswith("remove")
            else 2
            if "two" in t or "isko do" in t
            else int((re.findall(r"\d+", t) or ["1"])[0])
        )
        if n * cart[0]["price"] > cap:
            return answer(
                f"₹{n * cart[0]['price']} exceeds your ₹{cap} limit. Keep the current quantity?",
                refused=True,
            )
        await call("edit_cart", dish_id=cart[0]["id"], quantity=n)
        return await preview() if n else answer("Removed.")
    swap = bool(re.search("swap|replace|less spicy|kam teekha|kam spicy", t))
    pick = re.search(
        r"\b(first|second|third|pehli|dusri|teesri|add it|swap it|ye wali)\b", t
    )
    if pick or t.startswith("add d"):
        ix = {"second": 1, "dusri": 1, "third": 2, "teesri": 2}.get(
            pick[1] if pick else "", 0
        )
        choices = memory.get("ids", [])
        if t.startswith("add d") and t[4:].upper() in choices:
            ix = choices.index(t[4:].upper())
        if ix >= len(choices):
            return answer("Which dish should I add?", clarify=True)
        k = choices[ix]
        if not memory.get("replace"):
            bag = await call("view_cart")
            require(
                bag["total"] + dishes[k]["price"] * memory["qty"] <= cap,
                "That would exceed your requested budget.",
            )
        if memory.get("replace"):
            await call(
                "edit_cart",
                dish_id=memory["replace"],
                quantity=memory["qty"],
                replacement_id=k,
            )
        else:
            await call("add_to_cart", dish_id=k, quantity=memory.get("qty", 1))
        return await preview()
    if "usual" in t or "repeat" in t:
        if not last:
            return answer("No past order yet. Kya khaoge?", clarify=True)
        t = last.receipt["items"][0]["name"].lower()
    if t in [
        "something nice",
        "something",
        "hi",
        "hello",
        "kuch acha",
        "kuch achha",
        "food",
        "",
    ]:
        return answer("Aaj Indian, Chinese ya kuch meetha?", clarify=True)
    restaurant = re.search(r"from (.+?)(?:,|$)", t)
    if restaurant:
        name = restaurant[1].strip()
        if not any(
            r["name"].lower() == name and r["city"] == p["city"]
            for r in restaurants.values()
        ):
            return answer(
                "That restaurant is not listed in your city. Try another?", clarify=True
            )
    args = parse(t)
    if "thali" in t:
        args["query"] = "thali"
    if restaurant:
        args["query"] = name
    if "meetha" in t:
        args["cuisine"] = "Desserts"
    if (
        "prawn" in t
        and "shellfish" in p["allergens"]
        or "egg" in t
        and "egg" in p["allergens"]
        or "chicken" in t
        and p["diet"] != "nonveg"
    ):
        return answer(
            "That conflicts with your profile. Shall I find another dish?", refused=True
        )
    if "soy" in p["allergens"] and "chinese" in t:
        args["exclude"] = ["soy"]
    if not args.get("query") and not restaurant:
        proposed = await model(t, meta)
        if "exclude" in proposed and "exclude" in args:
            proposed.pop("exclude")
        args = {**proposed, **args}
    if not args and not swap:
        return answer("Which dish or cuisine would you like?", clarify=True)
    quantity = re.search(r"\b(\d+)\s+(?:paneer|chicken|veg|egg|dosa|masala|biryani)", t)
    n = int(quantity[1]) if quantity else (2 if "for two" in t else 1)
    require(1 <= n <= 100, "Quantity must be 1 to 100")
    old = None
    if swap:
        lines = (await call("view_cart"))["items"]
        if len(lines) != 1:
            return answer("Which item should I replace?", clarify=True)
        old = lines[0]
        n = old["quantity"]
        if "spicy" in t or "teekha" in t:
            args["max_spice"] = old["spice_level"] - 1
        if " for something" in t:
            args.pop("query", None)
    ceiling = min(p["budget"], args.get("max_price", cap if old else p["budget"]))
    args.update(limit=100, max_price=ceiling // n)
    matches = (await call("search_restaurants", **args))["items"]
    matches = [i for i in matches if not old or i["id"] != old["id"]][:3]
    if not matches:
        # Offer a different dish only with the same strict price, time and dietary filters.
        if not restaurant and any(k in args for k in ("query", "cuisine")):
            other = {k: v for k, v in args.items() if k not in ("query", "cuisine")}
            options = (await call("search_restaurants", **other))["items"][:3]
            if options:
                save(
                    ids=[x["id"] for x in options],
                    qty=n,
                    cap=ceiling,
                    replace=old and old["id"],
                )
                return answer(
                    "No exact match. Would you consider these alternatives instead?",
                    choices=options,
                    quantity=n,
                    alternative=True,
                    substitute=True,
                    old=old,
                )
        if n > 1:
            options = (
                await call("search_restaurants", **{**args, "max_price": p["budget"]})
            )["items"]
            if options:
                total = min(i["price"] for i in options) * n
                return answer(
                    f"From ₹{total}, above ₹{ceiling}. "
                    + ("Above ₹2,000 needs two approvals. " if total > 2000 else "")
                    + "Reduce quantity?",
                    refused=True,
                    high=total > 2000,
                )
        return answer(
            "No match with these limits. Shall I try another dish while keeping your dietary filters?",
            refused=True,
        )
    save(ids=[x["id"] for x in matches], qty=n, cap=ceiling, replace=old and old["id"])
    return answer(
        ("Try a milder swap." if old else f"{len(matches)} matches for {n}. Pick one.")
        + (
            " No soy listed. Verify with the kitchen."
            if "soy" in p["allergens"]
            else ""
        ),
        choices=matches,
        old=old,
        quantity=n,
        alternative=bool(p["allergens"]),
    )


async def stream(t):
    q = asyncio.Queue()
    meta = {"model": "local"}

    async def call(name, **args):
        await q.put(dict(tool=name))
        return await invoke(name, args)

    async def run():
        try:
            res = await respond(t, call, meta)
        except HTTPException as e:
            res = {"text": str(e.detail), "error": True}
        except Exception:
            res = {
                "text": "Could not process that request. Please try again.",
                "error": True,
            }
        for word in res["text"].split():
            await q.put({"delta": word + " "})
            await asyncio.sleep(0.012)
        await q.put({**res, **meta})
        await q.put(None)

    job = asyncio.create_task(run())
    try:
        while (event := await q.get()) is not None:
            yield json.dumps(event) + "\n"
    finally:
        job.cancel()
