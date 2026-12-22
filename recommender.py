"""Hybrid food recommender. Pure Python, explainable, no external service.

score = stated preferences + purchase history + similar diners + quality + time of day
Diet (vegetarian) is a hard filter, never just a weight.
"""
import json, math, re, time
from collections import defaultdict

WEIGHTS = dict(cuisine_pref=2.0, spice=1.0, budget=1.0, hist_cuisine=2.5, hist_item=1.5,
               hist_category=0.8, similar=2.5, quality=1.5, time=0.8, own_rating=2.0)
SLOTS = [(5, 11, "breakfast", {"Breakfast", "Beverage"}), (11, 16, "lunch", {"Main"}),
         (16, 19, "snack time", {"Starter", "Beverage"}), (19, 24, "dinner", {"Main", "Bread", "Starter", "Dessert"}),
         (0, 5, "late night", {"Main", "Starter"})]

def _history(c, uid):
    """Items the user bought, weighted so recent orders count more (30-day half-life)."""
    rows = c.execute("""SELECT oi.item_id, oi.qty, o.created, i.cuisine, i.category FROM orders o
        JOIN order_items oi ON oi.order_id=o.id JOIN items i ON i.id=oi.item_id
        WHERE o.user_id=? AND o.cancelled=0""", (uid,)).fetchall()
    item, cuisine, category = defaultdict(float), defaultdict(float), defaultdict(float)
    for r in rows:
        w = r["qty"] * 0.5 ** ((time.time() - r["created"]) / (30 * 86400))
        item[r["item_id"]] += w; cuisine[r["cuisine"]] += w; category[r["category"]] += w
    norm = lambda d: {k: v / max(d.values()) for k, v in d.items()} if d else {}
    return norm(item), norm(cuisine), norm(category)

def _similar(c, uid, mine):
    """Item-item collaborative filtering: cosine similarity over who bought what."""
    buyers = defaultdict(set)
    for r in c.execute("""SELECT o.user_id u, oi.item_id i FROM orders o JOIN order_items oi ON oi.order_id=o.id
                          WHERE o.cancelled=0 AND o.user_id<>?""", (uid,)):
        buyers[r["i"]].add(r["u"])
    scores, because = {}, {}
    for cand, users in buyers.items():
        for owned, weight in mine.items():
            if cand == owned or not buyers.get(owned):
                continue
            sim = len(users & buyers[owned]) / math.sqrt(len(users) * len(buyers[owned])) * weight
            if sim > scores.get(cand, 0):
                scores[cand], because[cand] = sim, owned
    top = max(scores.values(), default=0)
    return ({k: v / top for k, v in scores.items()} if top else {}), because

def recommend(c, user, hour, limit=8):
    prefs = json.loads(user["prefs"] or "{}")
    h_item, h_cui, h_cat = _history(c, user["id"])
    sim, because = _similar(c, user["id"], h_item)
    rated = {r["item_id"]: r["stars"] for r in c.execute("SELECT * FROM item_ratings WHERE user_id=?", (user["id"],))}
    names = {r["id"]: r["name"] for r in c.execute("SELECT id,name FROM items")}
    slot, slot_cats = next((n, s) for a, b, n, s in SLOTS if a <= hour < b)
    out = []
    for i in c.execute("""SELECT i.*, r.name restaurant, r.eta, r.is_open, r.open_hour, r.close_hour FROM items i
                          JOIN restaurants r ON r.id=i.restaurant_id"""):
        if not (i["available"] and i["stock"] > 0 and i["is_open"] and i["open_hour"] <= hour < i["close_hour"]):
            continue
        if prefs.get("veg") and not i["veg"]:
            continue
        if rated.get(i["id"], 5) <= 2:
            continue
        parts = {}  # signal -> (points, reason)
        def add(key, value, reason):
            if value:
                parts[key] = (WEIGHTS[key] * value, reason)
        if i["cuisine"] in prefs.get("cuisines", []):
            add("cuisine_pref", 1, f"You like {i['cuisine']} food")
        if prefs.get("spice") is not None:
            add("spice", max(0, 1 - abs(i["spice"] - prefs["spice"]) / 2), "Matches your spice level")
        if prefs.get("budget"):
            over = i["price"] - prefs["budget"]
            add("budget", 1 if over <= 0 else -min(1, over / prefs["budget"]), "Within your budget")
        add("hist_item", h_item.get(i["id"], 0), "You've ordered this before")
        add("hist_cuisine", h_cui.get(i["cuisine"], 0), f"Based on your {i['cuisine']} orders")
        add("hist_category", h_cat.get(i["category"], 0), f"You often order {i['category'].lower()} dishes")
        if i["id"] in sim:
            add("similar", sim[i["id"]], f"People who order {names[because[i['id']]]} also order this")
        add("quality", (i["rating"] - 3.5) / 1.5, f"Highly rated ({i['rating']:.1f}★)")
        if i["category"] in slot_cats:
            add("time", 1, f"Good for {slot}")
        if i["id"] in rated:
            add("own_rating", (rated[i["id"]] - 3) / 2, "You rated this highly")
        score = sum(p for p, _ in parts.values())
        reasons = [r for p, r in sorted(parts.values(), reverse=True) if p > 0][:2]
        out.append({**dict(i), "score": round(score, 3), "reasons": reasons})
    out.sort(key=lambda x: -x["score"])
    picked, per_rest = [], defaultdict(int)  # diversity: at most 2 dishes per restaurant
    for x in out:
        if per_rest[x["restaurant_id"]] < 2:
            picked.append(x); per_rest[x["restaurant_id"]] += 1
        if len(picked) == limit:
            break
    return picked

