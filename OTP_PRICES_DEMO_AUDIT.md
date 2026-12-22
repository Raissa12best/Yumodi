# Yumodi: phone verification, Rwanda market prices, demonstration data. Stage 0 audit and plan

Written 2026-12-21 on top of the uncommitted marketplace Stage 1 work. No code was changed. `api/yumodi.db` was not
opened. External facts were checked by web search on 2026-12-21; most provider and source pages found were
secondary, so every "not verified" item below must be checked on the official page or with the organisation
before any code depends on it.

## Owner decisions (2026-12-21)

1. No Python edits until the owner confirms the port-8000 `--reload` server is stopped; Claude never stops it.
2. Product catalogue is its own stage before demo data: food and non-food products, categories, variants, stock,
   seller-specific listings and prices; the AI food catalogue and current marketplace keep working.
3. Codes: 5-minute expiry, 60-second resend cooldown, at most 3 requests per phone per 15 minutes and 10 per 24
   hours; 5 wrong tries per code (unchanged).
4. No paid SMS provider selected or activated. Provider-independent interface only; codes on screen only in
   development/demo mode.
5. WFP data only as historical reference, with attribution and source/date labels. Manual Kigali entry continues.
   No e-Soko or IFPRI without confirmed permission and access terms.
6. Demo numbers stay behind the demo-database lock; never a real SMS to a demo number.
7. No server-side demo baskets now.
8. Demo data isolated from `api/yumodi.db`; the reset command refuses the real database.
9. Database changes additive only; nothing deleted.
10. No commit, push, admin grants or changes to the real database.

Stage order: 1 OTP, 2 prices, 2b catalogue, 3 demo data, 4 integration. Each stops for review.

## Stages 2, 2b and 3 status (2026-12-22): built together for the shop showcase

The owner's "complete marketplace showcase" brief (2026-12-22) asked for the remaining stages in one go, without
stopping between them. Done and tested (pytest 309 passed, 1 skipped; browser suites below):

- **2 Prices:** `price_observations` (append-only: never updated or deleted) and `price_imports`. Kinds `historical`
  (WFP/HDX months from the copy in `data/prices.json`, CC BY-IGO, imported by admin > Prices > *Import WFP history*
  or by the demo seed; a re-import adds nothing), `manual` (admin form: food, market, RWF, unit, date seen, source,
  verified or not, notes; every reference-price change also adds one) and `demo`. Shown in admin > Prices > *Price
  history* with the kind on every row. **Not done:** the customer price page does not show the history yet; no
  freshness rule per kind (the old `stale_days` still applies to seller and reference prices); no CSV adapter for
  other sources; no e-Soko or IFPRI (no permission). No live feed exists.
- **2b Catalogue:** `products`, `variants` (price and stock each), `stock_moves`; 12 categories (5 food, 7 kitchen);
  storefront fields on `sellers`; stock taken on the seller's confirm and given back on cancel; products in the same
  checkout as foods. See `CLAUDE.md` > Rules.
- **3 Demo data:** `python -m yumodi.demo` adds 10 verified demo stalls/shops (+1 waiting), 80 products with 1 to 4
  variants, 20 product orders in every delivery state with simulated payments (paid, failed, refunded) and made-up
  riders, demo price observations and the WFP months. `--reset` deletes only the demo file (resolved-path check against
  `api/yumodi.db`; the name must contain "demo"; SQLite only) and fills it again. A fifth demo login, `0780000005`,
  owns the kitchen shop. Demo numbers stay `+2507800000xx` behind the screen-only code lock (decision 6).
- **Also:** simulated Mobile Money screen (test-mode orders on a test-mode server only), delivery steps with a rider,
  admin > Shop section, "Demonstration mode" strip. Decision 7 (no server-side baskets) was kept: the basket stays on
  the phone and is cleared on logout.

## Stage 1 status (2026-12-21): login codes done, real SMS ready but off

**Done and tested:** 5-minute single-use codes kept as hashes; 5 wrong tries; 60 seconds between codes; at most 3
per number per 15 minutes and 10 per 24 hours, counted in the database (`otp_sends`, a keyed hash of the number,
never the number); refused requests do not count; codes on screen only in development and demos; the server
refuses to start with on-screen codes outside dev, or with a demo database in SMS mode; when the SMS company
refuses, times out or is not set up, development shows the code on screen (labelled) while production withdraws it,
answers 503 and allows an immediate retry (failed sends still count towards the 15-minute and daily limits);
sending never logs anyone in; app code screen with expiry, SMS/test wording and a
"Send a new code" countdown (en/rw/fr); admin > Settings "Login codes" panel (mode, company, missing setting names,
24-hour counts, never keys).

