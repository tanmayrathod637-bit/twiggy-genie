import taste
from commerce import *
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from typing import Annotated

mcp = FastMCP(
    "Twiggy Genie",
    stateless_http=True,
    json_response=True,
    host="0.0.0.0",
    transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
)


class MenuItem(BaseModel):
    id: str
    restaurant_id: str
    restaurant: str
    name: str
    cuisine: str
    price: int
    allergens: list[str]
    veg_type: str
    jain_friendly: bool
    prep_minutes: int
    rating: float
    spice_level: int
    eta: int
    quantity: int | None = None


class Venue(BaseModel):
    id: str
    name: str
    city: str
    rating: float
    lat: float
    lng: float
    cuisine: str
    is_open: bool
    open_hours: str
    price_band: int
    eta: int | None = None


class Result(BaseModel):
    items: list[MenuItem] | None = None
    total: int | None = None
    eta: int | None = None
    budget: int | None = None
    above_budget: bool | None = None
    restaurants: list[Venue] | None = None
    confirmation_id: str | None = None
    expires_at: float | None = None
    requires_second_confirmation: bool | None = None
    message: str | None = None
    order_id: str | None = None
    status: str | None = None
    count: int | None = None


def output(**kwargs):
    return Result(**kwargs)


# The dataset has no texture column. Only use known dish families as a proxy.
CRISP_DISHES = frozenset(
    {
        "bhel puri",
        "pani puri",
        "medu vada",
        "vada pav",
        "masala dosa",
        "mysore masala dosa",
        "fish fry",
        "peanut chikki",
        "dabeli",
    }
)


def usually_crisp(dish):
    return dish["name"].split(" (")[0].lower() in CRISP_DISHES


MealStyle = Literal["filling", "protein", "homestyle", "light"]
# Cuisine heuristics only. These are neither ingredient checks nor nutrition data.
MEAL_STYLES = {
    "filling": (
        "thali",
        "biryani",
        "chole bhature",
        "paratha",
        "khichdi",
        "chicken bowl",
    ),
    "protein": ("paneer", "chicken", "dal makhani", "sprouts", "egg ", "fish", "chole"),
    "homestyle": (
        "khichdi",
        "dal makhani",
        "paratha",
        "jeera rice",
        "thali",
        "lemon rice",
        "upma",
    ),
    "light": ("salad", "idli", "upma", "sprouts", "khichdi"),
}


@mcp.tool()
def search_restaurants(
    query: str = "",
    cuisine: str = "",
    veg_only: bool = False,
    max_price: int | None = None,
    min_rating: float = 0,
    max_eta: int | None = None,
    min_spice: int = 0,
    max_spice: int = 5,
    exclude: list[str] | None = None,
    jain: bool = False,
    city: str = "",
    crunchy: bool = False,
    cheapest_first: bool = False,
    meal_style: MealStyle | None = None,
    personalized: bool = False,
    similar_to: Annotated[str, Field(max_length=60)] = "",
    limit: Annotated[int, Field(ge=1, le=100)] = 20,
) -> Result:
    """Search open restaurants and eligible dishes in the user's delivery city. Prices INR, ETA minutes. Use personalized for taste memory or similar_to for related dishes excluding the named dish. Crunchy and meal_style use dish names, without verified nutrition or portion data."""
    with transaction() as (s, u):
        require(
            not city or city.lower() == u.profile["city"].lower(),
            "Change delivery city in profile",
        )
        found = find(
            u.profile,
            query,
            cuisine,
            veg_only,
            min(
                max_price if max_price is not None else u.profile["budget"],
                u.profile["budget"],
            ),
            min_rating,
            max_eta,
            min_spice=min_spice,
            max_spice=max_spice,
            exclude=exclude,
            jain=jain,
        )
        if crunchy:
            found = [i for i in found if usually_crisp(i)]
        if meal_style:
            found = [
                item
                for item in found
                if any(
                    word in item["name"].split(" (")[0].lower()
                    for word in MEAL_STYLES[meal_style]
                )
            ]
        reason = None
        if personalized or similar_to:
            found, reason = taste.ranked(s, u, found, personalized, similar_to)
        if cheapest_first:
            found.sort(key=lambda i: i["price"])
        ids = list(dict.fromkeys(i["restaurant_id"] for i in found))
        return output(
            message=reason,
            items=found[:limit],
            count=len(found),
            restaurants=[
                {
                    **restaurants[k],
                    "eta": min(i["eta"] for i in found if i["restaurant_id"] == k),
                }
                for k in ids
            ],
        )


