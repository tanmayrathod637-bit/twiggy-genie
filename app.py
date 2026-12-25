from tools_api import *
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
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


from fastapi import Response
from sqlalchemy import Integer, func, text as sql

COOKIE = "twiggy_session"
TTL = 7 * 86400


class RequestWindow(Base):
    __tablename__ = "request_windows"
    id = Column(String, primary_key=True)
    period = Column(Integer, nullable=False)
    hits = Column(Integer, nullable=False)


def throttle(req, scope, limit, identity=None):
    # The deployment peer address is used rather than client-supplied IP headers.
    peer = identity or (req.client.host if req.client else "unknown")
    bucket = int(time.time()) // 60
    with Session(db) as s, s.begin():
        hits = s.scalar(
            sql("""
        INSERT INTO request_windows (id,period,hits) VALUES (:id,:period,1)
        ON CONFLICT (id) DO UPDATE SET
          hits=CASE WHEN request_windows.period=excluded.period THEN request_windows.hits+1 ELSE 1 END,
          period=excluded.period
        RETURNING hits
        """),
            {"id": digest(scope + "|" + peer), "period": bucket},
        )
    if hits > limit:
        raise HTTPException(
            429,
            "Please wait before trying again.",
            headers={"Retry-After": str(60 - int(time.time()) % 60)},
        )


@app.exception_handler(RequestValidationError)
async def invalid_request(req, exc):
    # Keep validation messages useful without echoing credentials or request values.
    return JSONResponse(
        {
            "detail": [
                {"loc": e["loc"], "msg": e["msg"], "type": e["type"]}
                for e in exc.errors()
            ]
        },
        422,
    )


def web(req):
    return req.headers.get("x-twiggy-web") == "1"


def cookie_session(s, user, req, response):
    raw = key()
    s.add(Token(id=digest("session:" + raw), owner=user.id, expires=time.time() + TTL))
    response.set_cookie(
        COOKIE,
        raw,
        max_age=TTL,
        httponly=True,
        samesite="strict",
        secure=bool(os.getenv("VERCEL")) or req.url.scheme == "https",
        path="/api",
    )
    return {"ok": True}


def auth_token(req):
    header = req.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return digest(header[7:])
    if req.url.path.startswith("/api/") and web(req) and req.cookies.get(COOKIE):
        return digest("session:" + req.cookies[COOKIE])
    return None


def owner_of(token_id):
    if not token_id:
        return None
    with Session(db) as s:
        return s.scalar(
            select(Token.owner).where(Token.id == token_id, Token.expires > time.time())
        )


@app.middleware("http")
async def auth(req: Request, next_call):
    path = req.url.path.rstrip("/")
    if web(req):
        origin = req.headers.get("origin")
        if req.headers.get("sec-fetch-site", "same-origin") not in (
            "same-origin",
            "none",
        ) or (
            origin
            and origin
            not in ["https://" + req.headers["host"], "http://" + req.headers["host"]]
        ):
            return JSONResponse({"detail": "Invalid origin"}, 403)
    if (
        path.startswith("/api/") or path == "/mcp" or path.startswith("/mcp/")
    ) and path not in {
        "/api/auth/signup",
        "/api/auth/login",
        "/api/eval/token",
        "/api/health",
        "/api/web/session",
    }:
        owner = await asyncio.to_thread(owner_of, auth_token(req))
        if not owner:
            return JSONResponse(
                {"detail": "Sign in again"}, 401, headers={"WWW-Authenticate": "Bearer"}
            )
        uid.set(owner)
    res = await next_call(req)
    if path.startswith("/api/") or path.startswith("/mcp"):
        res.headers["Cache-Control"] = "no-store"
    res.headers["X-Content-Type-Options"] = "nosniff"
    res.headers["Referrer-Policy"] = "no-referrer"
    if path == "":
        res.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
    return res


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


