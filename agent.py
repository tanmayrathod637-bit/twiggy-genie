"""Genie dialogue policy. A model can propose searches, never a checkout."""

from tools_api import *
import httpx, asyncio
import conversation, online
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


# An amount is a hard cap only when the user actually states it as money.
# Never convert "do dosa", a spice rating or a delivery deadline into a price.
def budget_change(text, current, profile_limit):
    hundreds = {
        "ek": 1,
        "one": 1,
        "do": 2,
        "two": 2,
        "teen": 3,
        "three": 3,
        "char": 4,
        "chaar": 4,
        "four": 4,
        "paanch": 5,
        "panch": 5,
        "five": 5,
    }
    text = re.sub(
        r"\b(" + "|".join(hundreds) + r") (?:sau|hundred)\b",
        lambda m: str(hundreds[m[1]] * 100),
        text,
    )
    text = re.sub(r"\b(?:do|two) (?=rupees?|rupay|rupye|rs\b)", "2 ", text)
    text = re.sub(r"(?<=₹)\s*(\d+),(\d{3})\b", r"\1\2", text)
    text = re.sub(
        r"\b(?:under|below|within|maximum|max|less than|up to)\s+\d+\s*(?:minutes?|mins?)\b",
        " ",
        text,
    )
    amount = r"(?:₹|rs\.?\s*|inr\s*)?\s*(\d+)\s*(?:rupees?|rupaye?|rupye|rs\b)?"
    rejected = []

    def reject(m):
        rejected.append(int(m[1]))
        return " "

    text = re.sub(r"(?:\bnot\s+|\bgalat\s+)" + amount + r"(?!\d)", reject, text)
    text = re.sub(
        amount + r"\s*(?:ka |ki |ke |wala )?(?:nahi+n?|nhi|nahin|mat rakho)\b",
        reject,
        text,
    )
    clear = current in rejected or bool(
        re.search(
            r"\b(?:reset budget|clear budget|remove (?:the )?(?:budget|price limit)|profile budget|budget (?:hatao|reset|galat|bhool jao)|no budget limit|forget (?:the |my )?budget)\b",
            text,
        )
    )
    matches = re.search(
        r"(?:under|below|within|budget(?: is| of| hai)?|maximum|max|₹|rs\.?|less than|up to|inr)\s*(?:₹|rs\.?)?\s*(\d+)|"
        r"(\d+)\s*(?:rs\b|rupees?|rupaye?|rupye|ke andar|se kam|tak\b)",
        text,
    )
    if matches:
        value = int(matches[1] or matches[2])
        return min(value, profile_limit), True, clear
    if rejected:
        replacement = re.search(
            r"^[ ,]*(?:budget |actually |i meant |make it )?(\d+)\b(?!\s*(?:min|dosa|paneer|items?))",
            text,
        )
        if replacement:
            return min(int(replacement[1]), profile_limit), True, True
    return (profile_limit if clear else current), False, clear


def refine(previous, current):
    merged = previous.copy()
    if "min_spice" in current or "max_spice" in current:
        merged.pop("min_spice", None)
        merged.pop("max_spice", None)
    return {**merged, **current}


# Menu prices are whole rupees. Keep the spoken limit for later corrections.
def strict_limit(t, cap):
    return bool(
        re.search(
            r"\b(?:below|under|less than)\s*(?:₹|rs\.?|inr)?\s*"
            + str(cap)
            + r"\b(?!\s*min)",
            t,
        )
        or re.search(r"\b" + str(cap) + r"\s*(?:rupees? |rupaye? )?se kam\b", t)
    )


ALLERGEN = r"(?:peanuts?|groundnuts?|nuts?|tree[ _-]?nuts?|dairy|milk|soya?|gluten|shellfish|eggs?)"
ALLERGEN_LIST = (
    ALLERGEN
    + r"(?:\s*(?:,\s*(?:and |or )?|/|&|\band\b|\bor\b|\baur\b|\bya\b)\s*"
    + ALLERGEN
    + r")*"
)


def exclusions(text):
    found = set()
    for pattern in (
        r"\b(?:no|without|allergic to|avoid|bina|exclude)\s+(" + ALLERGEN_LIST + r")\b",
        r"\b(" + ALLERGEN_LIST + r")[ -](?:free|allergy|ke bina|mat|nahi)\b",
    ):
        for match in re.finditer(pattern, text):
            for word in re.findall(ALLERGEN, match[1]):
                found.update(normalize([word]))
    return sorted(found)


def parse(t):
    args = {}
    eta_match = re.search(r"(\d+)\s*(?:min|minute)", t)
    if eta_match:
        args["max_eta"] = int(eta_match[1])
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
    exclude = exclusions(t)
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


def craving(t):
    """Translate common speech into catalogue preferences, never a cart action."""
    hints = {}
    if re.search(
        r"\b(jeb (?:thodi )?(?:tight|khali)|paise (?:thode )?kam|broke|on a budget|budget (?:is )?tight|pocket (?:is )?tight)\b|जेब तंग|सस्ता",
        t,
    ):
        hints["cheapest_first"] = True
    for style, pattern in (
        (
            "light",
            r"halka(?: phulka)?|light meal|something light|not too heavy|pet halka|हल्का",
        ),
        (
            "homestyle",
            r"(?:maa|mummy|mumma|mom)(?: ke| ka|'s)? (?:haath|hath|khana|cooking)|ghar (?:ka|jaisa)|home[ -]?(?:style|cooked)|घर जैसा",
        ),
        ("protein", r"gym se|after (?:the )?gym|post[ -]?workout|protein|जिम से"),
        (
            "filling",
            r"pet bhar\w*|bhar pet|full meal|(?:bahut|bohot|bahot) bh[uo]+kh|starving|filling|very hungry|पेट भरना",
        ),
    ):
        if re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", t):
            hints["meal_style"] = style
            break
    return hints


