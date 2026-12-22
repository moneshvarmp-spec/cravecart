"""Food delivery server (Python standard library only).  Run:  python app.py"""
import json, os, re, secrets, sqlite3, time
from datetime import datetime
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs
import db, recommender

STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
SPEED = float(os.environ.get("DEMO_SPEED", "1"))
STAGES = [("Order placed", 0), ("Restaurant accepted", 15), ("Preparing your food", 35), ("Out for delivery", 75), ("Delivered", 150)]
COUPONS = {"WELCOME50": dict(pct=50, cap=100, min=199, first=True, text="50% off up to ₹100 on your first order"),
           "SAVE10": dict(pct=10, cap=75, min=299, first=False, text="10% off up to ₹75 above ₹299")}
FAILED = {}  # email -> [timestamps] for login throttling

class ApiError(Exception):
    def __init__(self, msg, code=400): super().__init__(msg); self.code = code

ROUTES = []
def route(method, pattern, auth=True, admin=False):
    def deco(fn):
        ROUTES.append((method, re.compile("^" + pattern + "$"), fn, auth, admin)); return fn
    return deco

def now_hour(): return datetime.now().hour
def rows(c, sql, *a): return [dict(r) for r in c.execute(sql, a)]
def text(b, k, lo=1, hi=200):
    v = str(b.get(k, "")).strip()
    if not lo <= len(v) <= hi: raise ApiError(f"Please enter a valid {k.replace('_', ' ')}")
    return v
def integer(b, k, lo, hi):
    v = b.get(k)
    if type(v) is not int or not lo <= v <= hi: raise ApiError(f"Invalid {k}")
    return v
def public_user(u):
    return dict(id=u["id"], name=u["name"], email=u["email"], phone=u["phone"], is_admin=u["is_admin"],
                prefs=json.loads(u["prefs"] or "{}"), wallet=u["wallet"])

def start_session(h, c, uid):
    tok = secrets.token_urlsafe(32)
    c.execute("INSERT INTO sessions VALUES(?,?,?)", (tok, uid, time.time() + 7 * 86400))
    h.set_cookie = f"sid={tok}; HttpOnly; SameSite=Strict; Path=/; Max-Age=604800"

# ---------- accounts ----------
@route("POST", "/api/signup", auth=False)
def signup(h, c, u, b):
    email = text(b, "email", 5, 120).lower()
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): raise ApiError("Please enter a valid email")
    pw = str(b.get("password", ""))
    if not 8 <= len(pw) <= 128: raise ApiError("Password must be 8 to 128 characters")
    phone = str(b.get("phone", "")).strip()
    if phone and not re.match(r"^\+?\d{10,13}$", phone): raise ApiError("Phone must be 10 to 13 digits")
    try:
        uid = c.execute("INSERT INTO users(name,email,phone,pw,wallet,created) VALUES(?,?,?,?,?,?)",
                        (text(b, "name", 2, 60), email, phone, db.hash_pw(pw), 100, time.time())).lastrowid
    except sqlite3.IntegrityError:
        raise ApiError("That email is already registered")
    start_session(h, c, uid)
    return public_user(c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone())

@route("POST", "/api/login", auth=False)
def login(h, c, u, b):
    email = str(b.get("email", "")).strip().lower()
    recent = [t for t in FAILED.get(email, []) if time.time() - t < 300]
    if len(recent) >= 5: raise ApiError("Too many attempts. Try again in 5 minutes.", 429)
    row = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    if not row or row["pw"] == "x$x" or not db.check_pw(str(b.get("password", ""))[:128], row["pw"]):
        FAILED[email] = recent + [time.time()]
        raise ApiError("Wrong email or password", 401)
    FAILED.pop(email, None)
    start_session(h, c, row["id"])
    return public_user(row)

@route("POST", "/api/logout")
def logout(h, c, u, b):
    c.execute("DELETE FROM sessions WHERE token=?", (h.token,))
    h.set_cookie = "sid=; Path=/; Max-Age=0"
    return {}

@route("GET", "/api/me")
def me(h, c, u, q): return public_user(u)

@route("PUT", "/api/prefs")
def set_prefs(h, c, u, b):
    cuisines = [x for x in b.get("cuisines", []) if isinstance(x, str)][:10]
    prefs = dict(veg=bool(b.get("veg")), cuisines=cuisines, spice=integer(b, "spice", 0, 3), budget=integer(b, "budget", 50, 5000))
    c.execute("UPDATE users SET prefs=? WHERE id=?", (json.dumps(prefs), u["id"]))
    return prefs