**Ready, waiting for the owner:** the InTouchSMS adapter (`sms.IntouchSms`), written from its HTTP API page
(POST `https://www.intouchsms.co.rw/api/sendsms/.json`, HTTP Basic auth with the account's username and password,
fields `recipients`, `message`, `sender`; HTTP 200 with `"success": true` = accepted). Tested only against a fake of
that call; it has never sent a real message. InTouchSMS publishes no sandbox and no price (their example response
shows a cost of 18.0 per message, currency not stated).

**What the owner must do to switch real SMS on** (each costs money or needs your identity; Claude cannot do them):

1. Open an InTouchSMS account (intouchsms.co.rw). A Business account is needed to create a sender name; a Standard
   account must ask their team. Prepaid needs no contract; postpaid needs a registered company and an agreement.
2. Buy credits by Mobile Money from the account (price per SMS falls with volume; ask them for the current rate:
   inquiries +250 780 880 209 or +250 786 657 272, technical support +250 788 716 074).
3. Ask for an alphanumeric sender name (up to 11 characters, for example `Yumodi`). Sender names are currently free;
   business SMS to MTN and Airtel Rwanda needs the name registered with both networks (reportedly under RURA's
   whitelisting), which can take days.
4. Ask InTouchSMS to confirm three things their page leaves unclear: whether the API works on your account type,
   whether numbers must be `+250…` (Yumodi sends `+250…`), and the error format.
5. On the server only (never in code or Git):
   `set YUMODI_ENV=production`, `set YUMODI_OTP=sms`, `set YUMODI_SMS_PROVIDER=intouch`,
   `set YUMODI_INTOUCH_USERNAME=…`, `set YUMODI_INTOUCH_PASSWORD=…`, `set YUMODI_INTOUCH_SENDER=Yumodi`
   (plus `YUMODI_SECRET` and `YUMODI_ORIGINS`, as before). Admin > Settings then shows "Sent by SMS".
6. First real test: one login with your own number, then check the InTouchSMS dashboard for the message and its cost.

Another company can be added later as one class in `sms.COMPANIES` with its own variables.

---

## 0. Two things to settle before any code is written

1. **Your port-8000 server runs with `--reload` against `api/yumodi.db`.** Every `.py` edit restarts it, and each
   restart runs `db.upgrade()`, which creates new tables and adds `db.ADDED` columns in that database. Stages 1 to 3
   add tables (OTP sends, price sources and observations, imports). With that server running, my edits would
   **migrate the real database** even though no test touches it. Please stop it, or restart it without `--reload`,
   before Stage 1. I will not stop it myself.
2. **Non-food products need a product catalogue that does not exist yet** (section 3). Feature C asks for 50 to 100
   products including pots, knives and appliances, with stock and variants. Today a listing can only be one of the 66
   AI foods, with an available yes/no and no stock count. Seeding non-food demo products first needs the
   catalogue (products, categories, stock, images), which the marketplace plan placed in its own Stage 4. Decide
   whether that catalogue is built as part of this work (recommended: as a step before Stage 3) or whether the demo
   data stays food-only for now.

## 1. What exists today

### 1.1 Phone login (`account.py`)

| Item | Today | Meets the brief? |
|---|---|---|
| Code | 6 digits from `secrets.randbelow` | Yes |
| Storage | HMAC-SHA256 of `phone:code` keyed by `YUMODI_SECRET`; one row per phone (`codes`) | Yes (hashed) |
| Expiry | 10 minutes | Brief asks "short": propose 5 minutes, configurable |
| Single use | Row deleted on success; a new request replaces the old code | Yes |
| Wrong tries | 5 per code, counted in one conditional UPDATE before checking | Yes |
| Request limits | 5 seconds between codes per phone; `/login/code` 5 per minute and `/login` 20 per minute per IP (in memory) | Partly: **no per-phone hourly/daily cap**, so one number can be sent ~720 codes a day from many IPs |
| Demo display | `YUMODI_ENV=dev` returns `test_code`; the app shows "Test mode: no SMS is sent. Your code is …" | Works, but tied to the whole dev mode (also test payments, `*` CORS); no separate switch |
| Production | Any other `YUMODI_ENV` answers 503 "Text messages are not connected yet" | Safe, but no provider abstraction |
| Logs | Codes are not logged (uvicorn logs paths only) | Yes |
| UI | No expiry or resend information | No |
| Fresh-code check | Account deletion needs a code entered in the last 10 minutes (`iat`) | Keep as is |

