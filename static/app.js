"use strict";
const view = document.getElementById("view"), top_ = document.getElementById("top");
let user = null, timer = null, coupon = "", orderKey = null;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $ = s => view.querySelector(s);
const go = h => location.hash === h ? render() : (location.hash = h);

function toast(m) {
  const t = document.getElementById("toast"); t.textContent = m; t.style.display = "block";
  clearTimeout(t.t); t.t = setTimeout(() => t.style.display = "none", 3500);
}
async function api(path, body, method) {
  const r = await fetch("/api/" + path, body === undefined ? {} :
    {method: method || "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
  const d = await r.json();
  if (!r.ok) {
    if (r.status === 401 && user) { user = null; go("#login"); }
    const e = new Error(d.error); e.status = r.status; throw e;
  }
  return d;
}
const guard = fn => async (...a) => { try { await fn(...a); } catch (e) { toast(e.message); } };
function on(sel, ev, fn) { view.querySelectorAll(sel).forEach(el => el.addEventListener(ev, guard(e => { e.preventDefault(); return fn(el, e); }))); }
const form = el => Object.fromEntries(new FormData(el));
const field = (name, label, type = "text", extra = "") => `<label>${label}<input name="${name}" type="${type}" ${extra}></label>`;
const dot = v => `<span class="${v ? "veg" : "nonveg"}" title="${v ? "Veg" : "Non-veg"}"></span>`;

async function add(id, qty, replace) {
  try { await api("cart", {item_id: id, qty, replace}); toast(qty ? "Cart updated" : "Removed"); }
  catch (e) {
    if (e.status === 409 && confirm("Your cart has items from another restaurant. Start a new cart?")) return add(id, qty, true);
    if (e.status !== 409) throw e;
  }
}
const dishCard = i => `<div class="card"><div class="art">${i.emoji}</div><div>${dot(i.veg)}<b>${esc(i.name)}</b></div>
  <div class="mute">${esc(i.restaurant || i.description)} · ★ ${i.rating.toFixed(1)}${i.spice > 1 ? " · 🌶️".repeat(1) : ""}</div>
  ${(i.reasons || []).map(r => `<div class="why">${esc(r)}</div>`).join("")}
  <div class="row end"><b>₹${i.price}</b><button data-add="${i.id}" ${!i.available || !i.stock ? "disabled" : ""}>${!i.available || !i.stock ? "Sold out" : "Add"}</button></div></div>`;
const bindAdd = () => on("[data-add]", "click", el => add(+el.dataset.add, 1));

const pages = {
  async login(mode) {
    const s = mode === "signup";
    view.innerHTML = `<div class="card narrow"><h2>${s ? "Create account" : "Sign in"}</h2><form>
      ${s ? field("name", "Name", "text", "required") + field("phone", "Phone (optional)", "tel") : ""}
      ${field("email", "Email", "email", "required")}${field("password", "Password (8+ characters)", "password", "required minlength=8")}
      <p><button>${s ? "Sign up" : "Sign in"}</button></p></form>
      <a href="#login/${s ? "" : "signup"}">${s ? "Already have an account? Sign in" : "New here? Create an account"}</a></div>`;
    on("form", "submit", async f => { user = await api(s ? "signup" : "login", form(f)); go(s ? "#profile" : "#home"); });
  },
  async home() {
    const [recs, rests] = await Promise.all([api("recommendations"), api("restaurants")]);
    view.innerHTML = `<form id="ask" class="inline"><input name="q" placeholder="Ask: spicy veg dinner under 250"><button>Ask</button></form>
      <div id="answer"></div><h2>Recommended for you</h2><div class="grid">${recs.map(dishCard).join("") || "<p>Nothing is open right now.</p>"}</div>
      <h2>Restaurants</h2><div class="inline"><input id="q" placeholder="Search restaurant, cuisine or dish">
      <select id="sort"><option value="rating">Top rated</option><option value="time">Fastest</option><option value="fee">Lowest fee</option></select></div>
      <div class="grid" id="list" style="margin-top:12px"></div>`;
    const draw = list => $("#list").innerHTML = list.map(r => `<a class="card" href="#restaurant/${r.id}" style="text-decoration:none;color:inherit">
      <div class="art">${r.emoji}</div><b>${esc(r.name)} ${r.favourite ? "❤️" : ""}</b><div class="mute">${esc(r.cuisine)} · ${esc(r.area)}</div>
      <div>★ ${r.rating.toFixed(1)} · ${r.eta} min · ₹${r.fee} delivery</div>${r.open ? "" : '<div class="why">Closed now</div>'}</a>`).join("") || "<p>No matches.</p>";
    draw(rests); bindAdd();
    const search = guard(async () => draw(await api(`restaurants?q=${encodeURIComponent($("#q").value)}&sort=${$("#sort").value}`)));
    $("#q").oninput = search; $("#sort").onchange = search;
    on("#ask", "submit", async f => {
      const d = await api("ask?q=" + encodeURIComponent(form(f).q));
      $("#answer").innerHTML = !d.understood.length ? "<p>Try a dish, budget, veg, spicy, dessert or cuisine.</p>" :
        `<p class="mute">Showing: ${esc(d.understood.join(" · "))}</p><div class="grid">${d.items.map(dishCard).join("") || "<p>No dish matches all of that.</p>"}</div>`;
      $("#answer").querySelectorAll("[data-add]").forEach(b => b.onclick = guard(() => add(+b.dataset.add, 1)));
    });
  },
  async restaurant(id) {
    const r = await api("restaurants/" + id);
    const cats = [...new Set(r.items.map(i => i.category))];
    view.innerHTML = `<div class="card row"><div><h2 style="margin:0">${r.emoji} ${esc(r.name)}</h2>
      <div class="mute">${esc(r.cuisine)} · ${esc(r.area)} · ★ ${r.rating.toFixed(1)} (${r.rating_count}) · ${r.eta} min ${r.open ? "" : "· <b>Closed now</b>"}</div></div>
      <button class="ghost" id="fav">♥ Favourite</button></div>
      ${cats.map(c => `<h2>${esc(c)}</h2><div class="grid">${r.items.filter(i => i.category === c).map(dishCard).join("")}</div>`).join("")}
      <h2>Reviews</h2>${r.reviews.map(v => `<div class="card">${"★".repeat(v.stars)} <b>${esc(v.name)}</b><div>${esc(v.comment)}</div></div>`).join("") || '<p class="mute">No written reviews yet.</p>'}`;
    bindAdd();
    on("#fav", "click", async () => toast((await api(`restaurants/${id}/favourite`, {})).favourite ? "Added to favourites" : "Removed from favourites"));
  },
  async cart() {
    const [c, addr] = await Promise.all([api("cart?coupon=" + encodeURIComponent(coupon)), api("addresses")]);
    if (!c.items.length) { view.innerHTML = '<div class="card">Your cart is empty. <a href="#home">Browse food</a></div>'; return; }
    orderKey = orderKey || String(Date.now()) + Math.random().toString(36).slice(2);
    view.innerHTML = `<h2>Cart · ${esc(c.items[0].restaurant)}</h2><div class="card">${c.items.map(i => `<div class="row" style="padding:6px 0"><span>${i.emoji} ${esc(i.name)}</span>
      <span><button class="ghost" data-q="${i.id}:${i.qty - 1}">−</button> ${i.qty} <button class="ghost" data-q="${i.id}:${i.qty + 1}">+</button> <b>₹${i.price * i.qty}</b></span></div>`).join("")}</div>
      <div class="card"><form id="cp" class="inline"><input name="code" placeholder="Coupon code" value="${esc(coupon)}"><button class="ghost">Apply</button></form>
      <div class="mute">${esc(c.note)}<br>${Object.entries(c.coupons).map(([k, v]) => `<b>${k}</b>: ${esc(v)}`).join("<br>")}</div>
      <p>Items ₹${c.subtotal}<br>Discount −₹${c.discount}<br>Delivery ₹${c.fee} <span class="mute">(free above ₹499)</span><br>Tax (5%) ₹${c.tax}<br><b>To pay ₹${c.total}</b></p></div>
      <div class="card"><b>Delivery address</b>${addr.map((a, n) => `<label><input type="radio" name="addr" value="${a.id}" ${n === addr.length - 1 ? "checked" : ""} style="width:auto"> ${esc(a.label)}: ${esc(a.line)}, ${esc(a.city)} ${esc(a.pin)}</label>`).join("")}
      <details ${addr.length ? "" : "open"}><summary>Add address</summary><form id="ad">${field("label", "Label", "text", 'value="Home"')}${field("line", "Street address")}${field("city", "City")}${field("pin", "PIN code")}<p><button class="ghost">Save address</button></p></form></details></div>
      <div class="card"><b>Payment</b> <span class="why">Test mode: no money moves. Don't enter real card details.</span>
      <select id="method"><option value="upi">UPI</option><option value="card">Card</option><option value="wallet">Wallet (₹${user.wallet})</option><option value="cod">Cash on delivery</option></select>
      <form id="pay"></form><p><button id="place">Place order · ₹${c.total}</button></p></div>`;
    const payFields = () => $("#pay").innerHTML = ({upi: field("upi", "UPI ID (test: demo@upi; demo@fail declines)", "text", 'value="demo@upi"'),
      card: field("card", "Test card number", "text", 'value="4111 1111 1111 1111"') + field("expiry", "Expiry MM/YY", "text", 'value="12/30"') + field("cvv", "CVV", "password", 'value="123"')})[$("#method").value] || "";
    payFields(); $("#method").onchange = payFields;
    on("[data-q]", "click", async el => { const [i, q] = el.dataset.q.split(":").map(Number); await add(i, q); render(); });
    on("#cp", "submit", async f => { coupon = form(f).code; render(); });
    on("#ad", "submit", async f => { await api("addresses", form(f)); render(); });
    on("#place", "click", async el => {
      el.disabled = true;
      try {
        const o = await api("orders", {idem: orderKey, coupon, method: $("#method").value, payment: form($("#pay")),
          address_id: +($("[name=addr]:checked")?.value || 0)});
        orderKey = null; coupon = ""; user = await api("me"); go("#order/" + o.id);
      } finally { el.disabled = false; }
    });
  },
  async order(id) {
    const o = await api("orders/" + id);
    if (location.hash !== "#order/" + id) return;
    const typing = view.querySelector("#rv") && o.stage === 4;  // don't wipe a half-written review
    if (!typing) {
      view.innerHTML = `<h2>Order #${o.id} · ${esc(o.restaurant)}</h2><div class="card"><b>${esc(o.status)}</b> ${o.eta_min ? `· about ${o.eta_min} min` : ""}
        ${o.status === "Cancelled" ? "" : `<div class="road"><span style="left:0">🏪</span><span style="right:0">🏠</span><span class="r" style="left:${[6, 6, 6, 50, 88][o.stage]}%">🛵</span></div>
        <ul class="steps">${o.stages.map((s, n) => `<li class="${n <= o.stage ? "done" : ""}">${s}</li>`).join("")}</ul>`}
        ${o.rider ? `<div class="mute">Rider: ${esc(o.rider)}</div>` : ""}${o.can_cancel ? '<button class="ghost" id="cancel">Cancel order</button>' : ""}</div>
        <div class="card">${o.items.map(i => `${i.qty} × ${esc(i.name)} — ₹${i.price * i.qty}`).join("<br>")}
        <p><b>Total ₹${o.total}</b> · ${esc(o.method.toUpperCase())} · ${esc(o.pay_status)}<br><span class="mute">${esc(o.pay_ref)} · ${esc(o.address)}</span></p></div>
        ${o.status === "Delivered" && !o.reviewed ? `<div class="card"><b>Rate your order</b><form id="rv"><label>Stars<select name="stars">${[5, 4, 3, 2, 1].map(n => `<option>${n}</option>`).join("")}</select></label>
        <label>Comment<textarea name="comment" maxlength="500"></textarea></label><p><button>Submit</button></p></form></div>` : ""}`;
      on("#cancel", "click", async () => { await api(`orders/${id}/cancel`, {}); user = await api("me"); render(); });
      on("#rv", "submit", async f => { const d = form(f); await api(`orders/${id}/review`, {stars: +d.stars, comment: d.comment}); toast("Thanks for rating"); f.remove(); render(); });
    }
    clearTimeout(timer);
    if (!["Delivered", "Cancelled"].includes(o.status)) timer = setTimeout(guard(() => pages.order(id)), 3000);
  },
  async orders() {
    const list = await api("orders");
    view.innerHTML = "<h2>Your orders</h2>" + (list.map(o => `<div class="card row"><div><b>#${o.id} ${esc(o.restaurant)}</b><div class="mute">${new Date(o.created * 1000).toLocaleString()} · ₹${o.total} · ${esc(o.status)}</div>
      <div class="mute">${o.items.map(i => esc(i.name)).join(", ")}</div></div><div><a href="#order/${o.id}">${o.status === "Delivered" || o.status === "Cancelled" ? "Details" : "Track"}</a> <button class="ghost" data-re="${o.id}">Reorder</button></div></div>`).join("") || "<p>No orders yet.</p>");
    on("[data-re]", "click", async el => { const d = await api(`orders/${el.dataset.re}/reorder`, {}); if (d.skipped.length) toast("Unavailable: " + d.skipped.join(", ")); go("#cart"); });
  },
  async profile() {
    const p = user.prefs, cs = ["North Indian", "South Indian", "Biryani", "Italian", "Chinese", "American", "Healthy"];
    view.innerHTML = `<div class="card narrow"><h2>Your taste</h2><p class="mute">${esc(user.name)} · ${esc(user.email)} · Wallet ₹${user.wallet}</p><form>
      <label><input type="checkbox" name="veg" ${p.veg ? "checked" : ""}> Vegetarian only</label><label>Favourite cuisines</label>
      ${cs.map(c => `<label style="display:inline-block;margin-right:10px"><input type="checkbox" name="c" value="${c}" ${p.cuisines?.includes(c) ? "checked" : ""}> ${c}</label>`).join("")}
      <label>Spice level<select name="spice">${["None", "Mild", "Medium", "Hot"].map((s, n) => `<option value="${n}" ${(p.spice ?? 1) === n ? "selected" : ""}>${s}</option>`).join("")}</select></label>
      ${field("budget", "Budget per dish (₹)", "number", `value="${p.budget || 300}" min=50 max=5000`)}<p><button>Save</button> <button type="button" class="ghost" id="out">Sign out</button></p></form></div>`;
    on("form", "submit", async f => { const d = new FormData(f); user.prefs = await api("prefs", {veg: d.has("veg"), cuisines: d.getAll("c"), spice: +d.get("spice"), budget: +d.get("budget")}, "PUT"); toast("Saved"); go("#home"); });
    on("#out", "click", async () => { await api("logout", {}); user = null; coupon = ""; go("#login"); });
  },
  async admin() {
    const d = await api("admin/overview");
    view.innerHTML = `<h2>Live orders</h2><div class="card">${d.orders.map(o => `<div class="row"><span>#${o.id} ${esc(o.restaurant)} · ₹${o.total} · ${esc(o.status)}</span>
      ${["Delivered", "Cancelled"].includes(o.status) ? "" : `<button class="ghost" data-adv="${o.id}">Next stage</button>`}</div>`).join("") || "No orders yet."}</div>
      <h2>Restaurants</h2><div class="card">${d.restaurants.map(r => `<label><input type="checkbox" data-r="${r.id}" ${r.is_open ? "checked" : ""}> ${esc(r.name)} is accepting orders</label>`).join("")}</div>
      <h2>Menu availability</h2><div class="card"><table><tr><th>Dish</th><th>Price</th><th>Stock</th><th>On</th><th></th></tr>${d.items.map(i => `<tr data-i="${i.id}"><td>${esc(i.name)}<div class="mute">${esc(i.restaurant)}</div></td>
      <td><input type="number" class="p" value="${i.price}"></td><td><input type="number" class="s" value="${i.stock}"></td><td><input type="checkbox" class="a" ${i.available ? "checked" : ""}></td><td><button class="ghost save">Save</button></td></tr>`).join("")}</table></div>`;
    on("[data-adv]", "click", async el => { await api(`admin/orders/${el.dataset.adv}/advance`, {}); render(); });
    view.querySelectorAll("[data-r]").forEach(el => el.onchange = guard(() => api("admin/restaurants/" + el.dataset.r, {is_open: el.checked})));
    on(".save", "click", async el => { const t = el.closest("tr"); await api("admin/items/" + t.dataset.i, {price: +t.querySelector(".p").value, stock: +t.querySelector(".s").value, available: t.querySelector(".a").checked}); toast("Saved"); });
  }
};

async function render() {
  clearTimeout(timer);
  let [page, arg] = location.hash.slice(1).split("/");
  if (!user) { try { user = await api("me"); } catch { page = "login"; } }
  if (!pages[page]) page = user ? "home" : "login";
  top_.innerHTML = `<b>🛒 CraveCart</b>` + (user ? [["home", "Home"], ["cart", "Cart"], ["orders", "Orders"], ["profile", "Profile"], ...(user.is_admin ? [["admin", "Admin"]] : [])]
    .map(([h, t]) => `<a href="#${h}" class="${h === page ? "on" : ""}">${t}</a>`).join("") : "");
  view.innerHTML = "";
  await guard(() => pages[page](arg))();
}
addEventListener("hashchange", render);
render();
