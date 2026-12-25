"""Bounded public lookups. Never fetch a URL from a message or search hit."""

import asyncio
import html
import re
import time
import xml.etree.ElementTree as ET
from urllib.parse import quote, urlencode

import httpx

CITIES = {
    "bengaluru": (12.97, 77.59),
    "bangalore": (12.97, 77.59),
    "indore": (22.72, 75.86),
    "delhi": (28.61, 77.21),
    "pune": (18.52, 73.86),
    "hyderabad": (17.39, 78.49),
    "chennai": (13.08, 80.27),
    "mumbai": (19.08, 72.88),
}
CACHE = {}


def kind(t):
    if re.search(r"\b(weather|forecast|mausam|temperature)\b|मौसम", t):
        return "weather"
    if re.search(r"\b(news|headlines|khabar|latest updates?)\b|समाचार|खबर", t):
        return "news"
    if re.search(
        r"^(?:search(?: the)? web|web search|look up|wikipedia|search online|google|search for)\b|\b(with sources|online search|web pe|internet se|sources do)\b",
        t,
    ):
        return "reference"


def subject(t):
    return (
        re.sub(
            r"\b(search|the web|web|online|look up|wikipedia|google|for|with sources|sources do|web pe|internet se|karo|batao|btao|latest|today|news|headlines|what is|tell me about|kya hai|about)\b",
            " ",
            t,
            flags=re.I,
        )
        .strip(" .?:-")[:120]
        .strip()
    )


async def fetch(c, kind, q):
    if kind == "weather":
        lat, lon = CITIES[q]
        url = "https://api.open-meteo.com/v1/forecast?" + urlencode(
            dict(
                latitude=lat,
                longitude=lon,
                current="temperature_2m,precipitation",
                timezone="Asia/Kolkata",
            )
        )
        w = (await c.get(url)).raise_for_status().json()["current"]
        return [
            dict(
                title="Open-Meteo · " + q.title(),
                url=url,
                detail=f"{q.title()} · {float(w['temperature_2m']):g}°C · {float(w['precipitation']):g} mm precipitation · {w['time'].replace('T', ' ')} IST",
            )
        ]
    if kind == "news":
        r = (
            await c.get(
                "https://news.google.com/rss/search",
                params=dict(q=q + " when:2d", hl="en-IN", gl="IN", ceid="IN:en"),
            )
        ).raise_for_status()
        if len(r.content) > 1500000 or b"<!DOCTYPE" in r.content:
            return []
        rows = []
        for it in ET.fromstring(r.content).findall("./channel/item"):
            url = it.findtext("link", "")
            if url.startswith("https://news.google.com/rss/articles/"):
                rows.append(
                    dict(
                        title=it.findtext("title", "")[:185],
                        url=url,
                        detail=it.findtext("pubDate", "")[:25],
                    )
                )
            if len(rows) == 3:
                break
        return rows
    wiki = "https://en.wikipedia.org"
    data = (
        (await c.get(wiki + "/w/rest.php/v1/search/page", params=dict(q=q, limit=2)))
        .raise_for_status()
        .json()
    )
    rows = []
    for page in data["pages"][:2]:
        key = quote(page["key"], safe="")
        detail = html.unescape(
            re.sub("<[^>]+>", "", page.get("excerpt") or page.get("description") or "")
        )
        if not rows:
            try:
                r = await c.get(wiki + "/api/rest_v1/page/summary/" + key, timeout=2)
                if r.is_success:
                    detail = r.json().get("extract") or detail
            except (ValueError, httpx.HTTPError):
                pass
        rows.append(
            dict(
                title=page["title"][:120],
                url=wiki + "/wiki/" + key,
                detail=detail[:650],
            )
        )
    return rows


async def lookup(mode, text, city):
    q = subject(text)
    if mode == "weather":
        q = next(
            (k for k in CITIES if re.search(r"\b" + k + r"\b", text.lower())), None
        )
        if (
            not q
            and re.search(
                r"\b(?:in|at|for) [a-z]+|[a-z]+ (?:ka|mein) mausam", text.lower()
            )
            and "aaj ka" not in text.lower()
        ):
            return []
        q = q or city.lower()
    elif mode == "news":
        q = q or "India"
    if not q:
        return []
    key = (mode, q)
    now = time.monotonic()
    if key in CACHE and now - CACHE[key][0] < 300:
        return CACHE[key][1]
    try:
        async with (
            asyncio.timeout(6),
            httpx.AsyncClient(
                timeout=4,
                trust_env=False,
                headers={
                    "User-Agent": "TwiggyGenie/1.0 (https://github.com/tanmayrathod637-bit/twiggy-genie)"
                },
            ) as c,
        ):
            rows = await fetch(c, mode, q)
        if len(CACHE) >= 128:
            CACHE.pop(next(iter(CACHE)))
        CACHE[key] = (now, rows)
        return rows
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        TimeoutError,
        ET.ParseError,
        AttributeError,
    ):
        return []