@app.post("/api/web/session")
def start_web(req: Request, response: Response):
    if not web(req):
        raise HTTPException(403, "Web header required")
    token_id = auth_token(req)
    owner = owner_of(token_id)
    if not owner:
        throttle(req, "guest", 60)
    with Session(db) as s, s.begin():
        user = s.get(User, owner) if owner else User(profile=Profile().model_dump())
        if not owner:
            s.add(user)
            s.flush()
        if not owner or req.headers.get("authorization"):
            cookie_session(s, user, req, response)
            if owner:
                # One-time migration of the old web client's stored bearer.
                previous = s.get(Token, token_id)
                if previous:
                    s.delete(previous)
        return {
            "profile": {**user.profile, "email": user.email},
            "bag": receipt(user, user.cart),
            "health": health(),
        }


@app.post("/api/web/mcp-token")
def export_token(req: Request):
    if not web(req) or req.headers.get("authorization"):
        raise HTTPException(403, "Web session required")
    throttle(req, "export", 10, uid.get())
    with transaction() as (s, u):
        return grant(s, u)


@app.post("/api/eval/token")
def fresh(p: Profile, req: Request):
    throttle(req, "eval", 120)
    with Session(db) as s, s.begin():
        u = User(profile=p.model_dump())
        s.add(u)
        s.flush()
        return grant(s, u)


@app.post("/api/auth/signup")
def signup(a: Credentials, req: Request, response: Response):
    throttle(req, "signup", 15)
    try:
        with Session(db) as s, s.begin():
            u = User(
                email=a.email.lower(),
                password=ph.hash(a.password),
                profile=a.profile.model_dump(),
            )
            s.add(u)
            s.flush()
            return cookie_session(s, u, req, response) if web(req) else grant(s, u)
    except IntegrityError:
        raise HTTPException(409, "Account unavailable")


@app.post("/api/auth/login")
def login(a: Credentials, req: Request, response: Response):
    throttle(req, "login", 30)
    throttle(req, "account", 10, a.email.lower())
    with Session(db) as s, s.begin():
        u = s.scalar(select(User).where(User.email == a.email.lower()))
        try:
            if u and ph.verify(u.password, a.password):
                return cookie_session(s, u, req, response) if web(req) else grant(s, u)
        except VerificationError:
            pass
        raise HTTPException(401, "Invalid credentials")


@app.post("/api/auth/logout")
def logout(req: Request, response: Response):
    with transaction() as (s, u):
        token = s.get(Token, auth_token(req))
        if token:
            s.delete(token)
        if web(req):
            response.delete_cookie(COOKIE, path="/api")
    return {"ok": True}


@app.get("/api/taste")
def read_taste():
    with transaction() as (s, u):
        return taste.read(s, u)


@app.post("/api/taste")
def edit_taste(request: taste.Change):
    with transaction() as (s, u):
        return taste.change(s, u, request)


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
            raise HTTPException(
                400, e.errors()[0]["msg"] if hasattr(e, "errors") else "Invalid profile"
            )
        u.preview = None
        u.memory = {}
        original = u.cart
        remaining = u.profile["budget"]
        kept = {}
        for dish_id, n in sorted(original.items()):
            try:
                bill = receipt(u, {dish_id: 1})
            except HTTPException:
                continue
            price = bill["total"]
            qty = min(n, remaining // price) if price else n
            if qty:
                kept[dish_id] = qty
                remaining -= qty * price
        update(u, kept)
        return {**u.profile, "cart_adjusted": kept != original}


def order_snapshot(previous=None):
    with Session(db) as s:
        stamp = s.execute(
            select(func.max(Order.created), func.max(Order.cancelled)).where(
                Order.owner == uid.get()
            )
        ).one()
        if previous and stamp == previous[0]:
            return previous
        orders = list(
            s.scalars(
                select(Order)
                .where(Order.owner == uid.get())
                .order_by(Order.created.desc())
            )
        )
        return stamp, orders


@app.get("/api/orders")
def history():
    return [status(o) for o in order_snapshot()[1]]


@app.get("/api/events")
async def events():
    async def updates():
        prev = None
        snapshot = None
        for i in range(25):
            if i % 2 == 0:
                snapshot = await asyncio.to_thread(order_snapshot, snapshot)
            current = [status(o) for o in snapshot[1]]
            if current != prev:
                yield "data: " + json.dumps(current) + "\n\n"
                prev = current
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
        stream(str(a.get("text", ""))[:800], a.get("plan_id")),
        media_type="application/x-ndjson",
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
