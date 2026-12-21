# Yumodi marketplace: Stage 0 audit and plan

Written 2026-12-21 against commit `8a59942` (clean tree). Brief: `Yumodi_Real_Marketplace_Master_Prompt.md`.
No code was changed and no real database was opened. The gaps marked **confirmed** were reproduced by tests on a
temporary SQLite file (the project's own `conftest.py` setup); those probe tests are kept outside the repo.

## Stage 1 status (2026-12-21): done, waiting for the owner's review

Owner decisions: existing sellers' WhatsApp numbers are hidden until each seller turns them on; customer suspension
and the payments list as API only (no new screens); keep orders and audit lines when an account is deleted.

| Problem | Fix |
|---|---|
| Suspended seller accepts new orders, sees buyer numbers | 403 on confirming a new order or recording its payment; buyer details hidden on orders not yet under way. Can still decline, and can finish orders already confirmed. |
| Same order request twice makes two orders | `POST /orders` needs a checkout `key`; the same key returns the first orders (`order_keys` table). |
| Paid order cancelled without a refund | Cancel/decline refused while `pay_status` is `paid` (checked in the same UPDATE); the seller records the refund first. |
| WhatsApp public without opt-in | `sellers.whatsapp_public`, off by default and for all existing stalls; switch in My stall; hidden from every public and buyer response and from the invoice unless on. |
| Seller "Paid" looks like a provider confirmation | Shown as "Paid (seller confirmed)" in the app, admin and receipt; audit says "recorded by the seller". |
| "Sales value (real)" counted unpaid/refunded orders | Cards now count paid orders only (test mode apart), with a separate "Refunded (real)" card; rankings use paid orders. |
| Deleting an account removed orders and audit lines | Orders, audit and report history move to a "Deleted account" placeholder; address and notes wiped. |
| Logout left the basket on the phone | Logout (and deletion) forget the basket, chosen sellers, items bought, address and shopping-list ticks. |
| No customer suspension | `GET /admin/customers`, `POST /admin/customers/{id}` (reason required, audited); a suspended account gets 403 and cannot log in. API only. |
| No payments view | `GET /admin/payments` with totals per payment state, test money apart. API only. |
| (plan item) Order step routes not rate limited | `/orders/{ref}/status`, `/pay`, `/payment` limited per IP across all orders. |

### Suspending a stall vs suspending an account (final behaviour, corrected after the verification)

| | Stall suspended (admin > Sellers) | Account suspended (`POST /admin/customers/{id}`, API only) |
|---|---|---|
| Login | Works; can still shop as a buyer | Refused; old tokens get 403 |
| Shown to buyers, new orders | Hidden; new orders refused | Hidden and refused too; the stall's own status stays as it was |
| New orders already placed | Can decline or cancel only; buyer details hidden | The buyer can cancel; an admin can cancel |
| Orders under way | Can finish them and sees the buyer's number | An admin cancels them (below) |
| Invoices and receipts | Refused (403) on the PDF routes; buyer and admins keep access | No login, so none |
| Reason | Optional | Required |

- Reactivating an account does not reopen a stall that was suspended on its own; the two switches are stored
  separately and buyers see a stall only when both allow it (`market.open_to_buyers`).
- **Admin cancel for stuck orders:** `POST /admin/orders/{ref}/cancel` (button in admin > Orders > Open). Only for
  open orders whose stall is gone or whose owner's account is suspended; anything else is refused. Reason required. A
  paid order also needs the admin to confirm the money went back outside Yumodi (`refunded: true`): it is recorded as
  refunded, never as a payment, and keeps its receipt number. The cancel is added to the order's timeline ("by the
  admin", with the reason) and to the audit log; no order, step or audit line is deleted.
- **Invoice privacy:** the invoice and receipt routes refuse a seller whose stall is not active (403), whatever the
  frontend shows; the seller's order screen hides the buttons and says why. Buyers and admins can still download.
- No database change was needed for these corrections.

### Remaining after Stage 1

- A suspended or pending stall still sees the buyer's name and number on orders already under way, on purpose, so it
  can finish them (in the app; the PDFs stay closed).
- The admin cancel trusts the admin's word that a paid order was refunded; there is no provider record of it.
- An order the buyer marked "I paid" (pending, not confirmed) can still be cancelled.
- Refunds are one step (the seller records it); no request-then-complete flow, no provider confirmation.
- Customers and payments have API routes but no admin screens (Stage 6).
- New Kinyarwanda and French texts need a native speaker's check.
- Everything in sections 2 to 8 below not listed in the table above is still open (they describe the state found
  in Stage 0).

---

## 1. How it works today

One FastAPI process serves `/` (landing), `/app` (phone app, `app.js` + `market.js`), `/admin` (dashboard; every
`/admin/*` route checks the role on the server) and the JSON API. SQLite by default, WAL mode. The marketplace lives in
`yumodi/market.py` (buyers, sellers, orders, invoices) and `yumodi/manage.py` (admin). Tables: `markets`, `sellers`,
`listings`, `price_history`, `ref_prices`, `orders` (lines and status steps kept as JSON), `counters`, `feedback`,
`audit`, `report_history`, `settings`.

The model in one sentence: **a verified market stall sets a price for some of the 66 AI-catalogue foods; a buyer's
basket is split into one order per seller; the buyer pays the seller directly (cash, MoMo, bank) and the seller
records that the money arrived.** No money passes through Yumodi.

## 2. What exists, and how complete it is

Each item was traced through the frontend, API, database and tests.

| Area | State | Notes |
|---|---|---|
| Phone-code login, JWT, roles `user/cook/seller/admin` | Complete | `grant.py` is the only way to make an admin. |
| Seller registration → pending → admin verifies | Complete | Hidden from buyers until verified; audit line on every change. |
| Seller states | Partial | Only `pending`, `verified`, `suspended`. No `rejected` (with reason shown to seller) or `closed`. |
| Products | Partial | Only the 66 AI foods. **No utensils, appliances or other kitchen goods; no categories, photos, descriptions, brands.** |
| Units | Partial | `kg, g, piece, bunch, litre`. No pack/tray/bag, no minimum quantity, no quantity step. |
| Stock | Missing | `available` yes/no only; no stock count, no reservation. |
| Search and filters | Partial | Search a food by name (EN/RW/FR). No price, area, delivery or seller filters. |
| Compare sellers | Complete for one food | Cheapest first; "Where should I buy?" per market. Does not convert units (good: it never compares kg with pieces as equal, but it also does not warn when units differ). |
| Seller public profile page | Missing | Seller details appear inside offers; no page with hours, areas, catalogue, policies. |
| WhatsApp contact | Partial, **unsafe** | `wa.me` links are built correctly and encoded. But the number is **public to anyone without login and there is no opt-in switch** (confirmed). |
| Seller locations / service areas | Partial | One market + stall + free-text `areas`. No pickup points, no private vs public address. |
| Basket | Complete for food | Kept on the phone (`localStorage`), grouped by seller, priced by the server. |
| Checkout / order creation | Partial, **unsafe** | Server prices every line and checks the seller is verified. **No idempotency: the same request twice makes two orders** (confirmed; only the button is disabled). No checkout reference linking the orders of one basket. |
| Order states | Partial | `new → confirmed → preparing → out/ready → delivered`, plus `cancelled/declined`. Checked in one conditional UPDATE (good). Different steps for delivery and pickup (good). |
| Paid orders | **Unsafe** | **A paid order can be cancelled with no refund step** (confirmed). Refund is a single "Record a refund" button, no request/complete split. |
| Payments | Partial | Seller marks "Payment received" by hand (confirmed). Fine for cash, but shown as `Paid` with a receipt, the same as a provider-confirmed payment would be. `PROVIDERS` is the plug-in point; nothing real is connected. |
| Invoices / receipts | Complete | Sequential numbers, PDF, test-mode and demo marks. |
| Suspended sellers | **Unsafe** | **A suspended seller can still confirm new orders and still sees buyers' phone numbers** (both confirmed). `active_stall` exists in `market.py` but no route uses it. Seller can also edit the stall and prices while pending/suspended (hidden from buyers, so lower risk). |
| Ratings | Complete | One star rating per delivered order; seller ratings only. |
| Complaints | Partial | One inbox (category, status, priority, internal note). No seller response, no evidence files, no assignment. |
| Notifications | Missing | Status shows only in the order timeline. (No SMS provider.) |
| Admin dashboard | Partial | Marketplace, Sellers, Prices, Orders, Complaints, Recipes, Reports, Settings, Audit. **No customer management or account suspension, no categories, no payments/refunds page, no admin override on orders.** One admin role, no permission groups. |
| Financial figures | **Wrong** | "Sales value (real)" adds up **delivered** orders, whatever their payment state: an unpaid or refunded delivered order counts as sales. Seller dashboard does the same. |
| Account deletion | **Conflicts with records** | Deleting an account deletes every row with its `user_id`. A deleted **buyer's orders disappear from the seller's books** (and their invoice numbers leave gaps); a deleted **admin's audit lines disappear**. |
| Logout / switching account | **Leaks** | Logout removes only the token. **The basket, chosen sellers and delivery address (`yb`, `ybr`, `ybs`, `ybd`, `yaddr`) stay** for the next person on the same phone. |
| Rate limits | Partial | `/orders` 20/min per IP; `/orders/{ref}/pay`, `/status` not limited. In memory, one process. |
| Security headers | Partial | `nosniff`, `X-Frame-Options`. No CSP or HSTS (known). |

## 3. Who can do what (as the code enforces it today)

| Action | Visitor | Buyer | Cook | Seller (verified) | Seller (pending / suspended) | Admin |
|---|---|---|---|---|---|---|
| See prices, markets, seller WhatsApp | yes | yes | yes | yes | yes | yes |
| Basket quote, place order | – | yes | yes | yes (not own stall) | yes | yes |
| See an order | – | own | own | own + orders to own stall | **orders to own stall, with buyer phone** | all (phone masked in lists) |
| Move order status | – | cancel new/confirmed, "received" | same | confirm, prepare, ready/out, cancel, delivered | **same as verified** | **none** (no override) |
| Mark order paid / refunded | – | "I paid" + reference (→ pending) | same | **yes, by hand** | **yes** | no |
| Edit stall and prices | – | – | – | yes | yes (hidden from buyers) | – |
| Verify / suspend sellers, prices, complaints, reports | – | – | – | – | – | yes |
| Suspend a customer | nobody | | | | | **not built** |

Target matrix after Stage 1: the bold cells change; pending/suspended sellers keep read access to their existing
orders (so buyers are not abandoned) but cannot confirm new ones; admins get an override with a required reason.

## 4. Where each person goes (exact entry points)

**Buyer** (`/app`): Home → **Market** (`#market`, also Me → Market) → a food (`#price/<food>`) → **Add to basket** →
`#basket` (grouped by seller, *Change seller*, *Where should I buy?*) → **Order from sellers** (`#checkout`) →
`#placed` → `#orders` → `#order/<ref>` (timeline, WhatsApp, invoice/receipt, *Report a problem* → `#feedback`).
Recipe pages: **Buy missing ingredients** fills the basket.
Missing from the brief's map: a **Shop** tab with categories, a **seller profile** (`#shop/<seller>`), **Saved**.

**Seller**: Me → **Sell at the market** (register) / **My stall** → `#seller/orders`, `#seller/prices`,
`#seller/stall` (numbers + edit). There is no separate seller home; it lives under Me.
Missing: products beyond food, stock, hours/closures, locations, seller reports, verification details.

**Admin**: Me → **Admin dashboard** (only shown to admins) or `/admin` directly. Activity first, then
`#market #sellers #prices #orders #complaints #content #reports #settings #audit`. The page is public HTML; all data
comes from `/admin/*`, which return 403 to non-admins (tested).
Missing: `#customers`, `#categories`/products, `#payments`, `#delivery`, `#admins`.

## 5. Data model and API gaps (smallest safe changes)

Every change below is **additive**: new tables via `create_all`, new columns via `db.ADDED` with a default. Nothing
dropped or renamed. Money stays whole RWF in integers (RWF has no minor unit in practice).

| Need | Proposed change |
|---|---|
| Non-food products, categories | New `categories` (id, parent_id, name EN/RW/FR, position, active) and `products` (seller_id, category_id, name, description, unit, min_qty, step, brand, condition, status, photo). Keep `listings` for the 66 AI foods so recipes still price their ingredients; a food listing is shown as a product in category "Fresh produce" etc. **This is the biggest change; see decision 1.** |
| Stock | `products.stock` (nullable = "not counted") + `stock_moves` log. Taken in the same conditional UPDATE as the order (`stock >= qty`). |
| Seller states | Add `rejected` and `closed` to the allowed values; `sellers.reason`. Audit already records actor and time. |
| WhatsApp opt-in, public/private place | `sellers.show_whatsapp` (bool), `sellers.pickup` (text shown only on a pickup order), `sellers.closed_until`. |
| One basket → many orders | `orders.checkout` (shared reference) + `orders.idem` (unique idempotency key sent by the app). |
| Payment attempts | New `payments_market` (order_id, provider, provider_ref, amount, currency, status, times, sanitised metadata, idem) and `webhook_events` (provider, event id unique, received, handled). Existing `orders.pay_status` stays as the summary. |
| Refunds | `refunds` (order_id, amount, reason, status `requested/completed/failed`, provider_ref, actor). Refund state separate from order state. |
| Keep records on deletion | Orders, payments and audit: anonymise the person (set a "deleted account" placeholder) instead of deleting. Needs a change to `DELETE /me` and its test. |
| Customer suspension | `users.status` (`active/suspended`) + reason; `current` refuses suspended accounts. |
| Notifications | `notifications` (user_id, kind, order ref, read). In-app only until an SMS provider exists. |
| Order status events | Today kept as JSON `steps` on the order (actor, time, reason). Enough for now; a table only if reports need to query it. |

## 6. Payments in Rwanda: what is possible

Checked on 2026-12-21. Most public material is third-party; every row must be re-checked on the provider's own
site and with their sales team before any code is written for it.

| Option | What it offers | Sandbox | Callbacks | What Yumodi would need |
|---|---|---|---|---|
| **MTN MoMo API** (Collections) | Request-to-pay from a customer's MoMo wallet, status check | Yes, self-serve; sandbox works in EUR and auto-approves | Yes; HTTPS only in production | A registered business, KYC, MTN Rwanda production credentials (Rwanda has its own portal) |
| **Airtel Money Open API** | Collections and payouts | Yes (UAT environment) | Yes | Developer account at developers.airtel.africa, KYC for production; Rwanda support: amopen.api@rw.airtel.com |
| **Aggregators** (Flutterwave, IremboPay, Paystack, IntaSend and others) | One API for MTN (+ Airtel/cards for some) | Usually | Yes | A merchant account with that company. Flutterwave documents a Rwanda mobile-money charge; IremboPay documents invoices + callback URL in a merchant portal. Fees, settlement and refund support not confirmed. |
| **Split payments / paying sellers** | Not found for Rwanda in any public doc | – | – | If Yumodi collects money for sellers it holds other people's funds; that likely needs a licence or a licensed partner (National Bank of Rwanda rules). **Get advice before doing this.** |

**Recommendation:** for the course and a first launch, keep **sellers paid directly** (cash, or the seller's own MoMo
pay code), and be honest about it: label it "Seller confirmed" instead of "Paid", never "provider confirmed". Build
the payment-attempt table and webhook handler behind the existing `PROVIDERS` interface with a **sandbox-only** MTN
MoMo provider, and keep live mode off until a real merchant account exists. Do not take money on Yumodi's behalf until
decision 2 is settled.

## 7. Plan (each stage stops for your review)

| Stage | What | Tests added | Depends on |
|---|---|---|---|
| **1. Close the confirmed holes** (small, no new screens) | `active_stall` on order steps for new orders and on seller order lists (existing orders stay readable); block cancel/decline of a paid order until a refund is recorded; idempotency key on `POST /orders`; logout and delete clear the basket keys; WhatsApp opt-in column (default decided by you); financial cards count **paid** orders, refunds subtracted; rate limits on `/pay` and `/status`. | One test per hole, turning each probe around; browser `market.mjs` for logout clearing. | Decision 5 only. |
| **2. Keep records when accounts are deleted** | Anonymise instead of delete for orders, payments, audit. | Update `test_delete_account_removes_everything`. | Decision on retention (part of 2). |
| **3. Seller identity** | Rejected/closed states with reason, seller profile page `#shop/<id>`, hours/closure, public vs private pickup details, admin customer suspension. | Privacy tests: profile shows only opted-in fields. | Decisions 5, 6. |
| **4. Products and categories** | Categories (admin-managed), products beyond food, photos (size/type checked), stock, filters, Shop tab. | Browser journey for a utensil purchase. | Decision 1. |
| **5. Checkout reference, refunds, notifications** | `checkout` reference across seller orders, refund request → complete, in-app notifications, admin override with reason. | State machine tests for every pair. | 1, 4. |
| **6. Payment provider (sandbox)** | Payment attempts, verified webhook, idempotent and out-of-order safe, reconciliation page in admin. Live mode stays off. | Callback tests: wrong signature, duplicate, wrong amount, late. | Decision 2 + a sandbox account. |
| **7. Hardening** | CSP/HSTS, backups and restore test, full browser suites, release checklist. | – | all |

Stage 1 is about a day of work and fixes every confirmed hole without changing the design or the JSON shapes the
pages use (only additions).

## 8. Decisions only you can make

1. **Product scope.** Stay with food ingredients (the 66 foods, linked to recipes) for the course, or add non-food
   kitchen goods now? Recommendation: food first; add categories and other goods in Stage 4 only if there is time,
   because it touches every marketplace screen.
2. **Who receives the money.** Sellers directly (recommended, no licence question) or Yumodi collects and pays out.
3. **Fees.** Free for sellers for now (recommended); any fee must be shown at checkout.
4. **Delivery.** Keep the three options today: seller delivers, pickup at the market, buyer's own courier.
5. **WhatsApp for sellers who registered before the switch.** Their number was entered "so buyers can contact you".
   Keep it shown (default on) or hide it until each seller says yes (default off, stricter)?
6. **Seller checks.** What the admin checks before verifying (name, market, stall, ID?) and whether a reason is
   required to reject.
7. **Refunds.** Rules for fresh food vs equipment; who decides; time limit.
8. **Reviews.** Keep "only after a delivered order" (already the rule).
9. **Languages.** The admin pages stay English; marketplace Kinyarwanda needs a native speaker's check (known).
10. **Area.** Kigali, the three markets already listed (Kimironko, Nyabugogo, Nyarugenge), to start.

## Risks

- Calling anything "paid" that a provider did not confirm, in the demo or the report to the lecturer. Stage 1 fixes
  the wording.
- Holding customers' money without a licence (decision 2).
- The product change (decision 1) is large; doing it half-way would leave two catalogues.
- `api/yumodi.db` holds real demo accounts: every stage adds columns through `db.ADDED` only and is tested on
  temporary databases first.