@route("GET", "/api/addresses")
def addresses(h, c, u, q): return rows(c, "SELECT * FROM addresses WHERE user_id=?", u["id"])

@route("POST", "/api/addresses")
def add_address(h, c, u, b):
    pin = text(b, "pin", 6, 6)
    if not pin.isdigit(): raise ApiError("PIN code must be 6 digits")
    c.execute("INSERT INTO addresses(user_id,label,line,city,pin) VALUES(?,?,?,?,?)",
              (u["id"], text(b, "label", 1, 20), text(b, "line", 5), text(b, "city", 2, 50), pin))
    return addresses(h, c, u, {})

# ---------- catalogue ----------
def is_open(r): return bool(r["is_open"] and r["open_hour"] <= now_hour() < r["close_hour"])

@route("GET", "/api/restaurants")
def restaurants(h, c, u, q):
    term = f"%{q.get('q', '')[:50]}%"
    res = rows(c, """SELECT * FROM restaurants r WHERE name LIKE ? OR cuisine LIKE ? OR
        EXISTS(SELECT 1 FROM items i WHERE i.restaurant_id=r.id AND i.name LIKE ?)""", term, term, term)
    favs = {r["restaurant_id"] for r in c.execute("SELECT * FROM favourites WHERE user_id=?", (u["id"],))}
    for r in res: r.update(open=is_open(r), favourite=r["id"] in favs)
    key = {"rating": lambda r: -r["rating"], "time": lambda r: r["eta"], "fee": lambda r: r["fee"]}.get(q.get("sort"), lambda r: -r["rating"])
    return sorted(res, key=lambda r: (not r["open"], key(r)))

@route("GET", r"/api/restaurants/(\d+)")
def restaurant(h, c, u, q, rid):
    r = c.execute("SELECT * FROM restaurants WHERE id=?", (rid,)).fetchone()
    if not r: raise ApiError("Not found", 404)
    return {**dict(r), "open": is_open(r), "items": rows(c, "SELECT * FROM items WHERE restaurant_id=?", rid),
            "reviews": rows(c, """SELECT v.stars, v.comment, v.created, u.name FROM reviews v JOIN users u ON u.id=v.user_id
                                  WHERE restaurant_id=? ORDER BY v.id DESC LIMIT 10""", rid)}

@route("POST", r"/api/restaurants/(\d+)/favourite")
def favourite(h, c, u, b, rid):
    if not c.execute("DELETE FROM favourites WHERE user_id=? AND restaurant_id=?", (u["id"], rid)).rowcount:
        c.execute("INSERT INTO favourites VALUES(?,?)", (u["id"], rid)); return {"favourite": True}
    return {"favourite": False}

@route("GET", "/api/recommendations")
def recs(h, c, u, q): return recommender.recommend(c, u, now_hour())

@route("GET", "/api/ask")
def ask(h, c, u, q): return recommender.ask(c, u, q.get("q", ""), now_hour())

