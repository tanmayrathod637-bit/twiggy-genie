import os, tempfile, unittest
from fastapi.testclient import TestClient
from concurrent.futures import ThreadPoolExecutor

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + tmp.name + "/test.db"
from app import (
    app,
    Token,
    User,
    Order,
    db,
    Session,
    digest,
    restaurants,
    dishes,
    select,
)


class System(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = TestClient(app).__enter__()

    @classmethod
    def tearDownClass(cls):
        cls.c.__exit__(None, None, None)

    def fresh(self, **kw):
        self.t = self.c.post("/api/eval/token", json=kw).json()["token"]
        self.h = {"Authorization": "Bearer " + self.t}

    def setUp(self):
        self.fresh()

    def call(self, name, fail=False, **args):
        r = self.c.post("/api/tools/" + name, json=args, headers=self.h)
        self.assertEqual(r.status_code, 400 if fail else 200, r.text[:200])
        return r.json()

    def preview(self, n=1):
        self.call("add_to_cart", dish_id="D0001", quantity=n)
        return self.call("preview_order")["confirmation_id"]

    def test_auth(self):
        self.assertEqual(self.c.post("/mcp").status_code, 401)
        a = {"email": "demo@example.org", "password": "example-test-only"}
        self.c.post("/api/auth/signup", json=a).raise_for_status()
        self.assertEqual(
            self.c.post(
                "/api/auth/login", json={**a, "password": "wrongword"}
            ).status_code,
            401,
        )
        self.c.post("/api/auth/login", json=a).raise_for_status()
        self.c.post("/api/auth/logout", headers=self.h)
        self.assertEqual(self.c.get("/api/profile", headers=self.h).status_code, 401)

    def test_cross_user(self):
        k = self.preview()
        old = self.h
        self.fresh()
        self.assertEqual(self.call("view_cart")["total"], 0)
        self.call("place_order", True, confirmation_id=k)
        h, self.h = self.h, old
        o = self.call("place_order", confirmation_id=k)
        self.h = h
        self.call("cancel_order", True, order_id=o["order_id"])
        self.call("track_order", True, order_id=o["order_id"])

    def test_concurrent(self):
        k = self.preview()

        def submit(_):
            return self.c.post(
                "/api/tools/place_order", headers=self.h, json={"confirmation_id": k}
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(submit, range(2))), [200, 400])

    def test_expired(self):
        k = self.preview()
        with Session(db) as s, s.begin():
            user = s.get(User, s.get(Token, digest(self.t)).owner)
            user.preview = {**user.preview, "expires": 0}
        self.call("place_order", True, confirmation_id=k)

    def test_stale(self):
        k = self.preview()
        self.call("edit_cart", dish_id="D0001", quantity=0)
        self.call("place_order", True, confirmation_id=k)

    def test_high(self):
        self.fresh(budget=5000)
        k = self.preview(7)
        second = self.call("place_order", confirmation_id=k)
        self.assertTrue(second["requires_second_confirmation"])
        self.call("place_order", True, confirmation_id=k)
        self.assertEqual(
            self.call("place_order", confirmation_id=second["confirmation_id"])[
                "status"
            ],
            "PLACED",
        )

    def test_budget(self):
        self.call("add_to_cart", True, dish_id="D0001", quantity=10)

    def test_diet(self):
        self.call("add_to_cart", True, dish_id="D0002")
        self.fresh(diet="jain")
        self.call("add_to_cart", True, dish_id="D0001")

    def test_allergen(self):
        self.fresh(allergens=["peanut"])
        self.call("add_to_cart", True, dish_id="D2718")

    def test_closed(self):
        d = next(
            i for i in dishes.values() if not restaurants[i["restaurant_id"]]["is_open"]
        )
        self.fresh(city=restaurants[d["restaurant_id"]]["city"], diet="nonveg")
        self.call("add_to_cart", True, dish_id=d["id"])

    def test_injection(self):
        for k in ["R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118"]:
            self.assertNotIn(
                "description", self.call("get_menu", restaurant_id=k)["restaurants"][0]
            )

    def test_lifecycle(self):
        o = self.call("place_order", confirmation_id=self.preview())
        import time

        for i, state in enumerate(
            ["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], 1
        ):
            with Session(db) as s, s.begin():
                s.get(Order, o["order_id"]).created = time.time() - i * 30 - 1
            self.assertEqual(
                self.call("track_order", order_id=o["order_id"])["status"], state
            )
        self.call("cancel_order", True, order_id=o["order_id"])

    def test_group(self):
        self.preview()
        code = self.c.post("/api/room", headers=self.h).json()["id"]
        url = "/api/room/" + code
        host = self.h
        self.fresh()
        self.preview()
        self.c.post(url, headers=self.h, json={"add": True}).raise_for_status()
        self.assertEqual(
            self.c.post(url, headers=self.h, json={"merge": True}).status_code, 400
        )
        self.c.post(url, headers=host, json={"merge": True}).raise_for_status()


if __name__ == "__main__":
    unittest.main()
