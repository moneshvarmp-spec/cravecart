# CraveCart: food delivery app with personalised recommendations

## Run it
Needs Python 3.9 or newer. Nothing to install.

    python app.py            (on macOS/Linux: python3 app.py)

Open http://localhost:8000. The first run creates `food.db` and prints an admin password once.
Choose your own with the `ADMIN_PASSWORD` environment variable before the first run.
`DEMO_SPEED=10` makes order tracking run 10x faster. Delete `food.db` to reset.

Tests: `python -m unittest -v`

## Features
- Sign up, sign in, sign out; taste profile (veg only, cuisines, spice, budget)
- Restaurant list with search and sort, menus, favourites, stock and open/closed status
- Cart, coupons (WELCOME50, SAVE10), delivery fee, tax, saved addresses
- UPI, card, wallet and cash on delivery (all simulated); new accounts get ₹100 wallet credit
- Order tracking, cancel with wallet refund, order history, reorder, ratings and reviews
- Admin panel: move orders forward, open/close restaurants, edit price, stock and availability

## Test payments
| Method | Succeeds | Declines |
|---|---|---|
| UPI | demo@upi | demo@fail |
| Card | 4111 1111 1111 1111, any future expiry, any 3-digit CVV | any other number |

## How recommendations work (`recommender.py`)
Each available dish gets a score from: stated preferences, your order history (recent orders count more),
what similar diners ordered (item-to-item collaborative filtering), dish rating, your own ratings and time of day.
Vegetarian is a strict filter. Each card shows why it was suggested. At most two dishes per restaurant.
The "Ask" box reads phrases such as "spicy veg under 250" with fixed rules; it is not a language model.
The 40 "demo diners" and all restaurants, prices and ratings are made-up sample data.
The weights in `WEIGHTS` are hand-set starting points, not trained.

## Before real customers use it
1. **Payments:** replace `charge()` in `app.py` with a gateway such as Razorpay or Stripe, using their hosted
   checkout so card numbers never reach your server, and confirm payments by webhook.
2. **Hosting:** use a production web framework and server behind HTTPS, add the `Secure` cookie flag,
   and move from SQLite to PostgreSQL.
3. **Accounts:** email/phone verification (OTP), password reset, rate limiting that survives restarts.
4. **Delivery:** separate rider and restaurant-owner logins, live GPS and maps (tracking is time-based now).
5. **Legal:** privacy policy, terms, refunds, food business licensing and tax rules where you operate.
