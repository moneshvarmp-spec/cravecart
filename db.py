"""SQLite schema, password hashing and demo seed data."""
import hashlib, json, os, random, secrets, sqlite3, time

DB_PATH = os.environ.get("FOOD_DB", os.path.join(os.path.dirname(os.path.abspath(__file__)), "food.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
  phone TEXT, pw TEXT NOT NULL, is_admin INTEGER DEFAULT 0, prefs TEXT DEFAULT '{}', wallet INTEGER DEFAULT 0, created REAL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, expires REAL);
CREATE TABLE IF NOT EXISTS addresses(id INTEGER PRIMARY KEY, user_id INTEGER, label TEXT, line TEXT, city TEXT, pin TEXT);
CREATE TABLE IF NOT EXISTS restaurants(id INTEGER PRIMARY KEY, name TEXT, cuisine TEXT, emoji TEXT, area TEXT,
  eta INTEGER, fee INTEGER, open_hour INTEGER, close_hour INTEGER, is_open INTEGER DEFAULT 1, rating REAL, rating_count INTEGER);
CREATE TABLE IF NOT EXISTS items(id INTEGER PRIMARY KEY, restaurant_id INTEGER, name TEXT, category TEXT, cuisine TEXT,
  price INTEGER, veg INTEGER, spice INTEGER, emoji TEXT, description TEXT, stock INTEGER, available INTEGER DEFAULT 1,
  rating REAL, rating_count INTEGER);
CREATE TABLE IF NOT EXISTS cart(user_id INTEGER, item_id INTEGER, qty INTEGER, PRIMARY KEY(user_id,item_id));
CREATE TABLE IF NOT EXISTS favourites(user_id INTEGER, restaurant_id INTEGER, PRIMARY KEY(user_id,restaurant_id));
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY, user_id INTEGER, restaurant_id INTEGER, address TEXT,
  subtotal INTEGER, discount INTEGER, fee INTEGER, tax INTEGER, total INTEGER, coupon TEXT, method TEXT,
  pay_status TEXT, pay_ref TEXT, created REAL, boost INTEGER DEFAULT 0, cancelled INTEGER DEFAULT 0, idem TEXT,
  UNIQUE(user_id,idem));
CREATE TABLE IF NOT EXISTS order_items(order_id INTEGER, item_id INTEGER, name TEXT, price INTEGER, qty INTEGER);
CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY, order_id INTEGER UNIQUE, user_id INTEGER, restaurant_id INTEGER,
  stars INTEGER, comment TEXT, created REAL);