### 1.2 Prices

| Store | What it is | Problems for the brief |
|---|---|---|
| `api/data/prices.json` | WFP retail prices via HDX (CC BY-IGO): 25 markets (rural districts, **no Kigali market**), 22 commodities, monthly history, latest month 2026-08, plus model forecasts. Built offline by `ai/download.py` + training; served as `/prices`, used for "surveyed" prices, shopping-list costs, chat answers and price-trend news. | Frozen at build time; no import record or last-update field; not in the database |
| `ref_prices` | One admin-entered price per Kigali market and food (+ CSV import), `demo` flag, `updated` | **Overwritten on update: no history**; no source, unit check, classification or verification fields |
| `price_history` | Every seller price change | Fine; seller-submitted, kept apart |
| `listings` | Sellers' current prices | Fine |
| `price_reports` | Prices shoppers report (`POST /prices/report`) | Stored, never shown or checked |
| Freshness | `stale_days` setting (default 3) marks seller and reference prices "Price may be outdated" | Reusable |
| Customer page | `#price/<food>`: seller offers, market reference prices, WFP survey price, 30-day seller trend | Reusable; needs classification labels, a market selector and observation dates |

### 1.3 Demo database (`demo.py`, `run-market-demo.bat`)

- Guard: runs only when `DATABASE_URL`'s file name contains "demo" and does not end with `api/yumodi.db`.
  Reasonable; the path check is a string comparison and should become a resolved-path comparison.
- Repeatable: fixed random seed (2026), but dates are relative to now. A second run on a filled database does
  nothing; **there is no reset**, only "delete `api/demo-market.db*` by hand".
- Content: 4 role accounts, 14 buyers, 7 stalls (all food), sample prices, 46 orders in every state, cook recipes,
  reviews, complaints, 120 days of activity. All marked Demo.
- **Demo phone numbers (`+250780000001` …) are valid-format MTN numbers that may belong to real people.** Harmless
  while codes are only shown on screen; dangerous the day real SMS is switched on for the demo database.
- No product catalogue, stock or images for non-food products; baskets live only in the browser (`localStorage`),
  so "demonstration baskets" cannot be seeded on the server today.

## 2. External research

### 2.1 SMS providers for Rwanda

| Provider | API | Sandbox | Price | Sender ID / registration | Verified? |
|---|---|---|---|---|---|
| **InTouchSMS** (Rwandan) | HTTP API: `https://www.intouchsms.co.rw/api/sendsms/.json`, status endpoint; E.164 numbers; account key/secret | None found | Not published (volume credits) | Custom sender ID (max 11 chars) free, Business accounts only | API page found on the official site; price and sandbox not |
| **Pindo** (Rwandan) | `POST https://api.pindo.io/v1/sms/` per an unofficial SDK's docs | Not found | Not found | Sender ID registered per country, approved by Pindo | **Only unofficial docs found** |
| **Africa's Talking** | Well-known REST API | Yes (username `sandbox`; sends to a simulator, **not real phones**) | Not checked for Rwanda | Per-country sender ID; guides mention a letter on company letterhead, 2 to 14 days | Rwanda coverage only from third-party guides |
| **Twilio** | Well-known REST API | Test credentials (no real delivery) | About USD 0.33 per SMS to Rwanda (alphanumeric sender) | Pre-registered alphanumeric sender recommended; numeric international senders not supported on MTN/Airtel | Pricing page found |
| MTN MoMo, Airtel Money APIs | Payment APIs | — | — | — | **Not SMS services**: do not use them for codes |