def ask(c, user, text, hour):
    """Plain-language search, e.g. 'spicy veg dinner under 250'. Rule-based parsing."""
    t = text.lower()[:200]
    ranked = recommend(c, user, hour, limit=1000)
    # recommend() caps dishes per restaurant; search the whole catalogue instead
    seen = {x["id"]: x for x in ranked}
    rows = c.execute("""SELECT i.*, r.name restaurant, r.eta FROM items i JOIN restaurants r ON r.id=i.restaurant_id
                        WHERE i.available=1 AND i.stock>0 AND r.is_open=1 AND r.open_hour<=? AND r.close_hour>?""", (hour, hour))
    pool = [seen.get(r["id"]) or {**dict(r), "score": 0, "reasons": []} for r in rows]
    used = []
    def keep(fn, label):
        nonlocal pool
        pool = [x for x in pool if fn(x)]; used.append(label)
    m = re.search(r"(?:under|below|less than|within)\s*(?:rs\.?|₹)?\s*(\d+)", t)
    if m: keep(lambda x: x["price"] <= int(m[1]), f"under ₹{m[1]}")
    if re.search(r"non[- ]?veg|chicken|mutton", t):
        if not json.loads(user["prefs"] or "{}").get("veg"): keep(lambda x: not x["veg"], "non-veg")
    elif re.search(r"\bveg(etarian)?\b", t): keep(lambda x: x["veg"], "veg")
    if json.loads(user["prefs"] or "{}").get("veg"): keep(lambda x: x["veg"], "vegetarian (your setting)")
    if re.search(r"not spicy|mild|less spic", t): keep(lambda x: x["spice"] <= 1, "mild")
    elif "spicy" in t: keep(lambda x: x["spice"] >= 2, "spicy")
    if re.search(r"sweet|dessert", t): keep(lambda x: x["category"] == "Dessert", "dessert")
    if re.search(r"drink|beverage|coffee|shake", t): keep(lambda x: x["category"] == "Beverage", "drinks")
    if re.search(r"healthy|light|diet", t): keep(lambda x: x["cuisine"] == "Healthy", "healthy")
    if re.search(r"breakfast", t): keep(lambda x: x["category"] in ("Breakfast", "Beverage"), "breakfast")
    if re.search(r"fast|quick|hurry", t): keep(lambda x: x["eta"] <= 28, "quick delivery")
    words = [w for w in ("biryani","pizza","dosa","burger","noodle","paneer","chicken","mutton","momo","salad","pasta","naan","idli","rice","fries","coffee","shake") if w in t]
    if words: keep(lambda x: any(w in x["name"].lower() for w in words), ", ".join(words))
    for cui in ("north indian","south indian","italian","chinese","american"):
        if cui in t: keep(lambda x, cui=cui: x["cuisine"].lower() == cui, cui)
    if not used:
        return {"understood": [], "items": []}
    pool.sort(key=lambda x: (-x["score"], -x["rating"]))
    return {"understood": used, "items": pool[:8]}
