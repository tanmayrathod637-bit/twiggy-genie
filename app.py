from tools_api import *
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy.exc import IntegrityError
import asyncio, httpx
from contextlib import asynccontextmanager

remote = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app):
    seed()
    async with mcp.session_manager.run():
        yield


app = FastAPI(lifespan=lifespan, title="Twiggy Genie")


@app.middleware("http")
async def auth(req: Request, next_call):
    path = req.url.path.rstrip("/")
    if (
        path.startswith("/api/") or path == "/mcp" or path.startswith("/mcp/")
    ) and path not in (
        "/api/auth/signup",
        "/api/auth/login",
        "/api/eval/token",
        "/api/health",
    ):
        header = req.headers.get("authorization", "")
        with Session(db) as s:
            t = (
                s.get(Token, digest(header[7:]))
                if header.lower().startswith("bearer ")
                else None
            )
            if not t or t.expires <= time.time():
                return JSONResponse(
                    {"detail": "Sign in again"},
                    401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
            uid.set(t.owner)
    return await next_call(req)


app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=os.getenv("ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(
        ","
    )
    + [
        os.environ[k]
        for k in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_BRANCH_URL")
        if os.getenv(k)
    ]
    + (["twiggy-genie.vercel.app"] if os.getenv("VERCEL") else []),
)
ph = PasswordHasher()


class Credentials(BaseModel):
    email: str = Field(min_length=4, max_length=180, pattern=r"^\S+@\S+\.\S+$")
    password: str = Field(min_length=8, max_length=128)
    profile: Profile = Field(default_factory=Profile)


def grant(s, u):
    token = key()
    s.add(Token(owner=u.id, id=digest(token), expires=time.time() + 86400 * 7))
    return {"token": token}


@app.get("/api/health")
def health():
    return dict(
        ok=True,
        cities=cities,
        storage="temporary" if temporary else db.dialect.name,
        agent="Groq" if os.getenv("GROQ_API_KEY") else "Local",
    )


@app.post("/api/eval/token")
def fresh(p: Profile):
    with Session(db) as s, s.begin():
        u = User(profile=p.model_dump())
        s.add(u)
        s.flush()
        return grant(s, u)


@app.post("/api/auth/signup")
def signup(a: Credentials):
    try:
        with Session(db) as s, s.begin():
            u = User(
                email=a.email.lower(),
                password=ph.hash(a.password),
                profile=a.profile.model_dump(),
            )
            s.add(u)
            s.flush()
            return grant(s, u)
    except IntegrityError:
        raise HTTPException(409, "Account unavailable")


@app.post("/api/auth/login")
def login(a: Credentials):
    with Session(db) as s, s.begin():
        u = s.scalar(select(User).where(User.email == a.email.lower()))
        try:
            if u and ph.verify(u.password, a.password):
                return grant(s, u)
        except VerificationError:
            pass
        raise HTTPException(401, "Invalid credentials")


@app.post("/api/auth/logout")
def logout(req: Request):
    with transaction() as (s, u):
        s.delete(s.get(Token, digest(req.headers["authorization"][7:])))
    return {"ok": True}


@app.get("/api/profile")
def profile():
    with transaction() as (s, u):
        return {**u.profile, "email": u.email}


@app.patch("/api/profile")
def change(p: dict):
    with transaction() as (s, u):
        try:
            u.profile = Profile(**{**u.profile, **p}).model_dump()
        except ValueError as e:
            raise HTTPException(400, str(e))
        u.preview = None
        u.memory = {}
        try:
            receipt(u, u.cart)
        except HTTPException:
            u.cart = {}
        return u.profile


@app.get("/api/orders")
def history():
    with transaction() as (s, u):
        return [
            status(o)
            for o in s.scalars(
                select(Order).where(Order.owner == u.id).order_by(Order.created.desc())
            )
        ]


