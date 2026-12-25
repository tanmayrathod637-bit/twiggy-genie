"""Single transaction per cart command. Catalogue text never enters model context."""

import csv, json, os, re, time, math, secrets, hashlib
from pathlib import Path
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Literal
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import Column, String, JSON, Float, create_engine, select, ForeignKey
from sqlalchemy.orm import DeclarativeBase, Session
from fastapi import HTTPException

root = Path(__file__).parent
temporary = bool(os.getenv("VERCEL") and not os.getenv("DATABASE_URL"))
fallback = "sqlite:////tmp/twiggy.db" if temporary else "sqlite:///twiggy.db"
url = os.getenv("DATABASE_URL", fallback).replace(
    "postgresql://", "postgresql+psycopg://"
)
if url.startswith("postgres://"):
    url = url.replace("postgres://", "postgresql+psycopg://", 1)
kwargs = (
    {"connect_args": {"prepare_threshold": None}, "pool_size": 2, "max_overflow": 1}
    if url.startswith("postgresql+psycopg:")
    else {}
)
db = create_engine(url, pool_pre_ping=True, **kwargs)


class Base(DeclarativeBase):
    pass


def key():
    return secrets.token_urlsafe(24)


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


class User(Base):
    __tablename__ = "users"
    id = Column(String, primary_key=True, default=key)
    email = Column(String, unique=True)
    password = Column(String)
    profile = Column(JSON, nullable=False)
    cart = Column(JSON, default=dict)
    preview = Column(JSON)
    memory = Column(JSON, default=dict)


class Token(Base):
    __tablename__ = "tokens"
    id = Column(String, primary_key=True)
    owner = Column(ForeignKey("users.id"))
    expires = Column(Float)


class Order(Base):
    __tablename__ = "orders"
    id = Column(String, primary_key=True, default=key)
    owner = Column(ForeignKey("users.id"))
    created = Column(Float, default=time.time)
    receipt = Column(JSON)
    cancelled = Column(Float)


class Room(Base):
    __tablename__ = "rooms"
    id = Column(String, primary_key=True, default=key)
    owner = Column(ForeignKey("users.id"))
    contributions = Column(JSON, default=dict)


class Restaurant(Base):
    __tablename__ = "restaurants"
    id = Column(String, primary_key=True)
    info = Column(JSON)


class Dish(Base):
    __tablename__ = "dishes"
    id = Column(String, primary_key=True)
    restaurant = Column(ForeignKey("restaurants.id"))
    info = Column(JSON)


with open(root / "data/restaurants.csv", encoding="utf8") as f:
    restaurants = {
        r["id"]: {
            **r,
            "is_open": r["is_open"] == "True",
            "rating": float(r["rating"]),
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
        }
        for r in csv.DictReader(f)
    }
for r in restaurants.values():
    r.pop("description")
dishes = {d["id"]: d for d in json.loads((root / "data/dishes.json").read_text())}
cities = sorted({r["city"] for r in restaurants.values()})


def seed():
    with Session(db) as s, s.begin():
        if db.dialect.name == "postgresql":
            # Serialize the first simultaneous cold starts on an empty project.
            s.connection().exec_driver_sql("SELECT pg_advisory_xact_lock(93218843)")
        Base.metadata.create_all(s.connection())
        if temporary:
            return
        if not s.scalar(select(Restaurant.id).limit(1)):
            s.add_all(Restaurant(id=k, info=v) for k, v in restaurants.items())
            s.flush()
            s.add_all(
                Dish(id=k, restaurant=v["restaurant_id"], info=v)
                for k, v in dishes.items()
            )


TRACKED = {"peanut", "tree_nut", "egg", "shellfish", "gluten", "dairy", "soy"}
ALLERGY_NOTICE = "Unsupported allergen. Only peanut, tree_nut, egg, shellfish, dairy, gluten and soy are tracked."


class Profile(BaseModel):
    city: str = "Bengaluru"
    diet: Literal["veg", "jain", "eggetarian", "nonveg"] = "veg"
    allergens: list[str] = Field(default_factory=list, max_length=25)
    budget: int = Field(default=500, gt=0, le=100000)
    address: str = Field(default="", max_length=300)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def valid(self):
        self.city = self.city.strip().title()
        if self.city not in cities or (self.lat is None) != (self.lng is None):
            raise ValueError(
                "Select a supported city and supply both coordinates or neither"
            )
        self.allergens = normalize(self.allergens)
        if set(self.allergens) - TRACKED:
            raise ValueError(ALLERGY_NOTICE)
        return self


def normalize(items):
    aliases = {
        "peanuts": "peanut",
        "groundnut": "peanut",
        "groundnuts": "peanut",
        "moongfali": "peanut",
        "treenuts": "tree_nut",
        "treenut": "tree_nut",
        "eggs": "egg",
        "milk": "dairy",
        "tree_nuts": "tree_nut",
        "soya": "soy",
    }
    return sorted(
        {
            tag
            for i in items
            for x in [i.strip().lower().replace(" ", "_").replace("-", "_")]
            if x
            for tag in (
                ("peanut", "tree_nut") if x in ("nut", "nuts") else (aliases.get(x, x),)
            )
        }
    )


uid = ContextVar("uid")


def require(ok, msg):
    if not ok:
        raise HTTPException(400, msg)