Rules that apply to all: business SMS to MTN Rwanda and Airtel Rwanda needs an alphanumeric sender ID registered
with each operator, reportedly whitelisted under RURA (stated by vendors, not checked on RURA's site). Personal data
law 058/2021 applies to phone numbers. Real SMS costs money per message (order of RWF 5 to 450 depending on route):
**the owner pays, never the customer.**

### 2.2 Market-price sources

| Source | Official API? | Automated access / reuse | Coverage | Frequency | Live? |
|---|---|---|---|---|---|
| **WFP food prices on HDX** | HDX (CKAN) dataset with a CSV download; already used by `ai/download.py` | **Open: CC BY-IGO**, attribution to WFP | Retail prices, ~25 to 60 markets, maize, beans, rice, potatoes, cassava, oil, sugar, salt, meat… | Monthly (expected), with publication delay | **External historical reference** (monthly, weeks behind), not live |
| **e-Soko (MINAGRI)** | **None found**; SMS short code, IVR and a website; researchers got data through MINAGRI staff | Not established: **needs MINAGRI permission** | ~61 markets, Kimironko as Kigali focus market | Daily collection | Cannot be used until an agreement exists |
| **IFPRI Food Price Monitor (Rwanda)** | Web tool on foodsecurityportal.org, built with MINAGRI on e-Soko data | Portal says datasets free to download and share; the tool's own terms not found; contact IFPRI-Data@cgiar.org | Daily wholesale and retail | Daily | Possibly, **after IFPRI confirms terms and an export method** |
| FAO GIEWS FPMA | Web tool; no API found | Not established | A few national series | Monthly | No |
| World Bank Real Time Food Prices | Microdata library dataset, 111 markets | Own licence agreement to read first | Monthly **estimates** (partly modelled) | Monthly | No (and modelled, so must be labelled as estimates) |
| AGRA Food Security Monitor | PDF reports | Reading only | National averages | Monthly | No |
| NISR CPI | Index, not prices | — | — | Monthly | Not a price source |
| TangaBid and similar sites | Third-party pages | No permission: **do not scrape** | — | — | No |

**Conclusion:** the only source with confirmed open reuse and documented automated access is WFP/HDX, and it is
monthly historical data, not live. No genuinely live Rwanda market-price feed can be integrated today. e-Soko and
the IFPRI monitor are the realistic live candidates, but both need written permission first. Kigali markets still
depend on admin-entered (manually verified) prices.

## 3. Gap analysis and proposed design

### Feature A: phone verification

- `config.py`: `YUMODI_OTP` = `screen` (code shown, no SMS, only allowed when `DEV`) or `sms`;
  `YUMODI_SMS_PROVIDER` = name; provider credentials only from environment variables; `OTP_MINUTES` (default 5).
  The production guard refuses `screen` outside dev and refuses `sms` without a provider and credentials.
- `sms.py` (new): `Provider` protocol (`send(phone, text) -> Sent | Failed`), a `ScreenProvider` (no network), and
  real adapters added only after the owner picks a provider, opens an account and the API is checked on the
  official documentation. Timeouts (about 10 s) and failures answer 503 "We could not send the code. Please try
  again." and the stored code is removed. Success of the SMS request never logs anyone in.
- `otp_sends` (new table): phone (or its hash), time, mode, provider result (status only, no message text), for a
  **per-phone cap** (for example 5 an hour, 10 a day) that holds across IPs and server restarts.
- Demo database: OTP mode is forced to `screen` whenever the database is a demo database, so a demo number can never
  receive a real SMS.
- App: the code screen shows "The code works for 5 minutes", a resend button with a countdown, and clear errors
  (expired, wrong, too many tries, too many codes). Words added to `WORDS` (en/rw/fr).
- Admin: read-only "Phone codes" card: mode, provider name, configured yes/no, sends and failures today. Never keys.

### Feature B: market prices

- New tables (additive):
  - `price_sources`: key, name, licence, URL, attribution text, classification, enabled, last successful import,
    last error.
  - `price_observations` (append-only): food (catalogue id) and the source's own commodity name, category, market
    name, district, province, min/avg/max RWF, unit, source key, source record id, observed date, imported at,
    classification (`external_historical`, `external_live`, `manual_verified`, `seller_submitted`, `demo`),
    verification status, unique key (source, record id or market+commodity+unit+date) so re-imports add nothing.
  - `price_imports`: source, started, finished, rows read/added/skipped/rejected, error list (capped).
- Adapters (`prices_sources/`): `wfp_hdx` (CSV from HDX, validated: positive whole RWF, known unit, known market,
  date not in the future, mapped commodity), `manual` (admin form, today's `ref_prices` flow, which also appends an
  observation so history is kept), `csv` (an admin uploads a file a source gave under agreement, with the source
  chosen). No adapter for e-Soko, IFPRI or any website until permission and a documented access method exist.
- Updates: an admin "Import now" button and a CLI command; never automatic on the offline demo laptop. A failed
  import records the error and leaves the old data; sample data is never substituted.
- Freshness: per classification (for example monthly sources outdated after 45 days, manual after `stale_days`),
  shown as "Outdated" with the observation date.
- Customer: `#price/<food>` gets a market/district selector and one block per kind: seller prices ("set by the
  seller"), market reference prices (source, unit, observation date, last update, label "Historical", "Manually
  checked" or "Demo"). A sentence makes clear a reference price is not a seller's price. Words in en/rw/fr.
- Admin: "Price sources" section: sources, last import, errors, freshness, manual entry, import button; every
  action audited.
- `ref_prices` and `price_reports` stay (never dropped); `price_reports` stays hidden until a moderation step exists.

### Feature C: demonstration data

- Depends on decision 0.2 for non-food products, stock, variants and images (placeholders: plain local SVG icons per
  category, never photos presented as real products).
- `python -m yumodi.demo --reset`: refuses unless the resolved file is `api/demo-market.db` (or another file whose
  name contains "demo") **and** is not `api/yumodi.db` by resolved path; deletes only that file and its `-wal`/`-shm`;
  re-seeds with a fixed seed so two runs give the same data. Reset stays a command-line tool only, never a web
  route.
- Demo sellers 7 to 10 with descriptions, hours, locations, WhatsApp choice (mixed on/off), products and stock;
  demo customers, orders in every state, simulated payments marked test money, receipts.
- Admin: read-only "Demo data" card: "This server is using the demo database", counts of demo rows.
- Server-side baskets do not exist; demo baskets would need one (a new feature), so they are left out unless
  approved.

## 4. Stages (each stops for review)

| Stage | Work | Database changes (additive) | Tests |
|---|---|---|---|
| 1 OTP | Config switch, provider protocol, screen provider, per-phone cap, shorter expiry, demo-database lock, app copy, admin card | `otp_sends` table | Correct, wrong, expired, reused, too many tries, per-phone cap, production hides code, provider failure and timeout, provider missing, demo database forces screen mode |
| 2 Prices | Source, observation and import tables, WFP/HDX and manual adapters, CSV adapter, freshness, admin section, customer labels | 3 new tables | Valid import, invalid rows, duplicate import, history kept, missing source, outdated warning, manual update audited, seller prices kept apart |
| (2b) Catalogue, if approved | Products, categories, stock, images; listings for non-food items | New tables | Ownership, stock, privacy, browser journeys |
| 3 Demo data | Products, sellers, transactions, `--reset`, admin demo card | None in the real database | Seed works, second seed adds nothing, reset touches only the demo file, real database refused |
| 4 Integration | Customer and admin screens end to end, docs, final report | — | Full pytest, Ruff, all three browser suites, phone and desktop sizes |

## 5. Decisions for the owner

1. Stop or restart the port-8000 server without `--reload` before Stage 1 (section 0.1).
2. Product catalogue for non-food items: build it (as stage 2b) or keep the demo food-only (section 0.2).
3. SMS provider to pursue (InTouchSMS or Pindo as Rwandan companies; Africa's Talking for its sandbox; Twilio as
   the documented fallback). Until an account exists, Stage 1 ships with the screen provider only.
4. Code length of life: 5 minutes proposed; per-phone cap 5 an hour, 10 a day proposed.
5. Price sources: approve WFP/HDX as the only automated source; whether to write to MINAGRI (e-Soko) and IFPRI
   asking for access and reuse terms.
6. Demo phone numbers: keep `+2507800000xx` with the demo-database lock on real SMS (recommended), since Rwanda has
   no published fictional number range that also passes the app's number check.
7. Demo baskets on the server: leave out (recommended) or build a server basket.

## 6. Risks

- The `--reload` server would apply new tables to the real database (section 0.1).
- No live price feed exists without permission; calling WFP data "live" would mislead.
- Real SMS costs money and needs a registered sender ID per operator; approval takes days.
- Rate limits are in memory per process; the per-phone cap must be in the database to hold.
- Non-food scope is a large change and touches every marketplace screen.
- Admin pages and many texts are English only; new Kinyarwanda/French texts need a native speaker's check.
