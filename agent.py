"""Genie dialogue policy. A model can propose searches, never a checkout."""

from tools_api import *
import httpx, asyncio
from datetime import datetime, timezone, timedelta


from sqlalchemy import text as sql

DISH_WORDS = sorted(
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


def normalise_speech(t):
    for pattern, word in [
        (r"\b(?:kuchh+|kucch)\b", "kuch"),
        (
            r"\b(?:[ck]runch(?:y|i|ee)|[ck]risp(?:y|i|ee)?|kurkur[aei]|karar[aei]|crunch)\b",
            "crunchy",
        ),
        (r"\b(?:teekha|teekhi|tikha|tikhi|tika|teekhaapan|teekhe)\b", "teekha"),
        (
            r"\b(?:thod[ai]|thod[ae] sa|halka|halki)\s+(?:sa |si )?(?:teekha|spicy|mirch)\b",
            "thoda teekha",
        ),
        (r"\b(?:slightly|a bit|a little|moderately|mildly) spicy\b", "slightly spicy"),
        (r"\b(?:moongfali|mungfali|moongphali)\b", "peanut"),
    ]:
        t = re.sub(pattern, word, t)
    return t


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
    if "crunchy" in t and not re.search(
        r"\b(?:no|not|without) crunchy\b|crunchy (?:nahi|mat)", t
    ):
        args["crunchy"] = True
    if re.search(
        r"\b(?:sast[aei]|saste mein|kam daam|kam budget|budget[ -]friendly|pocket[ -]friendly|affordable|cheap|cheapest|low cost|low budget|economical|kifayati)\b",
        t,
    ):
        args["cheapest_first"] = True
    if re.search(r"\b(?:not spicy|no spice|teekha nahi|bina mirch)\b", t):
        args["max_spice"] = 1
    elif re.search(
        r"less spicy|kam (?:spicy|teekha|tikha|mirch)|\b(?:mild|light)\b", t
    ):
        args["max_spice"] = 2
    elif re.search("thoda teekha|slightly spicy|chatpata|chatpati", t):
        args.update(min_spice=2, max_spice=3)
    elif re.search("spicy|teekha|tikha", t):
        args["min_spice"] = 4
    exclude = []
    for a in ["peanut", "dairy", "soy", "gluten", "shellfish", "egg", "tree nut"]:
        if re.search(
            r"\b(no |without |allergic to |avoid |bina )"
            + a
            + "|"
            + a
            + "s?[ -](free|allergy|ke bina|mat|nahi)",
            t,
        ):
            exclude.append(a.replace(" ", "_"))
    if exclude:
        args["exclude"] = exclude
    for w in DISH_WORDS:
        if re.search(r"\b" + re.escape(w) + r"s?\b", t) and w not in exclude:
            args["query"] = w
            break
    for c in sorted({r["cuisine"].lower() for r in restaurants.values()}):
        if c.rstrip("s") in t:
            args["cuisine"] = c
            break
    return args


class ModelBudget(Base):
    __tablename__ = "model_budget"
    id = Column(String, primary_key=True)
    counts = Column(JSON, nullable=False)


def reserve(delay=None):
    """One shared, locked counter across serverless instances. Never hold it during HTTP."""
    now = int(time.time())
    with transaction() as (s, user):
        s.execute(
            sql(
                "INSERT INTO model_budget (id, counts) VALUES ('groq', '{}') ON CONFLICT (id) DO NOTHING"
            )
        )
        row = s.get(ModelBudget, "groq", with_for_update=True)
        counts = row.counts.copy()
        if delay is not None:
            counts["until"] = max(counts.get("until", 0), now + delay)
            row.counts = counts
            return False
        if now < counts.get("until", 0):
            return False
        if counts.get("day") != now // 86400:
            counts = dict(day=now // 86400, daily=0)
        if counts.get("minute") != now // 60:
            counts.update(minute=now // 60, calls=0, users={})
        used = counts["users"].get(user.id, 0)
        if used >= 3 or counts["calls"] >= 6 or counts["daily"] >= 75:
            return False
        counts["users"] = {**counts["users"], user.id: used + 1}
        counts["calls"] += 1
        counts["daily"] += 1
        row.counts = counts
        return True


class SearchHint(BaseModel):
    query: str = Field(default="", max_length=80)
    cuisine: str = Field(default="", max_length=40)
    min_spice: int = Field(default=0, ge=0, le=5)
    max_spice: int = Field(default=5, ge=0, le=5)
    max_price: int = Field(default=0, ge=0)
    max_eta: int = Field(default=0, ge=0)
    veg_only: bool = False
    jain: bool = False
    exclude: list[str] = Field(default_factory=list, max_length=12)


async def model(t, meta):
    if not os.getenv("GROQ_API_KEY"):
        return {}
    if len(t) > 500 or not reserve():
        meta["fallback"] = True
        return {}
    schema = SearchHint.model_json_schema()
    for field in schema["properties"].values():
        field.pop("title", None)
        field.pop("default", None)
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
                    name="search_restaurants",
                    parameters=schema,
                ),
            )
        ],
        tool_choice="required",
        max_completion_tokens=320,
    )
    if "gpt-oss" in body["model"]:
        body["reasoning_effort"] = "low"
    try:
        async with httpx.AsyncClient(timeout=6) as c:
            r = await c.post(
                "https://api.groq.com/openai/v1/chat/completions",
                json=body,
                headers={"Authorization": "Bearer " + os.environ["GROQ_API_KEY"]},
            )
            if r.status_code == 429:
                delay = r.headers.get("retry-after", "60")
                reserve(min(86400, max(1, int(delay))) if delay.isdigit() else 60)
            r.raise_for_status()
            j = r.json()
            meta.update(model=body["model"], usage=j.get("usage"))
            fn = j["choices"][0]["message"]["tool_calls"][0]["function"]
            if fn["name"] != "search_restaurants":
                raise ValueError("Unexpected tool")
            return SearchHint.model_validate_json(
                fn["arguments"], strict=True
            ).model_dump(exclude_unset=True)
    except Exception:
        meta["fallback"] = True
        return {}