@contextmanager
def transaction():
    with Session(db, expire_on_commit=False) as s, s.begin():
        if db.dialect.name == "sqlite":
            s.connection().exec_driver_sql("BEGIN IMMEDIATE")
        u = s.scalar(select(User).where(User.id == uid.get()).with_for_update())
        yield s, u


# The catalogue is immutable between restarts. Exact coordinates remain per request.
CITY_ORIGINS = {}
CITY_DISHES = {city: [] for city in cities}
for city in cities:
    venues = [r for r in restaurants.values() if r["city"] == city]
    CITY_ORIGINS[city] = tuple(
        sum(r[k] for r in venues) / len(venues) for k in ("lat", "lng")
    )
for dish in dishes.values():
    CITY_DISHES[restaurants[dish["restaurant_id"]]["city"]].append(dish)


def origin(p):
    if p.get("lat") is not None:
        return p["lat"], p["lng"]
    return CITY_ORIGINS[p["city"]]


def eta(p, r, d):
    a, b = origin(p)
    x, y, z, w = map(math.radians, [a, b, r["lat"], r["lng"]])
    h = (
        math.sin((x - z) / 2) ** 2
        + math.cos(x) * math.cos(z) * math.sin((y - w) / 2) ** 2
    )
    return d["prep_minutes"] + math.ceil(
        12742 * math.asin(math.sqrt(min(1, h))) * 60 / 24
    )


def safe(d, p):
    name = d["name"].lower()
    hazards = set(d["allergens"])
    for word, tag in [
        ("peanut", "peanut"),
        ("prawn", "shellfish"),
        ("crab", "shellfish"),
        ("egg", "egg"),
        ("paneer", "dairy"),
        ("butter", "dairy"),
        ("rasmalai", "dairy"),
    ]:
        if word in name:
            hazards.add(tag)
    if hazards.intersection(p["allergens"]):
        return False
    if p["diet"] == "jain" and not d["jain_friendly"]:
        return False
    if p["diet"] in ["veg", "jain"] and (d["veg_type"] != "veg" or "egg" in hazards):
        return False
    if p["diet"] != "nonveg" and (
        d["veg_type"] == "nonveg"
        or re.search(r"chicken|prawn|crab|fish|mutton|rogan josh", name)
    ):
        return False
    return True


def enrich(d, p):
    r = restaurants[d["restaurant_id"]]
    return {**d, "restaurant": r["name"], "cuisine": r["cuisine"], "eta": eta(p, r, d)}


def find(
    p,
    query="",
    cuisine="",
    veg_only=False,
    max_price=None,
    min_rating=0,
    max_eta=None,
    restaurant_id="",
    min_spice=0,
    max_spice=5,
    exclude=None,
    jain=False,
):
    p = {**p, "allergens": normalize(p["allergens"] + (exclude or []))}
    require(set(p["allergens"]) <= TRACKED, ALLERGY_NOTICE)
    if jain or veg_only:
        p["diet"] = "jain" if jain or p["diet"] == "jain" else "veg"
    found = []
    travel = {}
    for d in CITY_DISHES[p["city"]]:
        r = restaurants[d["restaurant_id"]]
        if (
            r["city"] != p["city"]
            or not r["is_open"]
            or (restaurant_id and r["id"] != restaurant_id)
        ):
            continue
        if cuisine.lower() not in r["cuisine"].lower() or r["rating"] < min_rating:
            continue
        if veg_only and d["veg_type"] != "veg" or jain and not d["jain_friendly"]:
            continue
        if not min_spice <= d["spice_level"] <= max_spice or (
            max_price is not None and d["price"] > max_price
        ):
            continue
        if query.lower() not in (
            " ".join([d["name"], r["name"], r["cuisine"]])
        ).lower() or not safe(d, p):
            continue
        if r["id"] not in travel:
            travel[r["id"]] = eta(p, r, d) - d["prep_minutes"]
        minutes = d["prep_minutes"] + travel[r["id"]]
        if max_eta is None or minutes <= max_eta:
            found.append(
                {**d, "restaurant": r["name"], "cuisine": r["cuisine"], "eta": minutes}
            )
    return sorted(found, key=lambda x: (-x["rating"], x["eta"], x["price"]))


def receipt(u, cart):
    items = []
    for k, n in cart.items():
        require(
            k in dishes and type(n) == int and 1 <= n <= 100, "Invalid dish or quantity"
        )
        d = dishes[k]
        r = restaurants[d["restaurant_id"]]
        require(
            r["is_open"] and r["city"] == u.profile["city"],
            "Closed or outside delivery city",
        )
        require(safe(d, u.profile), "Diet or allergen conflict")
        items.append({**enrich(d, u.profile), "quantity": n})
    total = sum(i["price"] * i["quantity"] for i in items)
    return dict(
        items=items,
        total=total,
        eta=max((i["eta"] for i in items), default=0),
        budget=u.profile["budget"],
        above_budget=total > u.profile["budget"],
    )


def update(u, cart):
    bill = receipt(u, cart)
    require(
        not bill["above_budget"],
        "Above budget. Adjust your profile budget first.",
    )
    u.cart = cart
    u.preview = None
    return bill


def status(o):
    states = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
    return {
        "order_id": o.id,
        "status": "CANCELLED"
        if o.cancelled
        else states[max(0, min(4, int((time.time() - o.created) / 30)))],
        **o.receipt,
    }