def question_route(t):
    if re.search(r"\b(cancel(?: my)? order|order cancel)\b", t):
        if not re.fullmatch(
            r"(?:please )?(?:cancel (?:my )?order|order cancel(?: kar do| karo)?)(?: please)?",
            t,
        ):
            return "cancel_help"
    if re.search(r"\b(weather|forecast|news|mausam|live score)\b", t) and not re.search(
        r"\b(suggest|recommend|dikhao|khana|order)\b", t
    ):
        return "live_info"
    if re.search(
        r"^(?:what (?:is|are)|explain|tell me about|how (?:do i|to|does|many|much)|difference between|why is)\b|(?:kya hota hai|kaise ban\w*|kitna protein|kitni calories)\b",
        t,
    ):
        if re.search(
            r"\b(?:price|cost|eta|cheapest|fastest|spiciest|available|status|best|suggest|recommend)\b",
            t,
        ):
            return None
        return "question"
    return None


class SearchHint(BaseModel):
    meal_style: MealStyle | None = None
    query: str = Field(default="", max_length=80)
    cuisine: str = Field(default="", max_length=40)
    min_spice: int = Field(default=0, ge=0, le=5)
    max_spice: int = Field(default=5, ge=0, le=5)
    intent: Literal[
        "search",
        "refine",
        "new_search",
        "alternatives",
        "question",
        "live_info",
        "clarify",
    ] = "search"
    crunchy: bool = False
    cheapest_first: bool = False
    veg_only: bool = False
    jain: bool = False
    exclude: list[str] = Field(default_factory=list, max_length=12)