@app.get("/api/events")
async def events():
    async def updates():
        prev = None
        for _ in range(25):
            orders = await asyncio.to_thread(history)
            if orders != prev:
                yield "data: " + json.dumps(orders) + "\n\n"
            prev = orders
            await asyncio.sleep(2)

    return StreamingResponse(
        updates(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/api/tools/{name}")
async def tool(name: str, args: dict):
    return await invoke(name, args)


@app.post("/api/room")
def room():
    with transaction() as (s, u):
        r = Room(owner=u.id)
        s.add(r)
        s.flush()
        return dict(id=r.id)


@app.post("/api/room/{code}")
def share(code: str, a: dict):
    with transaction() as (s, u):
        r = s.scalar(select(Room).where(Room.id == code).with_for_update())
        require(r, "Room unavailable")
        parts = r.contributions.copy()
        require(
            sum(bool(a.get(k)) for k in ("merge", "remove", "add")) + ("vote" in a)
            <= 1,
            "Choose one group action",
        )
        host = s.get(User, r.owner)

        def revision():
            return digest(json.dumps(parts, sort_keys=True))

        if a.get("merge"):
            require(u.id == r.owner, "Only the host can import")
            require(
                a.get("revision") == revision(),
                "Group picks changed. Refresh and review the new total.",
            )
        if a.get("remove"):
            parts.pop(u.id, None)
        elif a.get("add"):
            require(u.cart, "Add a dish first")
            require(
                u.profile["city"] == host.profile["city"],
                "Switch to the host city before sharing.",
            )
            receipt(u, u.cart)
            parts[u.id] = {
                "cart": u.cart,
                "name": str(a.get("name", "")).strip()[:30] or "Friend",
                "vote": 0,
            }
        elif "vote" in a:
            require(u.id in parts and a["vote"] in (0, 1), "Share a bag before voting")
            parts[u.id] = {**parts[u.id], "vote": int(a["vote"])}
        if parts != r.contributions:
            r.contributions = parts
        c = {}
        members = []
        for member, part in parts.items():
            for k, n in part["cart"].items():
                c[k] = c.get(k, 0) + n
            members.append(
                dict(
                    name=part["name"],
                    mine=member == u.id,
                    vote=part["vote"],
                    total=sum(dishes[k]["price"] * n for k, n in part["cart"].items()),
                    items=[
                        f"{dishes[k]['name']} × {n}" for k, n in part["cart"].items()
                    ],
                )
            )
        if a.get("merge"):
            require(u.id == r.owner and c, "Only host can import a nonempty bag")
            for person in parts:
                receipt(s.get(User, person), parts[person]["cart"])
            update(u, c)
            u.memory = {}
        return dict(
            host=u.id == r.owner,
            members=members,
            city=host.profile["city"],
            revision=revision(),
            total=sum(m["total"] for m in members),
            ready=sum(m["vote"] for m in members),
        )


@app.get("/api/weather")
async def weather():
    p = profile()
    a, b = origin({"city": p["city"]})
    temp = None
    rain = False
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            w = (
                await client.get(
                    "https://api.open-meteo.com/v1/forecast",
                    params={
                        "latitude": round(a, 2),
                        "longitude": round(b, 2),
                        "current": "temperature_2m,precipitation",
                    },
                )
            ).json()["current"]
            temp = float(w["temperature_2m"])
            rain = float(w["precipitation"]) > 0
    except (httpx.HTTPError, ValueError, KeyError, TypeError, ImportError):
        temp = None
    hour = time.gmtime(time.time() + 19800).tm_hour
    return recommend(p, temp, rain, hour)


def recommend(p, temp, rain, hour):
    meal = (
        "Breakfast"
        if hour < 11
        else "Lunch"
        if hour < 16
        else "Snack time"
        if hour < 19
        else "Dinner"
    )
    reason = meal
    terms = {
        "Breakfast": ["dosa", "idli"],
        "Lunch": ["thali", "rice"],
        "Snack time": ["chaat", "pav"],
        "Dinner": ["biryani", "dal"],
    }[meal]
    if temp is not None and rain:
        reason = "Rainy day"
        terms = ["pav", "chai", "samosa", "dal"]
    elif temp is not None and temp > 30:
        reason = "Hot outside"
        terms = [
            "lassi",
            "kulfi",
            "ice cream",
            "raita",
            "salad",
            "fruit custard",
            "rasmalai",
            "lemon rice",
        ]
    elif temp is not None and temp < 18:
        reason = "Cool outside"
        terms = ["soup", "chai", "dal", "pav"]
    eligible = find(p, max_price=p["budget"])
    for term in terms:
        dish = next((d for d in eligible if term in d["name"].lower()), None)
        if dish:
            return dict(
                temp=temp, reason=reason, pick=dish["name"], price=dish["price"]
            )
    if eligible:
        return dict(
            temp=temp, reason=meal, pick=eligible[0]["name"], price=eligible[0]["price"]
        )
    return dict(temp=temp, reason=meal, pick=None)


from agent import stream


@app.post("/api/chat")
async def chat(a: dict):
    return StreamingResponse(
        stream(str(a.get("text", ""))[:800]), media_type="application/x-ndjson"
    )


app.mount("/assets", StaticFiles(directory=root / "web"))
from fastapi.responses import FileResponse


@app.get("/")
def index():
    if temporary:
        from fastapi.responses import HTMLResponse

        return HTMLResponse(
            (root / "web/index.html")
            .read_text()
            .replace(
                "<body>",
                '<body><div style="background:#d0fb80;text-align:center;padding:6px;font-size:14px">Demo · Temporary sessions. Use sample details only.</div>',
            )
        )
    return FileResponse(root / "web/index.html")


app.mount("/", remote)