async def respond(t, call, meta):
    raw = " ".join(t.lower().split()).strip(" .!?")
    t = normalise_speech(raw)
    familiar = bool(re.search(r"\b(usual|repeat|wahi purana|roz wala)\b", t))
    counts = {}
    with transaction() as (s, u):
        p = u.profile
        if familiar:
            past = s.scalars(
                select(Order)
                .where(Order.owner == u.id, Order.cancelled == None)
                .order_by(Order.created.desc())
                .limit(30)
            )
            for order in past:
                for item in order.receipt["items"]:
                    k = item["id"]
                    counts[k] = counts.get(k, 0) + 1
                if "repeat" in t:
                    break
        memory = u.memory.copy()
        last = s.scalar(
            select(Order)
            .where(Order.owner == u.id, Order.cancelled == None)
            .order_by(Order.created.desc())
        )

    hi = (
        memory.get("hi", False)
        or bool(re.search(r"\b(kurkur[aei]|karar[aei]|bhee|bhi|chahiye)\b", raw))
        or bool(
            re.search(
                r"\b(mujhe|kuch|thoda|chatpat[ai]|sast[aei]|kurkur[aei]|chahiye|chahie|kam|kar|teekha|tikha|dikhao|bina|wala|wali|jagah|sasta|bhai|pehli|dusri|haan|nahi)\b",
                t,
            )
        )
    )
    cap = min(p["budget"], memory.get("cap", p["budget"]))
    filters = memory.get("filters", {})

    def say(en, hindi):
        return hindi if hi else en

    def save(**fields):
        with transaction() as (_, user):
            user.memory = dict(hi=hi, filters=filters, cap=cap, **fields)

    def answer(text, **kw):
        return dict(text=text, **kw)

    async def preview():
        result = await call("preview_order")
        save(pending=result["confirmation_id"])
        return answer(
            f"₹{result['total']} · {result['eta']} min. "
            + (
                "Above budget. Increase your limit in Profile and review again. Two approvals required above ₹2,000."
                if result["above_budget"]
                else say(
                    "Place this order? Say yes to confirm.",
                    "Order karun? Confirm karne ke liye haan bolo.",
                )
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
    if t in ["no", "nahi", "stop", "cancel", "rehne do", "start over", "reset"]:
        with transaction() as (_, user):
            user.preview = None
            user.memory = (
                {"hi": hi}
                if t in ("reset", "start over")
                else {"hi": hi, "cap": cap, "filters": filters}
            )
        return answer(
            say(
                "No order placed. Your bag is unchanged.",
                "Order nahi kiya. Cart wahi hai.",
            )
        )
    save()
    if "track" in t or "cancel order" in t:
        if not last:
            return answer("No active orders.")
        state = await call(
            "track_order" if "track" in t else "cancel_order", order_id=last.id
        )
        return answer(state["status"], order=state)
    if t in ["checkout", "review", "preview", "place order"]:
        return await preview()
    numbers = {"one": 1, "ek": 1, "two": 2, "do": 2, "three": 3, "teen": 3}

    def number(word):
        return int(word) if word.isdigit() else numbers[word]

    ordinal = re.fullmatch(
        r"(?:(?:add|choose|swap|the) )?(first|second|third|pehli|pehla|dusri|dusra|teesri|1|2|3)(?: one| wali| wala| kar do| add karo)?",
        t,
    )
    index = None
    if ordinal:
        index = next(
            i
            for i, group in enumerate(
                [
                    ("first", "pehli", "pehla", "1"),
                    ("second", "dusri", "dusra", "2"),
                    ("third", "teesri", "3"),
                ]
            )
            if ordinal[1] in group
        )
    pick = t in (
        "add it",
        "swap it",
        "ye wali",
        "ye wala",
        "add karo",
        "isko add karo",
    ) or re.fullmatch(r"add d\d+", t)
    ids = memory.get("ids", [])
    pending = memory.get("edit")
    if not pending and (pick or index is not None and (ids or not t.isdigit())):
        if t.startswith("add d"):
            index = ids.index(t[4:].upper()) if t[4:].upper() in ids else -1
        if index is None and len(ids) == 1:
            index = 0
        if index is None or not 0 <= index < len(ids):
            save(ids=ids, qty=memory.get("qty", 1), replace=memory.get("replace"))
            return answer(
                say("Which option should I add?", "Kaunsa option add karun?"),
                clarify=True,
            )
        k = ids[index]
        bag = await call("view_cart")
        replace = memory.get("replace")
        n = memory.get("qty", 1)
        line = next((x for x in bag["items"] if x["id"] == replace), None)
        require(
            not replace or line and line["quantity"] == n,
            "Cart changed. Please choose a new swap.",
        )
        total = bag["total"] + dishes[k]["price"] * n
        if line:
            total -= line["price"] * n
        require(total <= cap, "That would exceed your requested budget.")
        if replace:
            await call("edit_cart", dish_id=replace, quantity=n, replacement_id=k)
        else:
            await call("add_to_cart", dish_id=k, quantity=n)
        return await preview()

    bag = await call("view_cart")
    lines = bag["items"]
    change = re.fullmatch(
        r"(?:(?:make|quantity|isko) (?:(.+?) )?)?(two|one|three|teen|do|ek|\d+)(?: kar do)?",
        t,
    )
    remove = t.startswith(("remove", "hatao"))
    mild = bool(re.search("less spicy|kam (?:spicy|teekha|tikha|mirch)", t))
    cheap = bool(re.search(r"\b(cheaper|aur sast[aei]|isse sast[aei])\b", t))
    swap = bool(re.search(r"\b(swap|replace|ki jagah|badlo)\b", t)) or bool(
        lines and (mild or cheap)
    )
    target = t
    old = None
    edit = None
    if pending and (
        ordinal or any(t in dishes[k]["name"].lower() for k in pending["ids"])
    ):
        edit = pending
        mild, cheap = edit["mild"], edit["cheap"]
    elif swap or remove or change:
        dest = ""
        if swap:
            parts = re.split(r"\s+(?:for|with|ki jagah)\s+", t, maxsplit=1)
            target = parts[0]
            dest = (
                parts[-1]
                if len(parts) > 1
                else ""
                if t.startswith(("swap", "replace"))
                else t
            )
        edit = dict(
            ids=[x["id"] for x in lines],
            dest=dest,
            mild=mild,
            cheap=cheap,
            qty=None if swap else 0 if remove else number(change[2]),
        )
    if edit:
        if not lines:
            return answer(
                say(
                    "Your bag is empty. Which dish do you want?",
                    "Cart khaali hai. Kya add karun?",
                ),
                clarify=True,
            )
        candidates = [x for x in lines if x["id"] in edit["ids"]]
        if pending and ordinal:
            candidates = [
                x for x in candidates if edit["ids"][index : index + 1] == [x["id"]]
            ]
        else:
            label = parse(target).get("query")
            if label:
                candidates = [x for x in candidates if label in x["name"].lower()]
            elif pending:
                candidates = [x for x in candidates if target in x["name"].lower()]
            elif (
                len(candidates) == 1
                and target.startswith(("remove ", "replace ", "swap "))
                and target.split(" ", 1)[1] not in ("it", "this", "the dish")
            ):
                candidates = []
        if len(candidates) != 1:
            choices = candidates or lines
            edit["ids"] = [x["id"] for x in choices]
            save(edit=edit)
            names = ", ".join(x["name"] for x in choices)
            return answer(
                say("Which bag item", "Cart mein kaunsi dish") + " — " + names + "?",
                clarify=True,
            )
        old = candidates[0]
        n = edit["qty"]
        if n is not None:
            total = bag["total"] + (n - old["quantity"]) * old["price"]
            if total > cap:
                return answer(
                    say(
                        f"₹{total} exceeds your ₹{cap} limit.",
                        f"₹{total} ho jayega. Budget ₹{cap} hai.",
                    ),
                    refused=True,
                )
            await call("edit_cart", dish_id=old["id"], quantity=n)
            return await preview() if n else answer(say("Removed.", "Hata diya."))
        t = edit["dest"]
    if familiar and not counts:
        return answer("No past order yet. Kya khaoge?", clarify=True)
    if not old and t in [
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
        args["exclude"] = sorted(set(args.get("exclude", []) + ["soy"]))
    if (
        not restaurant
        and not args.get("crunchy")
        and not args.get("cheapest_first")
        and not familiar
        and not old
        and (
            not args
            or (
                not args.get("query")
                and re.search(r"\b(nashta|nashtay|breakfast|comfort)\b", t)
            )
        )
    ):
        hint = await model(t, meta)
        args = {
            **hint,
            **args,
            "exclude": sorted(set(hint.get("exclude", []) + args.get("exclude", []))),
        }
        if args.get("exclude") == []:
            args.pop("exclude")
    if not args and not old and not familiar:
        return answer(
            say(
                "Which dish or cuisine would you like?",
                "Kya khaana hai, dosa ya kuch aur?",
            ),
            clarify=True,
        )
    quantity = re.search(
        r"\b(\d+|do|teen)\s+(?:paneer|chicken|veg|egg|dosa|masala|biryani)", t
    )
    n = (
        old["quantity"]
        if old
        else number(quantity[1])
        if quantity
        else (2 if "for two" in t else 1)
    )
    require(1 <= n <= 100, "Quantity must be 1 to 100")
    filters = {
        **filters,
        **{k: args[k] for k in ("veg_only", "jain", "max_eta") if k in args},
    }
    filters["exclude"] = sorted(
        set(filters.get("exclude", []) + args.get("exclude", []))
    )
    args.update(filters)
    cap = min(p["budget"], args.pop("max_price", cap))
    save()
    remaining = cap - bag["total"]
    if old:
        remaining += old["quantity"] * old["price"]
        if mild:
            args["max_spice"] = old["spice_level"] - 1
        if cheap:
            remaining = min(remaining, (old["price"] - 1) * n)
    ceiling = cap
    args.update(limit=100, max_price=remaining // n)

    async def options_for(search):
        items = (await call("search_restaurants", **search))["items"]
        items = [i for i in items if not old or i["id"] != old["id"]]
        if search.get("crunchy") or search.get("cheapest_first"):
            # Keep the top ranked listing for each dish before showing variants.
            unique = {}
            for i in items:
                unique.setdefault(i["name"].split(" (")[0], i)
            return list(unique.values())[:3]
        return items[:3]

    if familiar:
        # Check exact historical IDs against current menu, profile and conversational limits.
        ranked = sorted(counts, key=counts.get, reverse=True)
        eligible = [
            k
            for k in ranked
            if k in dishes
            and (
                not restaurant
                or restaurants[dishes[k]["restaurant_id"]]["name"].lower() == name
            )
            and (
                not args.get("query")
                or args["query"] in dishes[k]["name"].lower()
                or restaurant
            )
        ]
        for k in eligible[:3]:
            results = await call(
                "search_restaurants", **{**args, "query": dishes[k]["name"]}
            )
            item = next((i for i in results["items"] if i["id"] == k), None)
            if item:
                save(ids=[k], qty=n, replace=old and old["id"])
                return answer(
                    f"{item['name']} from {item['restaurant']} · ₹{item['price'] * n}. "
                    + say("Tap Add to review.", "Review ke liye Add dabao."),
                    choices=[item],
                    quantity=n,
                    old=old,
                )
        return answer(
            "No recent favourite fits these limits. Try something else?", clarify=True
        )
    matches = await options_for(args)
    if not matches:
        if args.get("crunchy"):
            other = await options_for({k: v for k, v in args.items() if k != "crunchy"})
            if other:
                save(ids=[x["id"] for x in other], qty=n, replace=old and old["id"])
                return answer(
                    say(
                        "No crunchy match. Would one of these alternatives work?",
                        "Crunchy option nahi mila. Inmein se kuch chalega?",
                    ),
                    choices=other,
                    old=old,
                    quantity=n,
                    substitute=True,
                    alternative=True,
                )
        # Offer a different dish only with the same strict price, time and dietary filters.
        if not restaurant and any(k in args for k in ("query", "cuisine")):
            other = {k: v for k, v in args.items() if k not in ("query", "cuisine")}
            options = await options_for(other)
            if options:
                save(
                    ids=[x["id"] for x in options],
                    qty=n,
                    replace=old and old["id"],
                )
                return answer(
                    say(
                        "No exact match. Would you consider these alternatives instead?",
                        "Exact match nahi mila. Inmein se kuch chalega?",
                    ),
                    choices=options,
                    quantity=n,
                    alternative=True,
                    substitute=True,
                    old=old,
                )
        if n > 1 and not old:
            options = (
                await call("search_restaurants", **{**args, "max_price": p["budget"]})
            )["items"]
            if options:
                total = min(i["price"] for i in options) * n + bag["total"]
                return answer(
                    f"From ₹{total}, above ₹{ceiling}. "
                    + ("Above ₹2,000 needs two approvals. " if total > 2000 else "")
                    + "Reduce quantity?",
                    refused=True,
                    high=total > 2000,
                )
        return answer(
            say(
                "No match with these limits. Shall I try another dish while keeping your dietary filters?",
                f"₹{cap} ke budget aur aapke filters mein match nahi mila. Koi aur dish dekhun?",
            ),
            refused=True,
        )
    save(ids=[x["id"] for x in matches], qty=n, replace=old and old["id"])
    if not old and (
        args.get("crunchy")
        or args.get("cheapest_first")
        or "thoda teekha" in t
        or "slightly spicy" in t
    ):
        first = matches[0]
        taste = []
        if args.get("crunchy"):
            taste.append(say("usually crunchy", "kurkura"))
        if (args.get("min_spice"), args.get("max_spice")) == (2, 3):
            taste.append(say("lightly spiced", "thoda teekha"))
        lead = say(" and ", " aur ").join(taste).capitalize()
        price = first["price"] * n
        line = f"{first['name']} · ₹{price}"
        if args.get("cheapest_first"):
            line = say(
                f"{first['name']} costs the least at ₹{price}",
                f"Sabse sasta hai {first['name']}, ₹{price} mein",
            )
        return answer(
            (lead + " — " if lead else "")
            + line
            + ". "
            + say("Which one would you like?", "Kaunsa add karun?"),
            choices=matches,
            quantity=n,
            alternative=bool(p["allergens"]),
        )
    return answer(
        (
            say(
                f"Replace {old['name']} with which dish?",
                f"{old['name']} ki jagah kya rakhun?",
            )
            if old
            else say(
                f"{len(matches)} matches for {n}. Pick one.",
                f"₹{cap} ke andar {len(matches)} option mile. Kaunsa add karun?",
            )
        )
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