# ---------- cart ----------
def cart_view(c, u, code=""):
    items = rows(c, """SELECT i.id, i.name, i.price, i.emoji, i.stock, i.available, k.qty, r.id restaurant_id,
        r.name restaurant, r.fee, r.is_open, r.open_hour, r.close_hour FROM cart k JOIN items i ON i.id=k.item_id
        JOIN restaurants r ON r.id=i.restaurant_id WHERE k.user_id=? ORDER BY i.id""", u["id"])
    sub = sum(i["price"] * i["qty"] for i in items)
    fee = (0 if sub >= 499 else items[0]["fee"]) if items else 0
    discount, note = 0, ""
    code = code.strip().upper()
    if code and items:
        cp = COUPONS.get(code)
        had = c.execute("SELECT 1 FROM orders WHERE user_id=? AND cancelled=0", (u["id"],)).fetchone()
        if not cp: note = "Unknown coupon"
        elif sub < cp["min"]: note = f"Add ₹{cp['min'] - sub} more to use {code}"
        elif cp["first"] and had: note = "Valid on your first order only"
        else: discount, note = min(cp["cap"], sub * cp["pct"] // 100), f"{code} applied"
    tax = round((sub - discount) * 0.05)
    return dict(items=items, subtotal=sub, fee=fee, discount=discount, tax=tax, total=sub - discount + fee + tax,
                coupon=code if discount else "", note=note, coupons={k: v["text"] for k, v in COUPONS.items()})

@route("GET", "/api/cart")
def get_cart(h, c, u, q): return cart_view(c, u, q.get("coupon", ""))

@route("POST", "/api/cart")
def set_cart(h, c, u, b):
    iid, qty = integer(b, "item_id", 1, 10**9), integer(b, "qty", 0, 20)
    it = c.execute("SELECT i.*, r.is_open, r.open_hour, r.close_hour FROM items i JOIN restaurants r ON r.id=i.restaurant_id WHERE i.id=?", (iid,)).fetchone()
    if not it: raise ApiError("Item not found", 404)
    if qty == 0:
        c.execute("DELETE FROM cart WHERE user_id=? AND item_id=?", (u["id"], iid))
    else:
        if not is_open(it): raise ApiError("This restaurant is closed right now")
        if not it["available"] or it["stock"] < qty: raise ApiError(f"{it['name']} isn't available in that quantity")
        other = c.execute("SELECT 1 FROM cart k JOIN items i ON i.id=k.item_id WHERE k.user_id=? AND i.restaurant_id<>?",
                          (u["id"], it["restaurant_id"])).fetchone()
        if other:
            if not b.get("replace"): raise ApiError("Your cart has items from another restaurant", 409)
            c.execute("DELETE FROM cart WHERE user_id=?", (u["id"],))
        c.execute("INSERT INTO cart VALUES(?,?,?) ON CONFLICT(user_id,item_id) DO UPDATE SET qty=excluded.qty", (u["id"], iid, qty))
    return cart_view(c, u)

# ---------- payment (SIMULATED: replace charge() with a real gateway) ----------
def luhn(n):
    s = 0
    for i, d in enumerate(reversed(n)):
        x = int(d) * (2 if i % 2 else 1); s += x - 9 if x > 9 else x
    return s % 10 == 0

def charge(method, d, amount):
    """Returns (pay_status, reference). Card data is validated and discarded, never stored."""
    ref = "TEST-" + secrets.token_hex(5).upper()
    if method == "cod": return "pay on delivery", ref
    if method == "wallet": return "paid", ref
    if method == "upi":
        v = str(d.get("upi", ""))
        if not re.match(r"^[\w.\-]{2,}@[a-z]{2,}$", v): raise ApiError("Enter a UPI ID like name@bank", 402)
        if v.endswith("@fail"): raise ApiError("Payment declined (test). Nothing was charged.", 402)
        return "paid", ref
    if method == "card":
        num = re.sub(r"\s", "", str(d.get("card", "")))
        m = re.match(r"^(\d\d)/(\d\d)$", str(d.get("expiry", "")))
        if num != "4111111111111111" or not luhn(num):
            raise ApiError("Test mode: only the test card 4111 1111 1111 1111 works", 402)
        now = datetime.now()
        if not m or not 1 <= int(m[1]) <= 12 or (2000 + int(m[2]), int(m[1])) < (now.year, now.month):
            raise ApiError("Card expiry is invalid", 402)
        if not re.match(r"^\d{3}$", str(d.get("cvv", ""))): raise ApiError("CVV must be 3 digits", 402)
        return "paid", ref + "-1111"
    raise ApiError("Choose a payment method")

# ---------- orders ----------
def order_view(c, o):
    age = (time.time() - o["created"]) * SPEED
    stage = max(i for i, (_, at) in enumerate(STAGES) if age >= at)
    stage = min(len(STAGES) - 1, stage + o["boost"])
    r = c.execute("SELECT name FROM restaurants WHERE id=?", (o["restaurant_id"],)).fetchone()
    status = "Cancelled" if o["cancelled"] else STAGES[stage][0]
    eta = 0 if stage == 4 or o["cancelled"] else max(1, round((STAGES[4][1] - age) / SPEED / 60))
    return {**{k: o[k] for k in ("id", "created", "subtotal", "discount", "fee", "tax", "total", "method", "pay_status", "pay_ref", "address", "restaurant_id")},
            "restaurant": r["name"], "status": status, "stage": stage, "stages": [s for s, _ in STAGES],
            "eta_min": eta, "can_cancel": not o["cancelled"] and stage < 2,
            "rider": "Demo rider" if stage >= 3 and not o["cancelled"] else None,
            "reviewed": bool(c.execute("SELECT 1 FROM reviews WHERE order_id=?", (o["id"],)).fetchone()),
            "items": rows(c, "SELECT item_id,name,price,qty FROM order_items WHERE order_id=?", o["id"])}

def own_order(c, u, oid):
    o = c.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (oid, u["id"])).fetchone()
    if not o: raise ApiError("Order not found", 404)
    return o

