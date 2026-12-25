"""Account-level taste preferences and local content-based recommendations."""

from collections import Counter
from functools import lru_cache
import math
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Column, Float, ForeignKey, JSON, String, select

from commerce import Base, Order, dishes, require


class Taste(Base):
    __tablename__ = "taste_profiles"
    owner = Column(ForeignKey("users.id"), primary_key=True)
    favourites = Column(JSON, nullable=False)
    spice = Column(String, nullable=False)
    since = Column(Float, nullable=False)


def family(item):
    return item["name"].split(" (")[0]


NAMES = sorted({family(d) for d in dishes.values()})
TOPICS = NAMES + [
    "Paneer",
    "Dosa",
    "Biryani",
    "Salad",
    "Chicken",
    "Rice",
    "Dal",
    "Idli",
]
# Tags describe culinary similarity only. They never establish dietary safety.
TAGS = {
    "south indian": ("dosa", "upma", "idli", "medu vada", "lemon rice"),
    "breakfast": ("dosa", "upma", "idli", "medu vada", "paratha"),
    "crisp": ("dosa", "puri", "medu vada", "vada pav", "fish fry", "chikki"),
    "street snack": ("puri", "chaat", "dabeli", "pav", "roll"),
    "rice bowl": ("rice", "biryani", "khichdi"),
    "indo chinese": ("chilli", "hakka", "manchurian", "fried rice", "kung pao"),
    "dessert": ("brownie", "custard", "chikki", "rasmalai", "gulab jamun"),
    "gravy": ("masala", "makhani", "rogan josh", "kadai", "butter", "curry"),
    "fresh": ("salad", "sprouts", "quinoa", "bowl"),
    "comfort": ("thali", "khichdi", "dal makhani", "paratha", "jeera rice"),
}


@lru_cache(maxsize=128)
def vector(name):
    text = name.lower()
    v = {w: 1.0 for w in text.split()}
    for tag, terms in TAGS.items():
        if tag == "gravy" and "dosa" in text:
            continue
        if any(term in text for term in terms):
            v["tag:" + tag] = 1.45
    norm = math.sqrt(sum(x * x for x in v.values()))
    return {k: x / norm for k, x in v.items()}


def dot(a, b):
    return sum(value * b.get(k, 0) for k, value in a.items())


def history(s, u, since):
    orders = s.scalars(
        select(Order)
        .where(Order.owner == u.id, Order.cancelled.is_(None), Order.created > since)
        .order_by(Order.created.desc())
        .limit(30)
    )
    counts = Counter()
    for order in orders:
        counts.update(
            sorted(
                {
                    family(dishes[i["id"]])
                    for i in order.receipt["items"]
                    if i["id"] in dishes
                }
            )
        )
    return counts


def read(s, u):
    rec = s.get(Taste, u.id)
    past = history(s, u, rec.since if rec else 0)
    return dict(
        favourites=rec.favourites if rec else [],
        spice=rec.spice if rec else "any",
        recent=dict(past.most_common(5)),
    )


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["save", "remove", "spice", "clear"]
    name: str = ""
    spice: Literal["any", "mild", "medium", "hot"] = "any"


def change(s, u, request):
    rec = s.get(Taste, u.id)
    if rec is None:
        rec = Taste(owner=u.id, favourites=[], spice="any", since=0)
        s.add(rec)
    if request.action == "clear":
        rec.favourites = []
        rec.spice = "any"
        rec.since = time.time()
    elif request.action == "spice":
        rec.spice = request.spice
    else:
        require(request.name in TOPICS, "Choose a menu dish")
        names = [n for n in rec.favourites if n != request.name]
        if request.action == "save":
            require(len(names) < 12, "Remove a favourite before saving another")
            names.insert(0, request.name)
        rec.favourites = names
    s.flush()
    return read(s, u)


def ranked(s, u, items, personalized, similar_to):
    """Compute cosine similarity after commerce filtering and before truncation."""
    profile = (
        read(s, u) if personalized else dict(favourites=[], recent={}, spice="any")
    )
    anchor = similar_to.strip().lower()
    if anchor:
        seeds = [n for n in NAMES if n.lower() == anchor] or [
            n for n in NAMES if anchor in n.lower()
        ]
        require(bool(seeds), "Choose a listed dish for similarity")
        items = [i for i in items if family(i) not in seeds]
    elif personalized and not (
        profile["favourites"] or profile["recent"] or profile["spice"] != "any"
    ):
        return [], "empty"
    else:
        seeds = []
    tastes = Counter(profile["recent"])
    for name in profile["favourites"]:
        tastes[name] += 6
    centroid = Counter()
    for name, weight in tastes.items():
        for k, v in vector(name).items():
            centroid[k] += v * weight
    norm = math.sqrt(sum(v * v for v in centroid.values())) or 1
    target = {"mild": 1, "medium": 3, "hot": 5}.get(profile["spice"])

    def score(i):
        name = family(i)
        v = vector(name)
        similarity = max((dot(v, vector(n)) for n in seeds), default=0)
        affinity = dot(v, centroid) / norm
        spice = (1 - abs(i["spice_level"] - target) / 5) if target else 0
        if seeds and similarity <= 0:
            return -1
        if not seeds and not target and affinity <= 0:
            return -1
        return 4 * similarity + affinity + 0.65 * spice

    scored = [(score(i), i) for i in items]
    matches = [i for val, i in sorted(scored, key=lambda pair: -pair[0]) if val >= 0]
    if seeds:
        return matches, "Similar to " + similar_to
    reasons = []
    if profile["favourites"]:
        reasons.append("saved favourites")
    if profile["recent"]:
        reasons.append("past orders")
    if target:
        reasons.append(profile["spice"] + " spice preference")
    return matches, "Based on " + ", ".join(reasons)
