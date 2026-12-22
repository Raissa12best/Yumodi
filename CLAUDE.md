# Yumodi: notes for Claude Code

Yumodi helps people in Rwanda decide what to cook. A person takes a photo of their food or asks in English,
Kinyarwanda or French, and gets meals, a week plan, a shopping list and real market prices. Six small models that
the team trained themselves do the work. It is a university e-commerce project (credits, bundles, a weekly pass)
built for a live, offline demo on a Windows laptop. `README.md` is the demo script and is written for the presenters.

## Architecture (one server, three pages)

Everything is served by **one FastAPI process** on one origin (default http://127.0.0.1:8000):

| URL | File | What it is |
|---|---|---|
| `/` | `api/static/landing.html` | Marketing landing page. Plain HTML/CSS/JS, no build. Live demos call `/catalog`, `/prices`, `/ai/report`, `/try/match`, `/snap` (no login). Links go to `/app`, `/app#wallet`, `/app#recipe/<id>`. |
| `/app` | `api/static/app.html` + `app.js` + `market.js` + `shop.js` | The "phone app": a single-page app in a phone-shaped frame. Hash routing (`#home`, `#explore`, `#recipe/<id>`, `#login?next=…`). `market.js` (loaded after `app.js`) adds the marketplace, seller, cook and feedback screens to `SCREENS` (`#market`, `#price/<food>`, `#basket`, `#checkout`, `#orders`, `#order/<ref>`, `#seller/<tab>`, `#kitchen`, `#write/<id>`, `#post/<id>`, `#feedback`). `shop.js` (loaded last) adds the product shop (`#goods?c=&q=&s=&lo=&hi=&sort=`; `#shop` is the older weekly shopping list, `#product/<id>`, `#stores`, `#store/<id>`, `#pay/<ref>` the test-mode payment screen, `#item/<id|new>` the seller's product editor, `#seller/products`) and the demonstration-mode strip. Installable PWA: `/manifest.webmanifest`, `/sw.js`. |
| `/admin` | `api/static/admin.html` | Admin dashboard. The HTML is public; all its data comes from `/admin/*`, which checks the role on every request. Activity is the first page; the other sections are hash views (`#market`, `#shop`, `#sellers`, `#prices`, `#orders`, `#complaints`, `#content`, `#reports`, `#settings`, `#audit`). |
| `/docs` | FastAPI | Generated API docs. |

Because the pages and the API share one origin, there is no cross-domain session work: the app stores the JWT in
`localStorage` (key `yt`) and sends `Authorization: Bearer <token>`. The admin page reuses the same token. The only
redirect parameter (`#login?next=`) is restricted to `/admin…` in `app.js`.

**`app/` is not part of the product.** It is an untouched Expo starter (`App.tsx` says "Open up App.tsx…"). Its
`package.json` `main` is `expo-router/entry` but there is no `src/app/`, so `npm start` there will not show anything
useful. `app/AGENTS.md` describes that Expo scaffold, not Yumodi. Do not build features there unless asked to start
a native app; the real app is `api/static/app.js`.

## Technology

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2 (ORM, typed `Mapped[]`), Pydantic, PyJWT (HS256), fpdf2 (PDF
  reports), uvicorn. Requirements: `api/requirements.txt` (versions are **not** pinned).
- **AI at runtime:** numpy + onnxruntime + Pillow only. `api/yumodi/ai.py` loads every model and data file once at
  import. Models in `api/models/` (`vision_backbone.onnx` + small `.npz` heads, `prices.joblib`).
- **Training (offline only):** `ai/` with pandas, scikit-learn, scipy (`ai/requirements.txt`). Raw data goes in
  `ai/data/raw/` (gitignored). Test results are written to `api/reports/*.json` and shown on the landing page.
- **Database:** SQLite by default (`api/yumodi.db`, WAL mode, foreign keys on). PostgreSQL works by changing only
  `DATABASE_URL` (`psycopg` is in the requirements), but it has not been tested here.
- **Frontend:** hand-written HTML, CSS (`api/static/style.css`, tokens on `:root`, `data-theme` light/dark) and
  vanilla JS. No bundler, no npm, no framework. Font is self-hosted (`static/font.woff2`), so the demo works offline.
- **Tests:** pytest (+ httpx TestClient, pypdf), and a Node 22+ script that drives headless Edge/Chrome over the
  DevTools protocol (`api/tests/browser/navigation.mjs`).
- **No** CI pipeline, Dockerfile or hosting config exists. `.github/modernize/` is local VS Code tooling, ignored by Git.

## Project structure

```
run-demo.bat          starts the server (port 8000 or the next free one) and opens the browser
run-market-demo.bat   the same on api/demo-market.db, filled by yumodi.demo (all marked Demo); see DEMO.md
api/yumodi/
  main.py             app, rate limits (in memory, per IP), security headers, routes for the three pages
  config.py           all settings from the environment; credits, unlock cost and bundles
  db.py               tables + upgrade(): create_all plus the ADDED columns (the only "migration" system)
  account.py          phone-code login (per-phone limits), JWT, profile, pantry, marks (save/follow/stars), unlock, payments
  sms.py              how login codes are delivered: on screen (dev/demo) or an SMS company (InTouchSMS adapter, off)
  food.py             catalogue, suggestions, photo, chat, week plan (breakfast, lunch, dinner x 7 days), shopping list,
                      reminders (/news)
  meals.py            meal slots (data/meals.json), costing a recipe against prices and the pantry, plan_day()
  prices.py           the price book: which price each food is costed at (newest, any kind, with label, source,
                      date); units to grams; the published reference prices (data/reference_prices.json)
  ai.py               loads data/models; recommend(), plan_week(), understand(), see(), recipe_cost()
  activity.py         the events log (record()), filters (date_range), Rwanda-time helpers
  reports.py          admin summary/activity/CSV/PDF and the person's own activity + search/sort, CSV, PDF, report history
  exports.py          the admin Reports page: orders, payments & revenue, customers, sellers, stock, recipes, AI chat,
                      account & security. Each report is declared once; page, summary, PDF and CSV come from matching()
  market.py           markets, sellers, listings + price history, basket quote, orders (food and product lines), stock
                      taken/given back (take_stock, give_back), delivery steps, simulated payments, invoice/receipt
  shop.py             product catalogue: CATEGORIES, products with variants and stock, storefronts, product quote,
                      the seller's products and stock
  community.py        cook role, cooks' posts, reviews, feedback/complaints
  manage.py           admin: marketplace summary, shop overview (/admin/shop), seller checks, markets, reference prices
                      (+CSV), price history (/admin/observations, WFP import), orders, complaints, recipe moderation,
                      settings (signatories), audit log, report history, Marketplace PDF
  demo.py             fills a SEPARATE demo database (SQLite, name must contain "demo", never api/yumodi.db) with
                      data marked Demo, incl. the shop catalogue; --reset deletes that file and fills it again
  pdf.py              PDF layout only (letterhead with the Yumodi logo on the left, signatures, reports, invoices/receipts)
  grant.py            CLI: make or remove admins
api/data/             recipes, foods (EN/RW/FR names, flags), prices (WFP), cooks, photos licences, fonts
api/models/ reports/  trained models and their test results
api/static/           landing.html, app.html, app.js, market.js, shop.js, admin.html, style.css, sw.js, manifest.webmanifest,
                      offline.html, icons/ (PWA, made from icon.svg), logos/ (optional yumodi.png), photos/
api/tests/            conftest.py (temp DB + logged-in user fixture), safe_db.py (which database tests may use),
                      test_api.py, test_reports.py, test_pdf.py, test_production.py, test_db_safety.py,
                      test_market.py, test_shop.py, test_otp.py, test_words.py, test_exports.py, browser/navigation.mjs,
                      browser/journeys.mjs, browser/market.mjs, browser/shop.mjs, browser/reports.mjs
ai/                   training scripts (download, build_catalog, foods, train_*, make_pictures)
app/                  unused Expo starter (see above)
```

## Running it (Windows, from the repo root)

Set up once (Python 3.12):

```
py -3.12 -m venv ai\.venv
ai\.venv\Scripts\python -m pip install -r api\requirements.txt
ai\.venv\Scripts\python -m pip install pytest httpx pypdf      # for the tests
```

Start: double-click `run-demo.bat`, or by hand from `api\`:

```
..\ai\.venv\Scripts\python -m uvicorn yumodi.main:app --host 127.0.0.1 --port 8000
```

The landing page, app and admin all come from this one command. There is no build step.

Make an admin (the person must have logged in once), from `api\`:
`..\ai\.venv\Scripts\python -m yumodi.grant 0781234567` (`--remove`, `--list`).

### Environment variables (`api/yumodi/config.py`)

| Variable | Default | Notes |
|---|---|---|
| `YUMODI_ENV` | `dev` | `dev` = test mode: login codes are **returned in the API response** and payments are approved by a test button. Any other value refuses to start without the two below, and turns SMS login and payments off (503) until real providers are plugged in. |
| `DATABASE_URL` | `sqlite:///api/yumodi.db` | Use a throwaway file for any test server. |
| `YUMODI_SECRET` | a public dev string | Signs JWTs and hashes login codes. Outside `dev`: at least 32 characters. |
| `YUMODI_ORIGINS` | `*` | CORS origins, comma-separated. Outside `dev`: named sites only, no `*` anywhere in the list. |
| `YUMODI_OTP` | `screen` in dev, `sms` otherwise | `screen`: the code is shown in the app, no SMS (only allowed with `YUMODI_ENV=dev`). `sms`: sent by the company below. A database whose file name contains `demo` must use `screen` (the server refuses to start otherwise): demo numbers may belong to real people. |
| `YUMODI_SMS_PROVIDER` | empty | The SMS company for `sms` mode. Only `intouch` exists. Empty or unknown: code requests answer 503. |
| `YUMODI_INTOUCH_USERNAME`, `YUMODI_INTOUCH_PASSWORD`, `YUMODI_INTOUCH_SENDER` | empty | InTouchSMS account login and its approved sender name (max 11 characters). All three needed; missing ones are named (never shown) in admin > Settings. **Every message sent is a paid SMS.** |

There is no `.env` loader; set variables in the shell. `.env` is gitignored anyway.

## Testing and verification (do this before calling work done)

From `api\`:

```
..\ai\.venv\Scripts\python -m pytest -q
```

Expected at the time of writing (2026-12-22, after the filtered reports work): **365 passed, 1 skipped** (the skip
needs scikit-learn from `ai/requirements.txt`).
`conftest.py` sets `DATABASE_URL` to a new temporary SQLite file and clears the rate limits, so the tests never touch
`api/yumodi.db`. A `DATABASE_URL` already set in the shell is ignored.

PostgreSQL (optional, never against a real database): create an **empty** database whose name contains the word
`test`, set only `YUMODI_TEST_DATABASE_URL`, and run pytest as above. `tests/safe_db.py` stops the run (no fallback)
if the address is SQLite, the name has no `test` (`yumodi_test` is fine, `contest` is not), or it is the same database
as `DATABASE_URL`. The tests leave rows behind, so drop and re-create the database before each run.

```
"C:\Program Files\PostgreSQL\19\bin\createdb" -h 127.0.0.1 -p 5433 -U postgres yumodi_test
set YUMODI_TEST_DATABASE_URL=postgresql+psycopg://postgres:<password>@127.0.0.1:5433/yumodi_test
..\ai\.venv\Scripts\python -m pytest -q
"C:\Program Files\PostgreSQL\19\bin\dropdb" -h 127.0.0.1 -p 5433 -U postgres yumodi_test
```

Lint (there is no project ruff config; this is the check that matters):

```
..\ai\.venv\Scripts\python -m ruff check yumodi tests --select E9,F
```

A plain `ruff check` reports ~216 style hits from the global config on this machine (2026-12-21); 185 are B008 on
FastAPI `Depends(...)`, which is how FastAPI works. Do not "fix" those.

Browser navigation suite (any change to `app.js`, `admin.html` or routing). Start a **second** server on a throwaway
database, in `api\`:

```
set DATABASE_URL=sqlite:///%TEMP%\nav-test.db
set YUMODI_ENV=dev
..\ai\.venv\Scripts\python -m uvicorn yumodi.main:app --port 8002
```

then in another window in `api\`:

```
node tests\browser\navigation.mjs "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" http://127.0.0.1:8002
```

Expected: every line `PASS`, ending `ALL PASSED`. It uses 4 login codes and the server allows 5 per minute per IP,
so wait a minute between runs (or before other scripts that log in against the same server).

Whole user journeys (visitor, new person through every screen, a test admin, three languages, themes, phone/tablet/
desktop sizes, accessibility, no network): `tests\browser\journeys.mjs`, against the same kind of throwaway server.
It makes its own admin with `grant.py`, so it must be told the server's database and refuses the demo one:

```
set JOURNEY_DB=sqlite:///%TEMP%\nav-test.db
node tests\browser\journeys.mjs "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" http://127.0.0.1:8002
```

It asks for about 8 login codes and waits for the limits itself (the 5-a-minute limit per computer and the 60 seconds
between codes for one number), so it takes several minutes. Expected: no `FAIL` lines.

Filtered reports (My activity and admin Reports, phone and desktop, light and dark: filters applied, combined, kept in
the address and cleared; the CSV holds exactly the counted records; Back), same server and `JOURNEY_DB`:
`node tests\browser\reports.mjs "<edge.exe>" http://127.0.0.1:8002`. It uses 2 login codes. Expected: `ALL PASSED`.
It reads each export at the link the page clicks, because Chrome blocks a site's later downloads ("multiple files").

The marketplace path (buyer, seller, admin; page checks at 360/390/768/1280; PWA files), same server and `JOURNEY_DB`:
`node tests\browser\market.mjs "<edge.exe>" http://127.0.0.1:8002`. It uses 3 login codes. Expected: `ALL PASSED`.

The shop showcase on the **demo** database (buyer browses, picks a pot size and a food from another seller, checks
out, simulated payment fails then succeeds, kitchen seller confirms and sends it with a rider, buyer confirms delivery,
seller and admin see it; stock/repeat/hidden-stall refusals; phone and desktop page checks). Its own server, on a
scratch demo file, never `api/demo-market.db` you want to keep (the run adds orders and changes stock). In `api\`:

```
set DATABASE_URL=sqlite:///%TEMP%\shop-demo.db
set YUMODI_ENV=dev
..\ai\.venv\Scripts\python -m yumodi.demo --reset
..\ai\.venv\Scripts\python -m uvicorn yumodi.main:app --port 8003
node tests\browser\shop.mjs "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" http://127.0.0.1:8003
```

It uses 4 login codes (the demo numbers) and changes the demo data (orders, stock). The same number gets at most 3
codes in 15 minutes (counted in the database), so a fourth run within 15 minutes is refused at login: stop the
server, `--reset` the scratch file (or use a new file name) and start it again. Expected: `ALL PASSED` (93 checks on
2026-12-22).

For UI changes also open `/`, `/app` and `/admin` in a browser, in light and dark, at phone width and desktop width.

## Development conventions

- **Plain words everywhere**: comments, docstrings, error messages and UI text use simple English ("Please log in.",
  "Not enough credits."). Error messages are shown to people as they are. Keep that tone.
- Python: short modules, compact one-line expressions, 120-column lines, type hints, docstrings that explain *why*.
  Routers per area (`APIRouter(tags=[...])`), dependencies `current` (logged-in user) and `admin` (role check).
  Validation lives in Pydantic models (`Field(max_length=…, pattern=…, ge=…, le=…)`) and the `ai.FOODS` /
  `ai.RECIPES` / `ai.MOODS` / `ai.AVOID` sets; unknown ids get 404 or 422.
- Errors: `HTTPException(status, "Plain sentence.")`. 401 login, 402 credits, 403 admin, 404 unknown or not yours,
  413 too big, 422 bad input, 429 too many tries, 503 provider not connected.
- Money and credits change in **one atomic UPDATE with a condition** (`credits >= cost`, `status == "waiting"`) so
  double taps cannot spend or pay twice. Follow that pattern for anything similar.
- Activity tracking: call `activity.record(...)` **after** the action is committed, with a `key=` when a retry must not
  count twice. Never store chat text (only language and topic).
- Times are stored in UTC (`db.now()`, naive). Show and compute "today" in Rwanda time with `activity.today()` /
  `activity.KIGALI`, not `date.today()`.
- Frontend: always pass server or user text through `esc()` before putting it in `innerHTML`. Translations live in
  `WORDS` (used through `t("English text")`) and, for chat replies, `SAY` in `app.js` (en/rw/fr). Touch targets are at least 44px (the browser suite checks this).
- Public, cacheable data (`/catalog`, `/prices`, `/ai/report`) is built once at start-up; reports about people send
  `Cache-Control: no-store`.
- Tests are named as sentences about behaviour (`test_cannot_confirm_another_persons_payment`). Add one with each fix.

## Rules: do not change casually

- **Business rules:** `WELCOME_CREDITS`, `UNLOCK_COST`, `BUNDLES`, the allergy rule `ai.blocked()` (a rule, on purpose,
  not a model), the recommendation weights, and "test-mode payments are never revenue".
- **Honesty of data:** the README's promises to the lecturer. No invented users, ratings, reviews, cooks or prices.
  Sample data exists only in a separate demo database made by `yumodi.demo` (it refuses `api/yumodi.db`), and every
  sample row has `demo=True` and is shown as "Demo". Never seed `api/yumodi.db`. The five real cooks are never accounts.
- **Roles:** `users.role` is `user`, `cook` (self-chosen in Me), `seller` (after registering; the stall stays
  `pending` and hidden until an admin verifies it) or `admin` (grant.py only). Seller routes depend on `stall`
  (the stall of the token's account); order routes use `market.find()` (buyer, that order's seller, or admin, else 404).
  A pending or suspended stall cannot confirm a new order or see who placed it (`not_active`, `may_contact`), but can
  decline it and finish orders already under way (`UNDER_WAY`). `users.status` is `active` or `suspended`: an admin
  suspends with a reason (`POST /admin/customers/{id}`, audited; admins only via grant.py), and `current` and `/login`
  then answer 403. That route, `GET /admin/customers` and `GET /admin/payments` have no admin screen yet.
- **Suspending a stall vs an account** (two separate switches; neither changes the other's stored value):

  | | Stall suspended (`POST /admin/sellers/{id}`, Sellers page) | Account suspended (`POST /admin/customers/{id}`, API only) |
  |---|---|---|
  | Login | Works; the person can still shop as a buyer | Refused (403); every request with an old token is 403 |
  | Shown to buyers, new orders | Hidden; new orders refused | Hidden and refused too (`market.open_to_buyers`); the stall's own status is kept |
  | New orders already placed | Can decline or cancel only; buyer details hidden | Cannot see them; the buyer can cancel; an admin can cancel |
  | Orders under way | Can finish them, sees the buyer's number | Stuck for the seller; an admin cancels them (below) |
  | Invoices and receipts | Refused (403) on the PDF routes; buyer and admins still get them | Refused (no login) |
  | Reason | Optional (audited if given) | Required, audited |

  Reactivating an account reopens the stall only if the stall itself is still `verified`. Stuck orders
  (`market.stuck`: open, and the stall is gone or its owner's account is suspended) can be cancelled by an admin with
  `POST /admin/orders/{ref}/cancel` (reason required; the admin Orders panel has a button). A paid one also needs
  `refunded: true`, the admin confirming the money went back outside Yumodi: it becomes `refunded`, never a payment.
  The step (by `admin`, with the reason) is added to the order's timeline and to the audit log; nothing is deleted.
  Any other order is refused (422): sellers move their own orders.
- **Seller WhatsApp:** `sellers.whatsapp_public` is the seller's own choice (My stall), off by default and off for every
  stall made before it existed. `seller_out` returns `"whatsapp": ""` unless it is on; only the seller and admins
  (`private=True`) always see the number. The invoice prints it only when it is on.
- **Products and stock** (`shop.py`, `market.py`): a product belongs to one stall and has 1 to 12 variants, each with
  its own price and stock. Buyers see a product only when its stall is open to buyers (`market.open_to_buyers` rules)
  and it is `active`. Checkout checks stock and the smallest order but does **not** take stock; the seller's
  **confirm** takes it with one conditional UPDATE per line (`stock >= qty`, else 409 and nothing kept) and sets
  `orders.stock_taken`; a cancel/decline (or the admin's stuck-order cancel) gives it back once. Every change is a
  `stock_moves` row. A refund alone does not change stock. Order lines for products carry `variant`, `product` and
  `name`; food lines keep `food` only. Use `market.line_name` / `line_key` (Python) and `lineName` (JS) to show them.
- **Simulated payments** (`POST /orders/{ref}/simulate`): only the buyer, only MTN/Airtel orders, only when the
  server is `DEV` **and** the order is `test`. It sets `pay_source="simulated"`, a `SIM-…` reference, a receipt, a
  timeline step "by the simulation" and an audit line. Shown as "Paid (simulated)" everywhere. Never possible on a
  real order; never revenue (test mode). Seller-recorded payments keep `pay_source=""`.
- **Delivery steps:** `preparing → assigned (rider named; delivery only) → picked → out → delivered`, or the old
  `preparing → out` and pickup `preparing → ready → delivered`. `orders.delivery` holds partner, rider, `DL-…` ref,
  ETA and `simulated` (= the order is test mode). No courier company is connected.
- **Demo database rules:** `config.DEMO_DB` is true when the database file name contains "demo". Then everything
  made in it is marked `demo=True`, `/shop/info` says `demo`, the app and admin show a "Demonstration mode" strip, and
  an admin may move a **demo** order as its seller would (`market.acting`, audited as `demo_order_step`, "by the admin
  (demo)"). Nowhere else do admins move orders.
- **Daily meals** (`meals.py`, routes in `food.py`): a stored plan day is `{breakfast|lunch|dinner: {recipe, mood}}`;
  an old day `{recipe, mood, rwf}` is read as a dinner (`meals.norm`). Breakfast picks from `meals.BREAKFAST`,
  lunch and dinner from `meals.MAINS` (every recipe not a breakfast or a side in `data/meals.json`, a team choice, not
  from the recipe sources). Never a dish the person must avoid (`ai.recommend` applies `ai.blocked`), no repeat in a
  day, no repeat in the week while others are left. Ranking is the usual recommendation score, minus `UNPRICED` for
  the share of ingredients with no price (so a meal never "fits" because it looks free), plus `REUSE` for a dinner
  sharing lunch's foods. The day's budget is `prefs.day_budget` or the week's budget / 7, first shared 25/35/40.
  Costs are worked out when the plan is read, from the current prices, not stored.
- **Meal costs:** per ingredient line `grams x (people / serves)` (serves unknown: 4) x the food's price per kg from
  `prices.book`. "Worth" adds every priced line; "To buy" adds only what is not at home. The pantry is used up in plan
  order (Monday breakfast first), so food at home is never counted twice; a pantry item with no amount counts as
  enough. Salt, water and pepper (`ai.BASIC`) are not priced. A line with no food link, no quantity or no price has
  `rwf: null` and a `missing` reason; the meal is then `complete: false`. Day totals = sum of the three meals; week =
  sum of the days. Nutrition is not shown (no checked data). Recipe steps stay behind the unlock (`#meal` links to
  `#recipe`).
- **Price book** (`prices.py`): for each food, of every price that can be turned into grams, the newest wins (same
  date: seller > manual > reported > estimate > demo > historical; same kind: cheaper). Kinds and labels are
  `prices.KINDS`; every price carries its market, date, source, link, `stale` (older than 90 days) and `current`
  (seller or checked price, 14 days or newer). WFP months are always "Historical survey", never current.
  Units: `prices.UNITS` (kg, g, litre, piece, bunch, dozen, tray_30, bag_25kg, jerrycan_20l), turned into grams with
  the food's usual weight (`foods.json` grams) or `DENSITY`; a unit that cannot be turned into grams is shown but not
  used for costing.
- **Published reference prices** (`data/reference_prices.json`): figures read on 2026-12-22 in the AGRA Food Security
  Monitor (August 2026) and The New Times (14 April 2026), each with date, place, unit, link and the exact wording in
  `notes`. Imported as kind `reported`, `unverified` (admin > Prices > Import published prices, or the demo seed).
  Add a figure only with its source; never one without a unit; never an invented one.
- **Price history:** `price_observations` is append-only (never updated or deleted). Kinds: `historical` (WFP months
  from `data/prices.json`, imported by `manage.import_wfp`, one row per market/item/month, re-imports skipped by
  `key`), `manual` (an admin's checked price with market, date, source, verified; every reference-price change adds
  one too) and `demo`. Import runs go to `price_imports`. No live price feed exists; never label WFP data current.
- **Marketplace money:** whole RWF, prices always from the seller's listing on the server, order status and payment
  steps changed with one conditional UPDATE (`FLOW` in market.py), invoice/receipt numbers from `next_number()`.
  Test-mode orders (`test=True`) are never revenue. No payment gateway: `PROVIDERS` is where Mobile Money plugs in.
  Buyers pay sellers directly, so `pay_status="paid"` means "confirmed by the seller" and is labelled so everywhere;
  never present it as a payment company's confirmation. Money figures count `paid` orders only, refunds apart. A paid
  order cannot be cancelled or declined until the seller records the refund. `POST /orders` needs a `key` (one per
  checkout, made by the app): the same key again returns the first orders (`order_keys` table).
  Dish pictures stay marked as AI. Cooks have no pictures. Every recipe keeps its source credit.
- **Login codes** (`config.py`, `account.send_code`): 6 digits, kept as an HMAC; work 5 minutes (`OTP_MINUTES`) and
  once; a new code replaces the old; 5 wrong tries (`OTP_TRIES`); 60 seconds between codes for one number
  (`OTP_RESEND_SECONDS`); at most 3 per number per 15 minutes and 10 per 24 hours (`OTP_LIMITS`), counted in
  `otp_sends` (a keyed hash of the number, never the number; rows older than a day are removed); plus the per-IP
  limit in `main.py`. A refused request does not count. If the SMS company refuses, times out (10 s) or is not set
  up: in **development** (`DEV`) the code stays and is shown, labelled "the SMS could not be sent" (`sms_failed`);
  in **production** the code is withdrawn, the person gets 503 and may try again at once (a failed send does not
  start the 60-second wait but counts towards the 15-minute and daily limits). Only refusals Yumodi sees at once are
  caught: a message the company accepted but never delivered is not known at that moment. Sending never logs anyone in. The code appears in the answer only when the
  sender is the screen sender **and** `DEV`. Tests that need a second code for the same number use
  `conftest.new_code`.
- **Auth and permissions:** the phone-code flow, try limits, the `admin` dependency on every `/admin/*` route,
  `/me/*` routes taking the user only from the token, masked phone numbers in reports, the fresh-code and DELETE
  checks on account deletion.
- **New columns (meals work, 2026-12-22):** `pantry.grams` (nullable: amount not given) and `price_observations.url`,
  both in `db.ADDED`.
- **New tables (2026-12-22):** `products`, `variants`, `stock_moves` (all with the seller's `user_id`, emptied on account
  deletion), `price_observations`, `price_imports`. New columns in `db.ADDED`: `sellers.about/city/district/sector/
  pickup`, `orders.contact/district/delivery/pay_source/stock_taken` (the buyer's `contact` is wiped on deletion).
- **Filtered reports (2026-12-22):** one filtering contract per report. My activity: `reports.mine()` gives the rows
  for the screen's pages, count, PDF and CSV (search runs over the words the screen shows). Admin reports:
  `exports.ask()` checks the filters (an unknown filter, a value not in the list, a filter the report lacks, dates
  without `period=custom`, a filter given twice: 422, never dropped) and `exports.matching()` reads every match;
  `/admin/reports/{kind}` pages it, `/admin/reports/{kind}/export?format=pdf|csv` exports all of it. Too many rows is
  refused (413), never cut (PDF 5,000, CSV 50,000, a report 20,000). Periods: today, 7d, 30d, month, year, all,
  custom (Rwanda dates, `activity.span`). Money: Yumodi revenue = approved real credit payments; an order's "paid" is
  seller sales (the seller's confirmation), shown apart; refunds apart, in gross and taken off in net; test-mode and
  simulated never counted. `report_history` has `fmt`, `records`, `status` (made, too_big, failed; in `db.ADDED`);
  a person's own reports are kind `personal`, shown only in `GET /me/report-history`, never in the admin history or
  audit log, and deleted with the account. No "platform performance" report: nothing about speed is recorded.
- **Database compatibility:** never drop or rename columns. New columns on existing tables must be added to
  `db.ADDED` with a default so `upgrade()` brings old databases up to date. Never delete or reset `api/yumodi.db`;
  it holds the demo's accounts.
- **API contracts:** `app.js`, `landing.html`, `admin.html` and the browser suite depend on the JSON shapes. Change
  both sides together.
- **Production guard** in `config.py`, and the test-mode switches (`DEV`) around SMS and payments.
- The trained models and `api/reports/*.json`: only replace them by re-running the training scripts in `ai/`.
- The visual design (colours, phone frame, five tabs) follows the team's Figma file; do not redesign without asking.

## Known limitations (audit of 2026-12-19)

- **Not deployable as is.** The safe-by-default production mode turns SMS and payments off, and no SMS or Mobile
  Money provider is integrated. Running on a public host with the defaults (`YUMODI_ENV` unset = `dev`) would let
  anyone log in as any number (codes are in the response), get free credits, and forge tokens with the public
  default secret. Always set `YUMODI_ENV`, `YUMODI_SECRET` and `YUMODI_ORIGINS` outside the laptop demo.
- Rate limits are in one process's memory and keyed by client IP: behind a proxy everyone shares one IP, and several
  workers each have their own counters.
- No security headers beyond `nosniff` and `X-Frame-Options: DENY` (no CSP, no HSTS; HTTPS is assumed to be done by a
  proxy).
- `requirements.txt` files are unpinned; a fresh install may pull newer, untested versions. The installed set that
  passed the audit: fastapi 0.168.3, starlette 1.10.0, SQLAlchemy 2.1.10, PyJWT 2.15.1, fpdf2 2.9.0, onnxruntime 1.32.0.
- The test client warns that `httpx` with `starlette.testclient` is deprecated (`httpx2`).
- No migration tool (Alembic); `db.upgrade()` only adds tables and the columns listed in `ADDED`.
- No backups. The SQLite file plus its `-wal`/`-shm` files must be copied together, with the server stopped.
- PostgreSQL path, the `ai/` training scripts and `app/` (Expo) were not exercised in the audit.
- `demo-photos/` (used in the demo script) is not in Git because the licences were not confirmed.
- Found in the final test pass (2026-12-20), not fixed: the admin dashboard is English only and many app texts
  (Explore, My activity, server messages) are not translated to Kinyarwanda or French; the chat model is sometimes
  sure about nonsense ("qwerty" is read as a party meal) and answers with recipes; a logged-out token still works
  until it expires (no server-side logout).
- Tokens carry an issue time (`iat`) since 2026-12-20; older tokens are refused, so everyone logs in once again.
- Marketplace (2026-12-21), not built: live Mobile Money, SMS/push notifications (the buyer sees status in the order
  timeline only), screenshots on feedback, admin screens for customers and payments (the API exists), product
  catalogue editing (the catalogue is the 66
  AI foods), the other report types (only Platform Activity and Marketplace Sales & Orders exist), offline saved
  recipes (the service worker caches only the app shell and public data, never personal data), P1/P2 extras. The admin
  pages and many marketplace texts are English only; the new Kinyarwanda in `market.js` needs a native speaker's check.
- **Delete my account** (Me, last button, screen `#delete`): `DELETE /me` needs the body `{"confirm": "DELETE"}` and a
  token from a code entered in the last 10 minutes (`FRESH_LOGIN`, else 403; the screen then asks for a new code).
  It empties every table with a `user_id` column by name in one transaction (not relying on CASCADE), so a new table
  holding personal data needs a `user_id` column and a row in the list in `test_delete_account_removes_everything`.
  Except `account.KEPT` (orders, audit, report history): those rows move to one "Deleted account" placeholder user
  (phone `deleted`, role `deleted`, cannot log in, not counted as an account), the buyer's address and notes are
  wiped, and orders to the person's stall lose their seller link but keep the stall name. Credit payments still go:
  real Mobile Money payments may have to be kept (anonymised) for accounting before going live. Its Kinyarwanda and
  French texts still need a native speaker's check.
- Daily meals and prices (2026-12-22): Rwanda has no open live price feed. The only current-ish figures Yumodi could
  read are 9 published ones (AGRA, The New Times); e-Soko and the IFPRI monitor need permission first. So in the real
  database most ingredients are costed from WFP survey months (historical) or have no price at all, and many meals
  show "incomplete" until admins enter checked prices or sellers list theirs. Only 8 recipes suit breakfast. The new
  Kinyarwanda words (Breakfast/Lunch/Dinner from the brief, the rest machine-written) need a native speaker's check.
- Shop showcase (2026-12-22), built in one session on the owner's "one-hour showcase" brief: product catalogue,
  storefronts, simulated payments and deliveries, admin Shop section, price history, demo seed of 80 products. Not
  built: product photos (category drawings instead), product search in Kinyarwanda/French names, a server-side basket
  (still on the phone, cleared on logout), seller sales reports per product, editing categories in the admin, live
  courier or Mobile Money, notifications. New Kinyarwanda in `shop.js` needs a native speaker's check.
- Stage 1 of `MARKETPLACE_AUDIT.md` is done (2026-12-21); its "Remaining after Stage 1" list holds the open gaps.
  Its Stage 2 onwards is not started and waits for the owner.
- `OTP_PRICES_DEMO_AUDIT.md` Stage 1 (login codes) is done (2026-12-21): real SMS is ready for InTouchSMS but off
  until the owner opens an account, buys credits, gets a sender name approved and sets the three variables. Stage 2
  (prices) onwards waits for the owner.

## Git workflow

The project owner commits and pushes themselves. Do not commit or push unless asked.

- Inspect: `git status`, `git diff`, `git diff --stat`.
- Before a commit: pytest, the `ruff --select E9,F` check, and the browser suite if the frontend or routes changed.
- Messages follow the existing style: `fix: …`, `feat: …`, short imperative summary.
- Never commit `api/yumodi.db*` or other `*.db*` files, `.env`, `.venv/`, `node_modules/`, `ai/data/raw/`,
  `demo-photos/`, `*.log`, or `.github/modernize/` (all already gitignored; check `git status` anyway).
  Never put a real `YUMODI_SECRET` or provider key in code.