async def model(t, meta, summary=None):
    if conversation.private(t) or not os.getenv("GROQ_API_KEY"):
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
                "content": "Classify multilingual and code-switched messages by meaning. For explanations or general knowledge return question, for current external facts live_info, for ambiguous messages clarify. For meal suggestions infer meal_style only when implied, e.g. homesick means homestyle, gym means protein, ravenous means filling. Decide whether the user is refining prior preferences, asking for alternatives or starting a new search. Return only requested changes. Sasta means cheapest_first. Tadka, chatpata and craving descriptions are tastes, not dish names. Omit query and cuisine unless a specific dish or cuisine is requested. Never set prices or order. Previous preference summary is "
                + json.dumps(summary or {}),
            },
            {"role": "user", "content": t},
        ],
        tools=[
            dict(
                type="function",
                function=dict(
                    name="interpret_request",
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
            if fn["name"] != "interpret_request":
                raise ValueError("Unexpected tool")
            return SearchHint.model_validate_json(
                fn["arguments"], strict=True
            ).model_dump(exclude_unset=True)
    except Exception:
        meta["fallback"] = True
        return {}


async def respond(t, call, meta, plan_id=None):
    is_question = "?" in t
    raw = " ".join(t.lower().split()).strip(" .!?")
    lang = conversation.language(raw)
    t = normalise_speech(conversation.normalize_food(conversation.spoken_request(raw)))
    # A follow-up to an informational question can only start another lookup.
    if t in ("yes", "haan", "ha", "han"):
        with transaction() as (_, user):
            t = {"protein": "protein", "recent": "repeat"}.get(
                user.memory.get("suggest"), t
            )
    yesterday = bool(
        re.search(r"\b(kal wal[ai]|yesterday.s order|same as yesterday)\b", t)
    )
    familiar = yesterday or bool(
        re.search(r"\b(usual|repeat|wahi purana|roz wala)\b", t)
    )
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
            if yesterday:
                ist = timezone(timedelta(hours=5.5))
                day = datetime.now(ist).date() - timedelta(days=1)
            for order in past:
                if (
                    yesterday
                    and datetime.fromtimestamp(order.created, ist).date() != day
                ):
                    continue
                for item in order.receipt["items"]:
                    k = item["id"]
                    counts[k] = counts.get(k, 0) + 1
                if yesterday or "repeat" in t:
                    break
        memory = u.memory.copy()
        last = s.scalar(
            select(Order)
            .where(Order.owner == u.id, Order.cancelled == None)
            .order_by(Order.created.desc())
        )

    hi = (
        lang in ("Hindi", "Hinglish")
        or memory.get("hi", False)
        or bool(
            re.search(r"jeb |pet |mummy |ghar |gym se|kal wala|[\u0900-\u097f]", raw)
        )
        or bool(re.search(r"\b(kurkur[aei]|karar[aei]|bhee|bhi|chahiye)\b", raw))
        or bool(
            re.search(
                r"\b(mujhe|kuch|thoda|chatpat[ai]|sast[aei]|kurkur[aei]|chahiye|chahie|kam|kar|teekha|tikha|dikhao|bina|wala|wali|jagah|sasta|bhai|pehli|dusri|haan|nahi)\b",
                t,
            )
        )
    )
    cap = min(p["budget"], memory.get("cap", p["budget"]))
    strict = memory.get("strict", False)
    filters = memory.get("filters", {})

    def compatible(d):
        profile = {
            **p,
            "allergens": normalize(p["allergens"] + filters.get("exclude", [])),
        }
        return (
            safe(d, profile)
            and (not filters.get("veg_only") or d["veg_type"] == "veg")
            and (not filters.get("jain") or d["jain_friendly"])
        )

    context = memory.get("context", {})
    prefix = ""

    def say(en, hindi):
        return hindi if hi else en

    def interrupt_preview(suggest=None):
        # A later yes must not confirm an order after the topic changed.
        with transaction() as (_, user):
            user.preview = None
            user.memory = {
                **{k: v for k, v in memory.items() if k not in ("pending", "suggest")},
                "context": {k: v for k, v in context.items() if k != "offer"},
                "suggest": suggest,
            }

    async def inform(route):
        nonlocal lang
        meta["intent"] = route
        nutrition = route == "question" and re.search(r"protein|calorie|nutrition", t)
        interrupt_preview("protein" if nutrition else None)
        if route == "cancel_help":
            return dict(
                text=say(
                    "Only placed or accepted orders can be cancelled. Say ‘cancel order’ to cancel your latest order.",
                    "Sirf PLACED ya ACCEPTED order cancel ho sakta hai. Latest order ke liye ‘cancel order’ bolo.",
                )
            )
        if route == "clarify":
            return dict(
                text=say(
                    "Would you like a snack or a full meal?",
                    "Snack chahiye ya pet bhar ke khana hai?",
                ),
                clarify=True,
            )
        if nutrition and not online.kind(raw):
            return dict(
                text=say(
                    "The menu has no verified nutrition values. Should I show dishes by ingredient name?",
                    "Menu mein nutrition values nahi hain. Naam ke hisaab se dishes dikhaun?",
                ),
                clarify=True,
            )
        if re.search(r"checkout|place (?:an )?order|order kaise", t):
            return dict(
                text="Choose a dish, review the cart and say yes to the preview. Orders above ₹2,000 need another confirmation."
            )
        if conversation.private(raw):
            return dict(
                text="Please leave personal details and keys out of your question."
            )
        prior = memory.get("dialogue", {})
        if time.time() - prior.get("at", 0) > 900:
            prior = {}
        previous = prior.get("turn", {})
        if previous and re.fullmatch(
            r"(?:aur b[a]?tao|tell me more|explain more|in simple words|why|example do|sources do|with sources|in hindi|hindi mein)",
            raw,
        ):
            if raw not in ("in hindi", "hindi mein"):
                lang = prior.get("language", lang)
        mode = online.kind(raw)
        rows = []
        if mode:
            meta["lookup"] = mode
            subject = (
                previous.get("question", raw)
                if raw in ("sources do", "with sources")
                else raw
            )
            rows = await online.lookup(mode, subject, p["city"])
        if (mode or route == "live_info") and not rows:
            return dict(
                text=say(
                    "I couldn't verify that live. Try ‘weather in Pune’, ‘news India’ or ‘search web biryani’.",
                    "Live result verify nahi hua. ‘Weather in Pune’, ‘news India’ ya ‘search web biryani’ try karo.",
                ),
                unavailable=True,
            )
        if mode == "weather":
            reply = rows[0]["detail"]
            if lang == "Hindi":
                reply = "अभी का मौसम · " + reply.replace("precipitation", "वर्षा")
            elif lang == "Hinglish":
                reply = "Abhi ka mausam · " + reply.replace("precipitation", "baarish")
        elif mode == "news":
            reply = say(
                "Here are the latest headlines I found. Open a source for the full story.",
                "Ye headlines mili hain. Poori khabar ke liye source kholo.",
            )
        else:
            evidence = [{k: r[k] for k in ("title", "detail")} for r in rows]
            reply = await conversation.generate(
                raw, lang, previous, evidence, meta, reserve
            )
            if not reply and rows:
                reply = rows[0]["title"] + " — " + rows[0]["detail"][:320]
            elif not reply:
                return dict(
                    text=say(
                        "I can’t answer that right now. Try ‘search web’ followed by a topic, or ask for menu options.",
                        "Abhi iska jawab nahi de pa raha. ‘Search web’ ke baad topic likho, ya menu poochho.",
                    ),
                    unavailable=True,
                )
        with transaction() as (_, user):
            user.memory = {
                **user.memory,
                "dialogue": dict(
                    at=time.time(),
                    language=lang,
                    turn=dict(question=raw[:300], answer=reply[:450]),
                ),
            }
        return dict(
            text=reply, sources=[dict(title=r["title"], url=r["url"]) for r in rows]
        )

    # Only explicit requests can write a bounded, structured preference.
    remember = re.fullmatch(
        r"(?:remember (?:that )?(?:i (?:love|like|prefer) )?|yaad rakho (?:mujhe )?)(.+?)(?: pasand hai)?",
        t,
    )
    if remember and not is_question:
        interrupt_preview()
        value = remember[1].strip()
        topic = next((n for n in taste.TOPICS if n.lower() == value), None)
        spice = {
            "mild": "mild",
            "less spicy": "mild",
            "kam teekha": "mild",
            "medium": "medium",
            "spicy": "hot",
            "teekha": "hot",
            "hot": "hot",
        }.get(value.removesuffix(" food"))
        if not topic and not spice:
            return dict(
                text="I can save a menu favourite or spice preference. Set allergies and diet in Profile. Which dish do you like?",
                clarify=True,
            )
        change = (
            taste.Change(action="save", name=topic)
            if topic
            else taste.Change(action="spice", spice=spice)
        )
        with transaction() as (s, u):
            taste.change(s, u, change)
        label = topic or spice + " spice"
        return dict(
            text=say(
                f"Saved {label} in Taste memory. Try ‘For me’.",
                f"{label} yaad rakhunga. ‘For me’ try karo.",
            ),
            taste_changed=True,
            intent="remember",
        )

    if re.search(
        r"\b(?:no|without|avoid|allergic to|allergy to|bina) (?:sesame|mustard|fish|wheat|almonds?|cashews?|celery|til)\b|\b(?:fish|sesame|mustard|wheat|almond|cashew)[ -](?:free|allergy)\b",
        t,
    ):
        interrupt_preview()
        return dict(text=ALLERGY_NOTICE, refused=True)
    route = question_route(t)
    if route == "cancel_help" or (
        is_question and re.search(r"\b(cancel(?: my)? order|order cancel)\b", t)
    ):
        return await inform("cancel_help")
    greeting = conversation.smalltalk(raw, lang, memory.get("greetings", 0))
    if greeting:
        interrupt_preview()
        with transaction() as (_, user):
            user.memory = {**user.memory, "greetings": memory.get("greetings", 0) + 1}
        return dict(text=greeting, intent="conversation", clarify=True)
    if online.kind(raw) and not re.search(
        r"\b(order|suggest|recommend|dikhao|khana|add|cart)\b", raw
    ):
        return await inform("live_info")
    if (
        route
        or conversation.ask(raw)
        or (
            time.time() - memory.get("dialogue", {}).get("at", 0) < 900
            and re.fullmatch(
                r"why|in hindi|hindi mein|give an example|what about .+|in (?:tamil|gujarati|english|telugu|marathi|bengali|kannada)",
                raw,
            )
        )
    ):
        return await inform(route or "question")

    offer = context.get("offer")
    # A reply to an alternatives question authorizes another search only.
    accepted_offer = None
    if offer and not memory.get("pending"):
        if offer == "bulk":
            if re.fullmatch(r"(?:per person|per head|each|har ek|ek ka|per plate)", t):
                return dict(
                    text=say(
                        f"Your profile caps the whole order at ₹{p['budget']}. How many portions should I check within that limit?",
                        f"Profile mein poore order ki limit ₹{p['budget']} hai. Ismein kitni plates dekhun?",
                    ),
                    clarify=True,
                    refused=True,
                )
            if re.fullmatch(r"(?:total|whole order|poore order ka|sab ka|for all)", t):
                return dict(
                    text=say(
                        f"₹{cap} total leaves ₹{cap // context['quantity']} per portion before any bag items. How many portions should I check instead?",
                        f"₹{cap} mein har plate ke liye ₹{cap // context['quantity']} hain. Kitni plates dekhun?",
                    ),
                    clarify=True,
                    refused=True,
                )
            t = {"two": "2", "do": "2", "make it two": "2", "one": "1", "ek": "1"}.get(
                t, t
            )
            portions = re.fullmatch(
                r"(?:make it |only )?(\d{1,3})(?: portions?| plates?)?", t
            )
            if portions and 1 <= int(portions[1]) <= 100:
                context["quantity"] = int(portions[1])
                t = "cheapest"
        elif offer == "budget":
            if re.fullmatch(r"(?:₹|budget |under |up to )?\d+(?: tak)?", t):
                accepted_offer = "other"
            elif t in ("yes", "haan", "ok", "okay"):
                return dict(
                    text=say(
                        "What total budget should I use?", "Total budget kitna rakhein?"
                    ),
                    clarify=True,
                )
        elif t in (
            "yes",
            "haan",
            "ha",
            "han",
            "ok",
            "okay",
            "sure",
            "dikhao",
            "show me",
            "haan dikhao",
            "snack",
            "snacks",
            "savory",
            "savoury",
            "other options",
            "kuch aur",
        ):
            accepted_offer = offer
            t = "cheapest"
        elif offer == "other" and re.fullmatch(
            r"(?:₹|budget |under |up to )?\d+(?: tak)?", t
        ):
            accepted_offer = offer

    if context.get("ask_budget") and re.fullmatch(r"\d+(?: tak)?", t):
        t = "budget " + t

    def save(**fields):
        with transaction() as (_, user):
            user.memory = dict(
                hi=hi,
                filters=filters,
                cap=cap,
                strict=strict,
                context=context,
                **fields,
            )

    def answer(text, *, menu_pick=False, **kw):
        if (
            menu_pick
            and kw.get("choices")
            and not kw.get("old")
            and not prefix
            and lang in conversation.PICKS
            and meta.get("intent") in ("search", "refine")
        ):
            first = kw["choices"][0]
            text = conversation.PICKS[lang].format(
                dish=first["name"],
                price=first["price"] * kw.get("quantity", 1),
                eta=first["eta"],
            )
            if "soy" in p["allergens"]:
                text += " No soy listed. Verify with the kitchen."
        if kw.get("choices") or kw.get("plan"):
            kw["constraints"] = dict(budget=cap - int(strict), **filters)
            for key in ("min_spice", "max_spice"):
                if key in context.get("search", {}):
                    kw["constraints"][key] = context["search"][key]
        return dict(text=prefix + text, **kw)

    async def preview():
        result = await call("preview_order")
        if not all(compatible(i) for i in result["items"]):
            save()
            return answer(
                say(
                    "Please remove items that conflict with your food restrictions.",
                    "Pehle cart se diet ya allergy se conflict karne wali dish hatao.",
                ),
                refused=True,
            )
        if result["total"] > cap - int(strict):
            save()
            return answer(
                say(
                    f"Your bag costs ₹{result['total']}, above your ₹{cap} limit. What should I remove?",
                    f"Cart ₹{result['total']} ka hai aur limit ₹{cap} hai. Kya hataun?",
                ),
                refused=True,
            )
        save(pending=result["confirmation_id"])
        if lang in conversation.REVIEWS and not result["above_budget"]:
            return answer(
                f"₹{result['total']} · "
                + conversation.REVIEWS[lang].format(eta=result["eta"]),
                preview=result,
            )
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
        if is_question:
            return answer(
                "Please send a clear yes or no after reviewing the cart.", clarify=True
            )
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
                else {"hi": hi, "cap": cap, "strict": strict, "filters": filters}
            )
        return answer(
            say(
                "No order placed. Your bag is unchanged.",
                "Order nahi kiya. Cart wahi hai.",
            )
        )
    if t in ("add plan", "add this plan", "plan add karo"):
        plan = memory.get("plan")
        if not plan or (plan_id is not None and plan_id != plan["id"]):
            return answer("Please generate a fresh budget plan.", clarify=True)
        if plan["expires"] <= time.time():
            return answer("Plan expired. Please generate a new one.", clarify=True)
        await call("add_budget_plan", plan_id=plan["id"])
        return await preview()

    if memory.get("planner_prompt") and re.fullmatch(
        r"(?:for )?(\d{1,3}|one|two|three|four|five|ek|do|teen|chaar|paanch)(?: people| log)?",
        t,
    ):
        t = memory["planner_prompt"] + " for " + t.removeprefix("for ")
    party = re.search(
        r"\b(\d+|one|two|three|four|five|ek|do|teen|chaar|paanch)\s+(?:people|persons?|friends?|log(?:on)?|dost|diners?)\b",
        t,
    )
    optimizer = re.search(
        r"\b(budget optimi[sz]er|plan a meal|meal plan|plan meals|optimi[sz]e budget)\b",
        t,
    )
    if optimizer or party:
        if not party:
            party = re.search(
                r"\bfor (\d+|one|two|three|four|five|ek|do|teen|chaar|paanch)\b", t
            )
        if not party:
            save(planner_prompt=t)
            return answer("How many people should I plan for?", clarify=True)
        people = (
            int(party[1])
            if party[1].isdigit()
            else {
                "one": 1,
                "two": 2,
                "three": 3,
                "four": 4,
                "five": 5,
                "ek": 1,
                "do": 2,
                "teen": 3,
                "chaar": 4,
                "paanch": 5,
            }[party[1]]
        )
        if not 1 <= people <= 12:
            return answer("Choose between 1 and 12 people.", clarify=True)
        cap, stated, cleared = budget_change(t, cap, p["budget"])
        if stated or cleared:
            strict = stated and strict_limit(t, cap)
        if cap - int(strict) < 1:
            return answer("Please choose a positive total budget.", clarify=True)
        if re.search(r"\b(per person|per head|each)\b", t):
            return answer("What total budget should I use for everyone?", clarify=True)
        args = parse(t)
        args.pop("cheapest_first", None)
        dessert = bool(
            re.search(r"\b(sweets?|desserts?|meetha|mitha|mithai)\b", t)
        ) and not re.search(r"\b(no|without|skip|bina) (sweet|dessert|meetha)", t)
        if args.get("cuisine") == "desserts":
            args.pop("cuisine")
        filters = {
            **filters,
            **{k: args[k] for k in ("veg_only", "jain", "max_eta") if k in args},
            "exclude": sorted(
                set(filters.get("exclude", []) + args.get("exclude", []))
            ),
        }
        context = {
            "search": {k: args[k] for k in ("min_spice", "max_spice") if k in args}
        }
        save()
        result = await call(
            "optimize_budget",
            people=people,
            budget=cap - int(strict),
            dessert=dessert,
            **{**args, **filters},
        )
        if not result.get("plan_id"):
            return answer(result["message"], refused=True, clarify=True)
        return answer(
            say(
                f"Meal for {people} · ₹{result['total']} including your bag. ₹{result['remaining']} left.",
                f"{people} logon ke liye bag mila kar ₹{result['total']}. ₹{result['remaining']} bache.",
            ),
            plan=result,
        )

    save()
    if "track" in t or re.search(r"\b(cancel(?: my)? order|order cancel)\b", t):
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
    comparison = re.search(
        r"\b(fastest|quickest|jaldi|sabse tez|cheapest|sabse sasta|spiciest|sabse teekha)\b",
        t,
    )
    if (
        ids
        and comparison
        and not re.search(
            r"\d|under|budget|without|bina|no |allerg|avoid|except|veg|jain", t
        )
        and (
            re.search(r"\b(which|kaun|konsa|kaunsa|inme|among|inmein|isme|one)\b", t)
            or t == comparison[0]
        )
    ):
        field = (
            "price"
            if comparison[0] in ("cheapest", "sabse sasta")
            else "spice_level"
            if comparison[0] in ("spiciest", "sabse teekha")
            else "eta"
        )
        # Rebuild only the user's displayed options from the server-side catalogue.
        options = [enrich(dishes[k], p) for k in ids]
        best = (max if field == "spice_level" else min)(options, key=lambda i: i[field])
        qty = memory.get("qty", 1)
        save(ids=ids, qty=qty, replace=memory.get("replace"))
        return answer(
            f"{best['name']} · ₹{best['price'] * qty} · {best['eta']} min · Spice {best['spice_level']}/5. "
            + say("Tap your pick below.", "Neeche se apni choice select karo."),
            choices=options,
            quantity=qty,
        )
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
        require(compatible(dishes[k]), "Diet or allergen conflict")
        require(total <= cap - int(strict), "That would exceed your requested budget.")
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
    cheap = bool(re.search(r"\b(cheaper|aur sast[aei]|isse sast[aei])\b", t)) and (
        len(t.split()) <= 5 or bool(re.search("swap|replace|badlo|jagah", t))
    )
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
            if total > cap - int(strict):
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
    if yesterday and not counts:
        interrupt_preview("recent" if last else None)
        if not last:
            return answer(
                say(
                    "No previous orders. What would you like?",
                    "Koi purana order nahi mila. Kya khaoge?",
                ),
                clarify=True,
            )
        return answer(
            say(
                "No order found for yesterday. Show the most recent one?",
                "Kal ka order nahi mila. Latest order dekhna hai?",
            ),
            clarify=True,
        )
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
    args = {**craving(t), **parse(t)}
    if "thali" in t:
        args["query"] = "thali"
    if not (old or familiar or restaurant):
        if re.search(
            r"\b(for me|mere liye|meri pasand|my taste|my favourites?|my favorites?|my preferences|personalized|surprise me)\b",
            t,
        ) and not re.search(r"\b(?:not for me|ignore my preferences)\b", t):
            args["personalized"] = True
        if args.get("query") and re.search(
            r"\b(similar to|something like|alternatives? to|jais[ai]|jes[ai]|ki tarah)\b",
            t,
        ):
            anchor = args["query"]
            if any(anchor in n.lower() for n in taste.NAMES):
                args["similar_to"] = args.pop("query")
    if re.search(r"\b(snacks?|nashta|namkeen)\b", t) and not args.get("query"):
        args["cuisine"] = "Street Food"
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
    prior = context.get("search", {})
    cap, stated, corrected = budget_change(t, cap, p["budget"])
    if stated or corrected:
        strict = stated and strict_limit(t, cap)
    follow = (
        bool(prior)
        and not old
        and not familiar
        and not restaurant
        and not (
            args.get("query")
            or args.get("similar_to")
            or args.get("personalized")
            or args.get("cuisine")
            or re.search(r"\b(new search|start fresh|naya search)\b", t)
        )
    )
    more = bool(
        re.search(
            r"\b(something else|different options|anything else|other options|aur dikhao|kuch aur|more options|dusra dikhao)\b",
            t,
        )
    )
    cheap_request = bool(
        re.search(
            r"\b(cheaper|kam cost|cost kam|kam price|price kam|kam paise|less expensive)\b",
            t,
        )
    )
    if cheap_request:
        args["cheapest_first"] = True
    # Context sent to the model is restricted to structured preferences, never raw
    # prior messages, account data, menu descriptions, receipts or confirmation IDs.
    complex_request = bool(
        re.search(
            r"\b(tadka|comfort\w*|nashta|breakfast|nashtay|instead|feel like|mann|mood|craving|jaisa|similar|something like)\b",
            t,
        )
    )
    if not (
        restaurant
        or familiar
        or old
        or corrected
        or more
        or stated
        or args.get("similar_to")
        or args.get("personalized")
    ) and (not args or complex_request):
        summary = {
            k: v
            for k, v in prior.items()
            if k
            in ("min_spice", "max_spice", "crunchy", "cheapest_first", "meal_style")
        }
        hint = await model(t, meta, summary)
        mode = hint.pop("intent", "search")
        if mode in ("question", "live_info", "clarify") and not args:
            return await inform(mode)
        if hint.get("meal_style"):
            for key in ("query", "cuisine"):
                if (hint.get(key) or "").lower() not in t:
                    hint.pop(key, None)
        if mode == "alternatives" and prior:
            more = True
        if mode == "new_search" and not args:
            follow = False
        if mode == "refine" and prior and not args.get("query"):
            follow = True
        # Discard inferred numeric limits. The explicit parser owns budget and ETA.
        for key in ("max_price", "max_eta"):
            hint.pop(key, None)
        if "min_spice" in args or "max_spice" in args:
            hint.pop("min_spice", None)
            hint.pop("max_spice", None)
        if (
            args
            and not args.get("query")
            and hint.get("query", "").lower() not in DISH_WORDS
        ):
            hint.pop("query", None)
        if (
            args
            and not args.get("cuisine")
            and hint.get("cuisine", "").lower() not in t
        ):
            hint.pop("cuisine", None)
        args = {
            **hint,
            **args,
            "exclude": sorted(set(hint.get("exclude", []) + args.get("exclude", []))),
        }
        args = {k: v for k, v in args.items() if v or k == "max_spice"}
    meta["intent"] = (
        "recall" if familiar else "swap" if old else "refine" if follow else "search"
    )
    if follow and (args or corrected or more or stated):
        args = refine(prior, args)
    if accepted_offer:
        for field in ("min_spice", "max_spice", "crunchy"):
            if field in prior:
                args.setdefault(field, prior[field])
        args.pop("query", None)
        args.pop("cuisine", None)
        args["cheapest_first"] = True
        if accepted_offer == "snacks":
            args["cuisine"] = "Street Food"
        prefix = say("Here are alternatives. ", "Ye doosre options hain. ")
    if corrected and not args:
        args["cheapest_first"] = True
    if stated:
        args["max_price"] = cap
    if corrected:
        prefix = say(
            f"Got it. I’ll use ₹{cap} as the limit. ",
            f"Samajh gaya, ab limit ₹{cap} hai. ",
        )
    if not args and not old and not familiar:
        interrupt_preview()
        meta["intent"] = "clarify"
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
    if not quantity and args.get("query"):
        quantity = re.search(
            r"\b(\d+|do|teen)\s+" + re.escape(args["query"]) + r"s?\b", t
        )
    n = (
        old["quantity"]
        if old
        else number(quantity[1])
        if quantity
        else (2 if "for two" in t else 1)
    )
    if follow and not quantity and "for two" not in t:
        n = context.get("quantity", 1)
    require(1 <= n <= 100, "Quantity must be 1 to 100")
    preferences = {
        k: v
        for k, v in args.items()
        if k
        in (
            "query",
            "cuisine",
            "personalized",
            "similar_to",
            "meal_style",
            "cheapest_first",
            "crunchy",
            "min_spice",
            "max_spice",
        )
    }
    same = (
        preferences == prior
        and cap == memory.get("cap")
        and context.get("quantity") == n
    )
    previous_ids = (
        context.get("shown", [])
        if more or (same and not preferences.get("cheapest_first"))
        else []
    )
    failures = context.get("misses", 0)
    context = dict(search=preferences, quantity=n)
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
    remaining = cap - int(strict) - bag["total"]
    if old:
        remaining += old["quantity"] * old["price"]
        if mild:
            args["max_spice"] = old["spice_level"] - 1
        if cheap:
            remaining = min(remaining, (old["price"] - 1) * n)
    ceiling = cap
    args.update(limit=100, max_price=remaining // n)

    async def options_for(search):
        result = await call("search_restaurants", **search)
        if result.get("message"):
            meta["taste_reason"] = result["message"]
        items = result["items"]
        items = [i for i in items if not old or i["id"] != old["id"]]
        if previous_ids:
            unseen = [i for i in items if i["id"] not in previous_ids]
            if unseen or more:
                items = unseen
        if (
            search.get("personalized")
            or search.get("similar_to")
            or search.get("meal_style")
            or search.get("crunchy")
            or search.get("cheapest_first")
        ):
            # Keep the top ranked listing for each dish before showing variants.
            unique = {}
            for i in items:
                unique.setdefault(i["name"].split(" (")[0], i)
            return list(unique.values())[:3]
        return items[:3]

    async def unavailable(search, qty, available):
        """Only change dish identity. Preserve price, ETA, diet, spice and exclusions."""
        query = search.get("query", "").lower()
        cuisine = search.get("cuisine", "").lower()
        city = p["city"]
        label = (query or cuisine).title()
        if label == "Desserts":
            label = "desserts"
        listed = any(
            restaurants[d["restaurant_id"]]["city"] == city
            and query in d["name"].lower()
            and cuisine in restaurants[d["restaurant_id"]]["cuisine"].lower()
            for d in dishes.values()
        )
        reason = (
            say(
                f"No {label} listed in {city}. ",
                f"{city} mein {label} listed nahi hai. ",
            )
            if not listed
            else say(
                f"No {label} matches these filters in {city}. ",
                f"{city} mein in filters ke saath {label} nahi mila. ",
            )
        )

        def ask(kind, en, hindi):
            context["offer"] = kind
            save()
            return answer(
                reason + say(en, hindi),
                clarify=True,
                refused=True,
                alternative=True,
                substitute=True,
            )

        if qty >= 5 and not listed:
            return ask(
                "bulk",
                f"Is ₹{cap} for all {qty} portions or per person?",
                f"₹{cap} sabhi {qty} portions ke liye hai ya per person?",
            )
        # Choose the most distinctive shared ingredient, never an arbitrary bestseller.
        base = {k: v for k, v in search.items() if k not in ("query", "cuisine")}
        ingredient = next(
            (
                w
                for w in (
                    "chicken",
                    "paneer",
                    "prawn",
                    "mutton",
                    "egg",
                    "fish",
                    "dal",
                    "dosa",
                    "rice",
                    "biryani",
                    "chaat",
                    "vada",
                    "idli",
                    "salad",
                    "noodles",
                )
                if re.search(r"\b" + w + r"\b", query)
            ),
            None,
        )
        if ingredient and ingredient != query:
            results = await call("search_restaurants", **base, query=ingredient)
            picks = {}
            for i in results["items"]:
                dish = i["name"].split(" (")[0]
                if ingredient in dish.lower() and i["id"] not in previous_ids:
                    picks.setdefault(dish, i)
            options = list(picks.values())[:3]
            if options:
                context["shown"] = (previous_ids + [x["id"] for x in options])[-24:]
                save(ids=[x["id"] for x in options], qty=qty)
                return answer(
                    reason
                    + say(
                        f"These {ingredient} alternatives fit your budget for {qty}. Which would you like?",
                        f"{qty} portions ke liye ye {ingredient} options budget mein hain. Kaunsa chahiye?",
                    ),
                    choices=options,
                    quantity=qty,
                    alternative=True,
                    substitute=True,
                )
        if listed and qty > 1:
            return None
        if cuisine == "desserts" or any(
            word in query
            for word in ("gulab", "rasmalai", "chikki", "brownie", "custard")
        ):
            snacks = await options_for({**base, "cuisine": "Street Food"})
            if snacks:
                return ask(
                    "snacks",
                    "Would you like a savoury snack within the same budget?",
                    "Isi budget mein namkeen snack dikhaun?",
                )
        other = await options_for(base)
        if other:
            return ask(
                "other",
                "Would you like to see other dishes with the same limits?",
                "Inhi limits mein doosri dishes dikhaun?",
            )
        if available < p["budget"]:
            # Price discovery only. Never show over-limit dishes as selectable options.
            probe = {
                **base,
                "cheapest_first": True,
                "limit": 1,
                "max_price": (p["budget"] - bag["total"]) // qty,
            }
            broader = (await call("search_restaurants", **probe))["items"]
            if broader:
                minimum = broader[0]["price"] * qty + bag["total"]
                context["ask_budget"] = True
                return ask(
                    "budget",
                    f"Other dishes start at ₹{minimum} for this bag. What total budget should I use?",
                    f"Doosri dishes ke saath total ₹{minimum} se shuru hoga. Budget kitna rakhein?",
                )
        return ask(
            "bulk" if qty > 1 else "other",
            "No alternatives fit either. Which preference would you like to change?",
            "Doosra option bhi nahi mila. Kya badalna chahoge?",
        )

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
    # Taste is optional. A direct request always wins over inferred preferences.
    if not matches and args.get("personalized") and not args.get("similar_to"):
        if any(
            k in args
            for k in (
                "query",
                "cuisine",
                "meal_style",
                "crunchy",
                "min_spice",
                "max_spice",
                "cheapest_first",
            )
        ):
            args.pop("personalized")
            meta.pop("taste_reason", None)
            matches = await options_for(args)
        elif meta.get("taste_reason") == "empty":
            meta.pop("taste_reason")
            return answer(
                say(
                    "I don’t have taste preferences yet. Which dish should I remember? Try ‘remember I like dosa’.",
                    "Abhi koi pasand save nahi hai. Kya yaad rakhun? ‘Yaad rakho mujhe dosa pasand hai’ try karo.",
                ),
                clarify=True,
            )
    if not matches and (args.get("similar_to") or args.get("personalized")):
        return answer(
            say(
                "No related dishes fit your current limits. Which other dish should I try?",
                "In limits mein similar dish nahi mili. Aur kya dekhun?",
            ),
            clarify=True,
        )
    if not matches:
        context["misses"] = failures + 1
        context["ask_budget"] = cap < p["budget"]
        save()
        if more and previous_ids:
            return answer(
                say(
                    "Those were all the matches. Which preference should I change?",
                    "Itne hi options mile. Kya badalna chahoge?",
                ),
                clarify=True,
            )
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
        if not restaurant and not old and (args.get("query") or args.get("cuisine")):
            result = await unavailable(args, n, remaining)
            if result:
                return result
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
        if cap < p["budget"]:
            if failures:
                return answer(
                    say(
                        f"Your chat limit is ₹{cap}, but your profile allows ₹{p['budget']}. What limit should I use?",
                        f"Chat mein ₹{cap} ki limit hai, profile mein ₹{p['budget']}. Kitne tak dekhun?",
                    ),
                    refused=True,
                    clarify=True,
                )
            return answer(
                say(
                    f"No match under ₹{cap}. Change the limit or try another dish?",
                    f"₹{cap} mein match nahi mila. Budget badalna hai ya dish?",
                ),
                refused=True,
                clarify=True,
            )
        if failures:
            return answer(
                say(
                    f"₹{remaining} left. Which dish or delivery time should I try?",
                    f"₹{remaining} bache hain. Kaunsi dish ya delivery time try karun?",
                ),
                refused=True,
                clarify=True,
            )
        return answer(
            say(
                "No match with these filters. Which preference should I change?",
                f"₹{cap} ke andar match nahi mila. Kya badalna chahoge?",
            ),
            refused=True,
            clarify=True,
        )
    if args.get("meal_style"):
        style = args["meal_style"]
        meta["meal_style"] = style
        prefix += {
            "protein": say(
                "Picked by ingredient names. Protein amounts aren’t listed. ",
                "Dish ke naam se chuna hai. Protein ke grams menu mein nahi hain. ",
            ),
            "light": say(
                "These usually make a lighter meal. ",
                "Kuch halka chahiye toh ye dekho. ",
            ),
            "filling": say(
                "These are usually filling. Portion sizes aren’t listed. ",
                "Pet bharne ke liye ye dekho. Portion size menu mein nahi hai. ",
            ),
            "homestyle": say(
                "For a taste of home, try these. ",
                "Ghar jaisa khana chahiye toh ye dekho. ",
            ),
        }[style]
    context["shown"] = (previous_ids + [x["id"] for x in matches])[-24:]
    if (
        lang not in conversation.PICKS
        and previous_ids
        and all(x["id"] not in previous_ids for x in matches)
    ):
        prefix += say("Here are some other options. ", "Ye kuch aur options hain. ")
    save(ids=[x["id"] for x in matches], qty=n, replace=old and old["id"])
    if not old and (
        args.get("crunchy")
        or args.get("cheapest_first")
        or "thoda teekha" in t
        or "slightly spicy" in t
    ):
        first = matches[0]
        taste_words = []
        if args.get("crunchy"):
            taste_words.append(say("usually crunchy", "kurkura"))
        if (args.get("min_spice"), args.get("max_spice")) == (2, 3):
            taste_words.append(say("lightly spiced", "thoda teekha"))
        price = first["price"] * n
        if args.get("min_spice", 0) >= 4:
            taste_words.append(say("spicy", "teekha"))
        lead = say(" and ", " aur ").join(taste_words).capitalize()
        line = f"{first['name']} · ₹{price}"
        if args.get("cheapest_first"):
            line = say(
                f"{first['name']} costs the least at ₹{price}",
                f"Sabse sasta hai {first['name']}, ₹{price} mein",
            )
        if same and args.get("cheapest_first") and not more:
            line = say(
                f"{first['name']} is ₹{price} for {n}, with spice {first['spice_level']}/5 and an ETA of {first['eta']} min",
                f"{first['name']} ₹{price} mein, spice {first['spice_level']}/5. Lagbhag {first['eta']} min lagenge",
            )
        return answer(
            (lead + " — " if lead else "")
            + line
            + ". "
            + say("Which one would you like?", "Kaunsa add karun?"),
            choices=matches,
            quantity=n,
            alternative=bool(p["allergens"]),
            menu_pick=True,
        )
    if (
        lang not in conversation.PICKS
        and same
        and not old
        and previous_ids
        and not p["allergens"]
    ):
        first = matches[0]
        return answer(
            say(
                f"How about {first['name']}? ₹{first['price'] * n} for {n}, around {first['eta']} min.",
                f"{first['name']} kaisa rahega? ₹{first['price'] * n} mein, kareeb {first['eta']} min.",
            ),
            choices=matches,
            quantity=n,
        )
    return answer(
        (
            say(
                f"Replace {old['name']} with which dish?",
                f"{old['name']} ki jagah kya rakhun?",
            )
            if old
            else say(
                f"{matches[0]['name']} is ₹{matches[0]['price'] * n} for {n} and takes about {matches[0]['eta']} min. Which would you like?",
                f"{matches[0]['name']} ₹{matches[0]['price'] * n} mein mil raha hai. Lagbhag {matches[0]['eta']} min lagenge. Kaunsa add karun?",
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
        menu_pick=True,
    )


async def stream(t, plan_id=None):
    q = asyncio.Queue()
    meta = {"model": "local"}

    async def call(name, **args):
        await q.put(dict(tool=name))
        return await invoke(name, args)

    async def run():
        try:
            res = await respond(t, call, meta, plan_id)
        except HTTPException as e:
            res = {"text": str(e.detail), "error": True}
        except Exception:
            res = {
                "text": "Could not process that request. Please try again.",
                "error": True,
            }
        # Keep streamed tool events and preserve the exact text without per-word sleeps.
        for fragment in re.findall(r".{1,48}(?:\s+|$)|\S+\s*", res["text"], re.S):
            await q.put({"delta": fragment})
            await asyncio.sleep(0)
        await q.put({**res, **meta})
        await q.put(None)

    job = asyncio.create_task(run())
    try:
        while (event := await q.get()) is not None:
            yield json.dumps(event) + "\n"
    finally:
        job.cancel()