CREATE TABLE IF NOT EXISTS item_ratings(user_id INTEGER, item_id INTEGER, stars INTEGER, PRIMARY KEY(user_id,item_id));
"""

def hash_pw(password, salt=None):
    salt = salt or secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()
    return f"{salt}${h}"

def check_pw(password, stored):
    salt = stored.split("$")[0]
    return secrets.compare_digest(hash_pw(password, salt), stored)

def connect():
    c = sqlite3.connect(DB_PATH, timeout=10, isolation_level=None)  # autocommit; BEGIN used explicitly
    c.row_factory = sqlite3.Row
    return c

# name, cuisine, emoji, area, eta, fee, open, close, dishes(name, category, price, veg, spice, emoji, description)
RESTAURANTS = [
 ("Tandoor Trail","North Indian","🍛","MG Road",32,35,0,24,[
  ("Paneer Butter Masala","Main",260,1,1,"🍛","Cottage cheese in a creamy tomato gravy"),
  ("Butter Chicken","Main",320,0,1,"🍗","Tandoori chicken in a buttery gravy"),
  ("Dal Makhani","Main",220,1,1,"🥘","Slow-cooked black lentils"),
  ("Garlic Naan","Bread",60,1,0,"🫓","Tandoor bread with garlic"),
  ("Chicken Tikka","Starter",280,0,2,"🍢","Char-grilled marinated chicken"),
  ("Gulab Jamun","Dessert",90,1,0,"🍮","Two warm syrup dumplings")]),
 ("Dosa Junction","South Indian","🥞","Indiranagar",22,25,0,24,[
  ("Masala Dosa","Breakfast",110,1,1,"🥞","Crisp dosa with potato filling"),
  ("Idli Vada Combo","Breakfast",90,1,1,"🍘","Two idli, one vada, sambar"),
  ("Ghee Podi Dosa","Breakfast",130,1,3,"🥞","Fiery gunpowder and ghee"),
  ("Curd Rice","Main",100,1,0,"🍚","Cooling rice with tempering"),
  ("Filter Coffee","Beverage",45,1,0,"☕","Strong South Indian coffee")]),
 ("Biryani Court","Biryani","🍲","Koramangala",38,40,0,24,[
  ("Chicken Dum Biryani","Main",290,0,2,"🍲","Basmati layered with chicken"),
  ("Mutton Biryani","Main",390,0,2,"🍲","Slow-cooked mutton and rice"),
  ("Veg Dum Biryani","Main",220,1,2,"🍲","Vegetables and saffron rice"),
  ("Chicken 65","Starter",240,0,3,"🍗","Spicy fried chicken"),
  ("Double ka Meetha","Dessert",110,1,0,"🍮","Hyderabadi bread pudding")]),
 ("Slice Republic","Italian","🍕","HSR Layout",30,30,0,24,[
  ("Margherita Pizza","Main",249,1,0,"🍕","Tomato, mozzarella, basil"),
  ("Pepperoni Pizza","Main",399,0,1,"🍕","Loaded pepperoni"),
  ("Farmhouse Pizza","Main",329,1,1,"🍕","Peppers, onion, mushroom"),
  ("Penne Arrabbiata","Main",230,1,2,"🍝","Spicy tomato pasta"),
  ("Garlic Bread","Starter",130,1,0,"🥖","Cheesy garlic bread"),
  ("Tiramisu","Dessert",180,1,0,"🍰","Coffee and mascarpone")]),
 ("Wok Express","Chinese","🥡","Whitefield",28,30,0,24,[
  ("Veg Hakka Noodles","Main",180,1,1,"🍜","Wok-tossed noodles"),
  ("Chicken Fried Rice","Main",220,0,1,"🍚","Egg and chicken rice"),
  ("Chilli Paneer","Starter",230,1,3,"🌶️","Paneer in chilli sauce"),
  ("Chicken Manchurian","Starter",250,0,2,"🥡","Saucy chicken dumplings"),
  ("Veg Momos","Starter",140,1,1,"🥟","Steamed, with red chutney")]),
 ("Burger Barn","American","🍔","Jayanagar",25,25,0,24,[
  ("Classic Veg Burger","Main",140,1,0,"🍔","Crispy veg patty"),
  ("Chicken Zinger","Main",190,0,2,"🍔","Spicy fried chicken burger"),
  ("Peri Peri Fries","Starter",120,1,2,"🍟","Fries with peri peri dust"),
  ("Chocolate Shake","Beverage",150,1,0,"🥤","Thick chocolate shake")]),
 ("Green Bowl","Healthy","🥗","Indiranagar",27,35,0,24,[
  ("Greek Salad","Main",240,1,0,"🥗","Feta, olives, cucumber"),
  ("Grilled Chicken Bowl","Main",310,0,1,"🥙","Chicken, brown rice, greens"),
  ("Quinoa Paneer Bowl","Main",280,1,1,"🥗","Protein-rich veg bowl"),
  ("Fresh Lime Soda","Beverage",70,1,0,"🍋","Sweet or salted")]),
]

def init(seed=True):
    c = connect()
    c.executescript(SCHEMA)
    if seed and not c.execute("SELECT 1 FROM restaurants").fetchone():
        _seed(c)
    c.close()

def _seed(c):
    rnd = random.Random(7)
    c.execute("BEGIN")
    for name, cuisine, emoji, area, eta, fee, oh, ch, dishes in RESTAURANTS:
        rid = c.execute("INSERT INTO restaurants(name,cuisine,emoji,area,eta,fee,open_hour,close_hour,rating,rating_count) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (name, cuisine, emoji, area, eta, fee, oh, ch, round(rnd.uniform(3.8, 4.7), 1), rnd.randint(120, 900))).lastrowid
        for d, cat, price, veg, spice, em, desc in dishes:
            c.execute("INSERT INTO items(restaurant_id,name,category,cuisine,price,veg,spice,emoji,description,stock,rating,rating_count) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (rid, d, cat, cuisine, price, veg, spice, em, desc, 100, round(rnd.uniform(3.6, 4.8), 1), rnd.randint(20, 400)))
    # Synthetic past orders, so "people who ordered X also ordered Y" works on day one.
    items = [dict(r) for r in c.execute("SELECT * FROM items")]
    for n in range(40):
        uid = c.execute("INSERT INTO users(name,email,pw,created) VALUES(?,?,?,?)",
            (f"Demo diner {n+1}", f"seed{n}@example.invalid", "x$x", time.time())).lastrowid
        likes = rnd.sample([r[1] for r in RESTAURANTS], 2)
        veg_only = rnd.random() < 0.4
        for _ in range(rnd.randint(2, 6)):
            cui = rnd.choice(likes)
            pool = [i for i in items if i["cuisine"] == cui and (i["veg"] or not veg_only)]
            picks = rnd.sample(pool, min(len(pool), rnd.randint(1, 3)))
            sub = sum(p["price"] for p in picks)
            oid = c.execute("INSERT INTO orders(user_id,restaurant_id,address,subtotal,discount,fee,tax,total,method,pay_status,created) VALUES(?,?,?,?,0,0,0,?,?,?,?)",
                (uid, picks[0]["restaurant_id"], "seed", sub, sub, "upi", "paid", time.time() - rnd.randint(1, 60) * 86400)).lastrowid
            for p in picks:
                c.execute("INSERT INTO order_items VALUES(?,?,?,?,1)", (oid, p["id"], p["name"], p["price"]))
    admin_pw = os.environ.get("ADMIN_PASSWORD") or secrets.token_urlsafe(9)
    c.execute("INSERT INTO users(name,email,pw,is_admin,created) VALUES(?,?,?,1,?)",
              ("Admin", "admin@example.com", hash_pw(admin_pw), time.time()))
    c.execute("COMMIT")
    print(f"\n  Admin login (shown only once): admin@example.com / {admin_pw}\n")