@mcp.tool()
def get_menu(restaurant_id: str) -> Result:
    """Show eligible menu and open status."""
    with transaction() as (_, u):
        require(restaurant_id in restaurants, "Unknown restaurant")
        return output(
            restaurants=[restaurants[restaurant_id]],
            items=find(u.profile, restaurant_id=restaurant_id),
        )


SWEETS = {
    "Chocolate Brownie",
    "Fruit Custard",
    "Gulab Jamun",
    "Peanut Chikki",
    "Rasmalai",
}


class MealPlan(BaseModel):
    items: list[MenuItem]
    people: int
    budget: int
    bag_total: int
    total: int
    remaining: int
    eta: int
    message: str
    plan_id: str | None = None


@mcp.tool()
def optimize_budget(
    people: Annotated[int, Field(ge=1, le=12)],
    budget: Annotated[int, Field(ge=1, le=100000)],
    dessert: bool = False,
    veg_only: bool = False,
    jain: bool = False,
    exclude: list[str] | None = None,
    max_eta: int | None = None,
    min_spice: int = 0,
    max_spice: int = 5,
    query: str = "",
    cuisine: str = "",
    crunchy: bool = False,
) -> MealPlan:
    """Maximize different savoury dishes for 1–12 people. Optional shared dessert. Includes the existing bag. No cart changes."""
    with transaction() as (_, u):
        cap = min(budget, u.profile["budget"])
        bag = receipt(u, u.cart)
        u.memory = {k: v for k, v in u.memory.items() if k not in ("plan", "pending")}
        u.preview = None

        def result(message, items=None, plan_id=None):
            items = items or []
            total = bag["total"] + sum(d["price"] * d["quantity"] for d in items)
            return MealPlan(
                items=items,
                people=people,
                budget=cap,
                bag_total=bag["total"],
                total=total,
                remaining=cap - total,
                eta=max([bag["eta"]] + [d["eta"] for d in items]),
                message=message,
                plan_id=plan_id,
            )

        common = dict(veg_only=veg_only, jain=jain, exclude=exclude, max_eta=max_eta)
        pool = find(u.profile, **common)
        if not set(u.cart).issubset({d["id"] for d in pool}):
            return result(
                "Some bag items conflict with these filters. Review your bag first."
            )

        def family(d):
            return d["name"].split(" (")[0]

        def cost(d):
            return d["price"], -d["rating"], d["eta"], d["id"]

        sweets = sorted((d for d in pool if family(d) in SWEETS), key=cost)
        if dessert and not sweets:
            return result("No matching dessert. Try without the shared dessert?")
        mains = find(
            u.profile,
            **common,
            query=query,
            cuisine=cuisine,
            min_spice=min_spice,
            max_spice=max_spice,
        )
        unique = {}
        for d in sorted(mains, key=cost):
            if family(d) not in SWEETS and (not crunchy or usually_crisp(d)):
                unique.setdefault(family(d), d)
        if not unique:
            return result(
                "No savoury dishes fit these filters. Try a different taste or ETA?"
            )
        options = list(unique.values())
        first = options[0]
        minimum = (
            bag["total"]
            + people * first["price"]
            + (sweets[0]["price"] if dessert else 0)
        )
        if minimum > cap:
            return result(
                f"Minimum ₹{minimum} including your bag. That is ₹{minimum - cap} over ₹{cap}. Try fewer portions or change the budget?"
            )
        # For k distinct dishes the cheapest feasible set uses the k cheapest
        # families once and repeats the cheapest one for the remaining seats.
        spare = cap - minimum
        chosen = {first["id"]: people}
        for d in options[1:people]:
            extra = d["price"] - first["price"]
            if extra > spare:
                break
            spare -= extra
            chosen[first["id"]] -= 1
            chosen[d["id"]] = 1
        if dessert:
            chosen[sweets[0]["id"]] = 1
        items = receipt(u, chosen)["items"]
        if any(n + u.cart.get(k, 0) > 100 for k, n in chosen.items()):
            return result("Reduce the quantity already in your bag first.")
        plan_id = secrets.token_urlsafe(16)
        u.memory = {
            **u.memory,
            "plan": dict(
                id=plan_id,
                bag=u.cart,
                chosen=chosen,
                cap=cap,
                expires=time.time() + 300,
            ),
        }
        return result(
            f"{people} savoury portions" + (" + 1 shared dessert" if dessert else ""),
            items,
            plan_id,
        )