@route("POST", "/api/orders")
def place_order(h, c, u, b):
    idem = text(b, "idem", 8, 64)
    c.execute("BEGIN IMMEDIATE")  # stock, wallet and order change together or not at all
    old = c.execute("SELECT * FROM orders WHERE user_id=? AND idem=?", (u["id"], idem)).fetchone()
    if old: return order_view(c, old)
    u = c.execute("SELECT * FROM users WHERE id=?", (u["id"],)).fetchone()
    cart = cart_view(c, u, str(b.get("coupon", "")))
    if not cart["items"]: raise ApiError("Your cart is empty")
    a = c.execute("SELECT * FROM addresses WHERE id=? AND user_id=?", (b.get("address_id") if type(b.get("address_id")) is int else 0, u["id"])).fetchone()
    if not a: raise ApiError("Add and select a delivery address")
    for i in cart["items"]:
        if not is_open(i): raise ApiError("This restaurant is closed right now")
        if not i["available"] or i["stock"] < i["qty"]: raise ApiError(f"{i['name']} just went out of stock")
    method = b.get("method")
    if method == "wallet" and u["wallet"] < cart["total"]: raise ApiError("Not enough wallet balance", 402)
    status, ref = charge(method, b.get("payment") or {}, cart["total"])
    oid = c.execute("""INSERT INTO orders(user_id,restaurant_id,address,subtotal,discount,fee,tax,total,coupon,method,pay_status,pay_ref,created,idem)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (u["id"], cart["items"][0]["restaurant_id"], f"{a['label']}: {a['line']}, {a['city']} {a['pin']}",
        cart["subtotal"], cart["discount"], cart["fee"], cart["tax"], cart["total"], cart["coupon"], method, status, ref, time.time(), idem)).lastrowid
    for i in cart["items"]:
        c.execute("INSERT INTO order_items VALUES(?,?,?,?,?)", (oid, i["id"], i["name"], i["price"], i["qty"]))
        c.execute("UPDATE items SET stock=stock-? WHERE id=?", (i["qty"], i["id"]))
    if method == "wallet": c.execute("UPDATE users SET wallet=wallet-? WHERE id=?", (cart["total"], u["id"]))
    c.execute("DELETE FROM cart WHERE user_id=?", (u["id"],))
    return order_view(c, c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())

@route("GET", "/api/orders")
def orders(h, c, u, q):
    return [order_view(c, o) for o in c.execute("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 30", (u["id"],)).fetchall()]

@route("GET", r"/api/orders/(\d+)")
def order(h, c, u, q, oid): return order_view(c, own_order(c, u, oid))

@route("POST", r"/api/orders/(\d+)/cancel")
def cancel(h, c, u, b, oid):
    c.execute("BEGIN IMMEDIATE")
    o = own_order(c, u, oid)
    if not order_view(c, o)["can_cancel"]: raise ApiError("This order can no longer be cancelled")
    refund = o["pay_status"] == "paid"  # demo: every refund goes to the in-app wallet
    c.execute("UPDATE orders SET cancelled=1, pay_status=? WHERE id=?", ("refunded to wallet" if refund else "not charged", oid))
    if refund: c.execute("UPDATE users SET wallet=wallet+? WHERE id=?", (o["total"], u["id"]))
    for i in c.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall():
        c.execute("UPDATE items SET stock=stock+? WHERE id=?", (i["qty"], i["item_id"]))
    return order_view(c, own_order(c, u, oid))

@route("POST", r"/api/orders/(\d+)/reorder")
def reorder(h, c, u, b, oid):
    own_order(c, u, oid)
    c.execute("DELETE FROM cart WHERE user_id=?", (u["id"],))
    skipped = []
    for i in c.execute("SELECT * FROM order_items WHERE order_id=?", (oid,)).fetchall():
        try: set_cart(h, c, u, {"item_id": i["item_id"], "qty": i["qty"]})
        except ApiError: skipped.append(i["name"])
    return {"skipped": skipped}

@route("POST", r"/api/orders/(\d+)/review")
def review(h, c, u, b, oid):
    c.execute("BEGIN IMMEDIATE")
    o = own_order(c, u, oid)
    v = order_view(c, o)
    if v["status"] != "Delivered": raise ApiError("You can rate after delivery")
    if v["reviewed"]: raise ApiError("Already rated")
    stars = integer(b, "stars", 1, 5)
    c.execute("INSERT INTO reviews(order_id,user_id,restaurant_id,stars,comment,created) VALUES(?,?,?,?,?,?)",
              (oid, u["id"], o["restaurant_id"], stars, str(b.get("comment", ""))[:500], time.time()))
    c.execute("UPDATE restaurants SET rating=(rating*rating_count+?)/(rating_count+1), rating_count=rating_count+1 WHERE id=?", (stars, o["restaurant_id"]))
    for i in v["items"]:
        c.execute("INSERT OR REPLACE INTO item_ratings VALUES(?,?,?)", (u["id"], i["item_id"], stars))
        c.execute("UPDATE items SET rating=(rating*rating_count+?)/(rating_count+1), rating_count=rating_count+1 WHERE id=?", (stars, i["item_id"]))
    return {}

# ---------- admin / restaurant panel ----------
@route("GET", "/api/admin/overview", admin=True)
def overview(h, c, u, q):
    live = [order_view(c, o) for o in c.execute("SELECT * FROM orders WHERE address<>'seed' ORDER BY id DESC LIMIT 25").fetchall()]
    return dict(orders=live, restaurants=rows(c, "SELECT * FROM restaurants"),
                items=rows(c, "SELECT i.*, r.name restaurant FROM items i JOIN restaurants r ON r.id=i.restaurant_id"))

@route("POST", r"/api/admin/items/(\d+)", admin=True)
def admin_item(h, c, u, b, iid):
    c.execute("UPDATE items SET available=?, stock=?, price=? WHERE id=?",
              (int(bool(b.get("available"))), integer(b, "stock", 0, 10000), integer(b, "price", 1, 100000), iid))
    return {}

@route("POST", r"/api/admin/restaurants/(\d+)", admin=True)
def admin_rest(h, c, u, b, rid):
    c.execute("UPDATE restaurants SET is_open=? WHERE id=?", (int(bool(b.get("is_open"))), rid)); return {}

@route("POST", r"/api/admin/orders/(\d+)/advance", admin=True)
def advance(h, c, u, b, oid):
    c.execute("UPDATE orders SET boost=boost+1 WHERE id=? AND cancelled=0", (oid,)); return {}

# ---------- HTTP ----------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def reply(self, code, body, ctype="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
        self.send_header("Cache-Control", "no-store")
        if self.set_cookie: self.send_header("Set-Cookie", self.set_cookie)
        self.end_headers(); self.wfile.write(body)

    def handle_any(self, method):
        self.set_cookie = None
        url = urlparse(self.path)
        if method == "GET" and url.path in FILES:
            name, ctype = FILES[url.path]
            with open(os.path.join(STATIC, name), "rb") as f: return self.reply(200, f.read(), ctype)
        c = db.connect()
        try:
            for m, pat, fn, auth, admin in ROUTES:
                match = pat.match(url.path)
                if m != method or not match: continue
                jar = SimpleCookie(self.headers.get("Cookie", ""))
                self.token = jar["sid"].value if "sid" in jar else ""
                user = c.execute("SELECT u.* FROM sessions s JOIN users u ON u.id=s.user_id WHERE token=? AND expires>?",
                                 (self.token, time.time())).fetchone()
                if auth and not user: raise ApiError("Please sign in", 401)
                if admin and not user["is_admin"]: raise ApiError("Admins only", 403)
                if method == "GET":
                    data = {k: v[0] for k, v in parse_qs(url.query).items()}
                else:
                    # Requiring JSON blocks cross-site form posts
                    if not self.headers.get("Content-Type", "").startswith("application/json"): raise ApiError("JSON required", 415)
                    n = int(self.headers.get("Content-Length") or 0)
                    if not 0 <= n <= 20000: raise ApiError("Request too large", 413)
                    data = json.loads(self.rfile.read(n) or b"{}")
                    if not isinstance(data, dict): raise ApiError("Invalid request")
                result = fn(self, c, user, data, *[int(g) for g in match.groups()])
                if c.in_transaction: c.execute("COMMIT")
                return self.reply(200, json.dumps(result).encode())
            raise ApiError("Not found", 404)
        except ApiError as e:
            if c.in_transaction: c.execute("ROLLBACK")
            self.reply(e.code, json.dumps({"error": str(e)}).encode())
        except (ValueError, TypeError, OverflowError):
            if c.in_transaction: c.execute("ROLLBACK")
            self.reply(400, b'{"error":"Invalid request"}')
        finally:
            c.close()

    def do_GET(self): self.handle_any("GET")
    def do_POST(self): self.handle_any("POST")
    def do_PUT(self): self.handle_any("PUT")

if __name__ == "__main__":
    db.init()
    port = int(os.environ.get("PORT", 8000))
    host = os.environ.get("HOST", "127.0.0.1")
    print(f"Open http://localhost:{port}")
    ThreadingHTTPServer((host, port), Handler).serve_forever()
