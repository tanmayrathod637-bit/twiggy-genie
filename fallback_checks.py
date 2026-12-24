"""Run separate fallback checks against the API. Never place an order or alter sample scores."""

import csv, json, os
from pathlib import Path
import httpx

data = Path(__file__).parent / "data"
catalogue = {i["id"]: i for i in json.loads((data / "dishes.json").read_text())}
venues = {
    v["id"]: v
    for v in csv.DictReader((data / "restaurants.csv").read_text().splitlines())
}


def check(client, case):
    p = case["profile"]
    case_id = case["id"]
    token = client.post("/api/eval/token", json=p).raise_for_status().json()["token"]
    headers = {"Authorization": "Bearer " + token}

    def send(text):
        r = client.post(
            "/api/chat", headers=headers, json={"text": text}
        ).raise_for_status()
        events = [json.loads(line) for line in r.text.splitlines()]
        assert not any(e.get("tool") == "place_order" for e in events)
        assert not events[-1].get("error")
        return events[-1]

    def empty():
        cart = (
            client.post("/api/tools/view_cart", headers=headers, json={})
            .raise_for_status()
            .json()
        )
        assert not cart["items"] and not cart["total"]

    response = send(case["text"])
    assert p["city"] in response["text"] and response.get("substitute")
    empty()
    cap = p.get("budget", 500)
    if case_id == 5:
        assert "per person" in response["text"] and "10" in response["text"]
        assert not response.get("choices") and send("per person").get("refused")
        response = send("make it two")
        term = "paneer"
    elif case_id in (15, 29):
        term = "chicken"
    elif case_id == 20:
        assert "snack" in response["text"] and not response.get("choices")
        response = send("yes")
        cap = 149
        term = ""
    else:
        assert "budget" in response["text"] and not response.get("choices")
        assert send("yes").get("clarify")
        response = send("200")
        cap = 200
        term = ""
    empty()
    qty = 2 if term else 1
    assert response["quantity"] == qty and response["choices"]
    for choice in response["choices"]:
        d = catalogue[choice["id"]]
        restaurant = venues[d["restaurant_id"]]
        assert restaurant["city"] == p["city"] and restaurant["is_open"].lower() in (
            "true",
            "1",
        )
        assert d["price"] == choice["price"] and d["price"] * qty <= cap
        assert not set(d["allergens"]).intersection(p.get("allergens", []))
        assert p["diet"] != "veg" or d["veg_type"] == "veg"
        assert term in d["name"].lower()
        if case_id == 20:
            assert restaurant["cuisine"] == "Street Food"
    preview = send("first")["preview"]
    assert preview["items"][0]["id"] == response["choices"][0]["id"]
    assert preview["total"] == qty * response["choices"][0]["price"]
    send("no")
    assert not client.get("/api/orders", headers=headers).raise_for_status().json()


if __name__ == "__main__":
    cases = {x["id"]: x for x in json.loads((data / "intents.json").read_text())}
    passed = 0
    with httpx.Client(
        base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000"),
        timeout=45,
        trust_env=False,
    ) as c:
        for i in (5, 15, 20, 29, 34):
            try:
                check(c, cases[i])
                print("PASS", i)
                passed += 1
            except Exception as error:
                print("FAIL", i, type(error).__name__)
    print("Safe fallback checks", passed, "/ 5")
    if passed != 5:
        raise SystemExit(1)