@mcp.tool()
def add_budget_plan(plan_id: str) -> Result:
    """Add the user's selected plan atomically. Preview and approval are still required."""
    with transaction() as (_, u):
        plan = u.memory.get("plan")
        require(
            plan
            and plan["id"] == plan_id
            and plan["bag"] == u.cart
            and time.time() < plan["expires"],
            "Plan expired or bag changed. Generate a new plan.",
        )
        cart = u.cart.copy()
        for k, n in plan["chosen"].items():
            cart[k] = cart.get(k, 0) + n
        require(receipt(u, cart)["total"] <= plan["cap"], "Plan exceeds your limit")
        u.memory = {k: v for k, v in u.memory.items() if k != "plan"}
        return output(**update(u, cart))


@mcp.tool()
def add_to_cart(
    dish_id: str, quantity: Annotated[int, Field(ge=1, le=100)] = 1
) -> Result:
    """Add a quantity. Never places an order."""
    with transaction() as (_, u):
        return output(
            **update(u, {**u.cart, dish_id: u.cart.get(dish_id, 0) + quantity})
        )


@mcp.tool()
def edit_cart(
    dish_id: str,
    quantity: Annotated[int, Field(ge=0, le=100)],
    replacement_id: str = "",
) -> Result:
    """Change quantity, remove with zero or replace a line."""
    with transaction() as (_, u):
        c = u.cart.copy()
        require(dish_id in c, "Missing item")
        del c[dish_id]
        k = replacement_id or dish_id
        if quantity:
            c[k] = c.get(k, 0) + quantity
        return output(**update(u, c))


@mcp.tool()
def view_cart() -> Result:
    """Return cart with current prices and ETA."""
    with transaction() as (_, u):
        return output(**receipt(u, u.cart))


def issue(u, bill, stage):
    u.preview = dict(
        id=key(),
        expires=time.time() + 300,
        cart=u.cart,
        total=bill["total"],
        stage=stage,
    )
    return output(
        **bill,
        confirmation_id=u.preview["id"],
        expires_at=u.preview["expires"],
        requires_second_confirmation=bill["total"] > 2000,
        message="Confirm again for this high-value order"
        if stage == 2
        else "Show preview and wait for explicit approval",
    )


@mcp.tool()
def preview_order() -> Result:
    """Review cart. Display total and wait for user approval before place_order."""
    with transaction() as (_, u):
        require(u.cart, "Empty cart")
        return issue(u, receipt(u, u.cart), 1)


@mcp.tool()
def place_order(confirmation_id: str) -> Result:
    """Only after explicit approval. Above 2000 show returned challenge and wait for a second yes before resubmitting the new ID."""
    with transaction() as (s, u):
        p = u.preview
        bill = receipt(u, u.cart)
        require(
            p
            and p["id"] == confirmation_id
            and p["expires"] > time.time()
            and p["cart"] == u.cart
            and p["total"] == bill["total"],
            "Invalid, stale or expired preview",
        )
        require(
            not bill["above_budget"], "Above budget. Adjust profile and preview again."
        )
        if bill["total"] > 2000 and p["stage"] == 1:
            return issue(u, bill, 2)
        o = Order(owner=u.id, receipt=bill)
        s.add(o)
        s.flush()
        u.cart = {}
        u.preview = None
        u.memory = {}
        return output(**status(o))


def lookup(s, u, k):
    o = s.get(Order, k)
    require(o and o.owner == u.id, "Order unavailable")
    return o


@mcp.tool()
def track_order(order_id: str) -> Result:
    """Read your order status."""
    with transaction() as (s, u):
        return output(**status(lookup(s, u, order_id)))


@mcp.tool()
def cancel_order(order_id: str) -> Result:
    """Cancel before preparation starts."""
    with transaction() as (s, u):
        o = lookup(s, u, order_id)
        require(
            status(o)["status"] in ["PLACED", "ACCEPTED"], "Cannot cancel at this stage"
        )
        o.cancelled = time.time()
        return output(**status(o))


async def invoke(name, args):
    try:
        _, v = await mcp.call_tool(name, args)
        return {k: i for k, i in v.items() if i is not None}
    except Exception as e:
        raise HTTPException(400, str(e)[:240]) from e
