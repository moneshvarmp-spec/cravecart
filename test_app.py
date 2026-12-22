"""End-to-end API tests.  Run:  python -m unittest -v"""
import json, os, tempfile, threading, time, unittest, urllib.request, http.cookiejar
os.environ["FOOD_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["ADMIN_PASSWORD"] = "test-admin-pass"
import app, db

class Client:
    def __init__(self, base):
        self.base = base
        self.o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    def call(self, path, body=None, method=None):
        req = urllib.request.Request(self.base + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"}, method=method)
        try:
            with self.o.open(req) as r: return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        db.init()
        cls.srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.srv.server_port}"
    @classmethod
    def tearDownClass(cls): cls.srv.shutdown(); cls.srv.server_close()

    def user(self, email):
        c = Client(self.base)
        s, u = c.call("/api/signup", {"name": "Asha", "email": email, "password": "password123"})
        self.assertEqual(s, 200, u)
        c.call("/api/addresses", {"label": "Home", "line": "12 Test Street", "city": "Bengaluru", "pin": "560001"})
        c.addr = c.call("/api/addresses")[1][0]["id"]
        return c

    def order(self, c, **kw):
        body = {"idem": os.urandom(8).hex(), "address_id": c.addr, "method": "upi", "payment": {"upi": "test@upi"}, **kw}
        return c.call("/api/orders", body)

    def test_auth(self):
        c = Client(self.base)
        self.assertEqual(c.call("/api/cart")[0], 401)
        self.user("a@x.com")
        self.assertEqual(c.call("/api/login", {"email": "a@x.com", "password": "wrong"})[0], 401)
        self.assertEqual(c.call("/api/login", {"email": "a@x.com", "password": "password123"})[0], 200)
        self.assertEqual(c.call("/api/admin/overview")[0], 403)

    def test_order_lifecycle(self):
        c = self.user("b@x.com")
        c.call("/api/cart", {"item_id": 1, "qty": 2})
        self.assertEqual(c.call("/api/cart", {"item_id": 8, "qty": 1})[0], 409)  # other restaurant
        s, o = self.order(c, coupon="WELCOME50")
        self.assertEqual((s, o["discount"], o["status"]), (200, 100, "Order placed"))
        self.assertEqual(c.call(f"/api/orders/{o['id']}/review", {"stars": 5})[0], 400)
        other = self.user("c@x.com")
        self.assertEqual(other.call(f"/api/orders/{o['id']}")[0], 404)
        admin = Client(self.base)
        admin.call("/api/login", {"email": "admin@example.com", "password": "test-admin-pass"})
        for _ in range(4): admin.call(f"/api/admin/orders/{o['id']}/advance", {})
        self.assertEqual(c.call(f"/api/orders/{o['id']}/review", {"stars": 5, "comment": "Great"})[0], 200)
        reasons = [r for x in c.call("/api/recommendations")[1] for r in x["reasons"]]
        self.assertTrue(any("ordered this" in r or "North Indian" in r for r in reasons), reasons)

    def test_payment_failure_keeps_cart_and_cancel_refunds(self):
        c = self.user("d@x.com")
        c.call("/api/cart", {"item_id": 1, "qty": 1})
        self.assertEqual(self.order(c, payment={"upi": "test@fail"})[0], 402)
        self.assertEqual(len(c.call("/api/cart")[1]["items"]), 1)
        key = "same-key-123"
        first = self.order(c, idem=key)[1]
        self.assertEqual(self.order(c, idem=key)[1]["id"], first["id"])  # no double charge
        self.assertEqual(c.call(f"/api/orders/{first['id']}/cancel", {})[1]["status"], "Cancelled")
        self.assertEqual(c.call("/api/me")[1]["wallet"], 100 + first["total"])

    def test_vegetarian_is_never_shown_meat(self):
        c = self.user("e@x.com")
        c.call("/api/prefs", {"veg": True, "cuisines": ["Biryani"], "spice": 2, "budget": 300}, "PUT")
        self.assertTrue(all(x["veg"] for x in c.call("/api/recommendations")[1]))
        self.assertTrue(all(x["veg"] for x in c.call("/api/ask?q=chicken%20biryani")[1]["items"]))
        found = c.call("/api/ask?q=spicy+under+250")[1]["items"]
        self.assertTrue(found and all(x["price"] <= 250 and x["spice"] >= 2 for x in found))

if __name__ == "__main__":
    unittest.main()
