# Yumodi marketplace demo (one page)

Two ways to start, both from the repo folder:

| Double-click | Database | Use it for |
|---|---|---|
| `run-demo.bat` | `api/yumodi.db` (real accounts, no demo data) | The AI demo in `README.md`. |
| `run-market-demo.bat` | `api/demo-market.db` (made on first start, **everything marked Demo**) | The marketplace, seller, cook and admin demo below. |

The demo database holds sample sellers and shops, a catalogue of 80 food and kitchen products (sizes, colours, packs,
stock), sample prices, orders (with simulated payments and deliveries), reviews and complaints so every screen,
dashboard and report has something to show. Every seller, product, order, recipe, review and complaint in it says
**Demo**, and the app and admin show a **Demonstration mode** strip at the top. The people are called "Demo …"; the
shops ("Demo Kigali Kitchen Supplies", "Demo Remera Home & Kitchen", "Demo Huye Food and Kitchen Store", "Demo Musanze
Fresh Produce") are made up, not registered businesses. It is not real trading, and the main Kigali markets have no
official survey prices since 2015, so the seller prices are sample numbers. Say this if asked.

**Start again from scratch** (after a rehearsal): close the demo window, then from the `api` folder:

```
set DATABASE_URL=sqlite:///%CD%\demo-market.db
..\ai\.venv\Scripts\python -m yumodi.demo --reset
```

It deletes only the demo file (and its `-wal`/`-shm`) and fills it again; it refuses any database without "demo" in
its name and `api\yumodi.db` itself. Then double-click `run-market-demo.bat` as usual. A `demo-market.db` made before
2026-12-22 gets the shop catalogue added the next time `run-market-demo.bat` starts.

**WhatsApp numbers are private unless the seller turns them on** (My stall > *Show my WhatsApp number to buyers*).
The sample stalls have it on. A `demo-market.db` made before 2026-12-21 has it off for every stall, so step 5 shows
no WhatsApp button: delete `api/demo-market.db*` to make it again, or log in as the seller and turn it on.
"Payment received" is recorded by the seller and shown as *Paid (seller confirmed)*: Yumodi moves no money.

## Demo logins

Open the app, tap **Continue** three times (or *I already have an account*), type the number, then the code shown on
screen. (Test mode: no SMS company is connected, so the code is displayed.)

| Role | Number | Name |
|---|---|---|
| Individual (buyer) | `0780000001` | Demo Buyer |
| Cook | `0780000002` | Demo Cook |
| Seller | `0780000003` | Demo Seller (owns *Demo Kimironko Fresh Stall*) |
| Admin | `0780000004` | Demo Admin |
| Kitchen shop seller | `0780000005` | Demo Kitchen Seller (owns *Demo Kigali Kitchen Supplies*) |

The server allows 5 login codes a minute from one computer, and one number may ask for a new code only after 60
seconds (at most 3 in 15 minutes). A code works for 5 minutes. Log in each role once, in different browser profiles
or windows (for example Edge for the buyer, an InPrivate window for the seller, Chrome for the admin), and keep them open.

## Order of screens (about 10 minutes)

| # | Who | Do this | Say this |
|---|---|---|---|
| 1 | Visitor | Landing page `http://127.0.0.1:8000`, then **Open the app**. | One web app, also installable as a phone app. |
| 2 | Buyer | Round camera button > Gallery > a tomato photo (or **Type it**: `inyanya`). Add, then **What can I cook?** | The photo AI and the person's confirmation. The photo is made smaller on the phone before it is sent. |
| 3 | Buyer | Under a recipe, tap **Buy missing ingredients**. | The basket is filled with what is missing. |
| 4 | Buyer | In the basket: prices per seller, **Change seller**, then **Where should I buy?** with *Cheapest* and *Open in Maps*. | Compare sellers and markets; shop yourself or order. |
| 5 | Buyer | **Order from sellers** > Pickup > MTN Mobile Money > **Place order & message seller**. | One order per seller. WhatsApp opens with the order number, items and total, in the buyer's language. |
| 6 | Seller | Me > **My stall** > My orders > open the new order > **Confirm** > **Preparing** > **Ready for pickup** > **Payment received**. | The seller sees the buyer's number only for this order. Payments are a simulated confirmation (test mode). |
| 7 | Seller | **Invoice** and **Receipt** buttons. Then the **Prices today** tab: change a price, **Save today's prices**. | Numbered PDFs (YUM-INV-…, YUM-RCT-…), "PAID" mark. Every price change is kept in the history. |
| 8 | Buyer | The order > **I received it** > 5 stars. **Report a problem**. | Timeline of every step; feedback goes to the admin inbox. |
| 9 | Cook | Me > **My kitchen**: numbers, reviews, **Reply**. **Write a recipe**: food names link to the market. | Cooks post recipes; readers can buy the ingredients. |
| 10 | Admin | Me > Admin dashboard (or `/admin`). Section bar: **Marketplace**, **Sellers** (verify *Demo New Stall (waiting)*), **Prices** (outliers, reference prices, CSV import), **Complaints**, **Audit log**. | Every check, price change, payment and report is logged. |
| 11 | Admin | **Reports** > Marketplace Sales & Orders Report > *Last 30 days* > **Download PDF**. | Both logos, the period and report number at the top, signing officials at the end. |

## Daily meals and prices (about 4 minutes)

| # | Who | Do this | Say this |
|---|---|---|---|
| 1 | Buyer | **My plan** tab > **Plan my week** (or *Plan today only*). | Breakfast, lunch and dinner every day, for the people and budget in Me. |
| 2 | Buyer | Read today's card: *Breakfast + Lunch + Dinner = to buy*, and *left* or *over budget*. Tap another day chip. | Day totals add up the three meals; the week adds up the days. |
| 3 | Buyer | Tap the lunch. Show an ingredient's line: amount, price, and its source (*Seller price · Kimironko · date*, *Published report*, *Historical survey…*). Point at any *No price yet*. | Every number says where it comes from. Missing prices are shown, never invented. |
| 4 | Buyer | Back > **Swap** on the dinner > pick another. | Only that meal changes. **New plan for this day** remakes one day. |
| 5 | Buyer | Round camera button > **Type it** (Food at home) > add `tomatoes` > **Amount** `500 g`. Back to the plan. | What is at home is not bought again, and is not counted twice across meals. |
| 6 | Buyer | **Shopping list for this day** > a food's *sellers · from …* link, then **Buy from sellers**. | One list for the day or the week, linked to sellers' prices and the basket; nothing is ordered automatically. |
| 7 | Admin | `/admin` > **Prices**: *Price history* (kinds, sources, links), *Import published prices*, the CSV import, and *Which foods have a usable price*. | The history is never overwritten; outdated and missing prices are listed. |

On the demo database the published prices are already imported and demo sellers' prices (marked Demo) cover the
main foods, but small ingredients (spices, chilli, coriander, lemon) still have no price, so most meals say
**incomplete** (measured 2026-12-22: about half of the ingredient lines priced, 2 of 49 recipes complete). Say why:
Yumodi shows a missing price instead of inventing one. On the real database it is lower still until admins add
checked prices.

## Shop showcase (about 8 minutes)

Payments and deliveries here are **simulated**: no money moves, no PIN is asked, nothing goes to MTN, Airtel or a
courier. Every screen says so.

| # | Who | Do this | Say this |
|---|---|---|---|
| 1 | Buyer | Me > **Shop** (or Market > *Shop food and kitchen goods*). Tap a category chip, search `pot`, open **Filter** (seller, price, sort). | 80 products from 10 checked sellers, food and kitchen goods. |
| 2 | Buyer | Open **Aluminium cooking pot**: choose **5 litres** (17,000 RWF), note the stock, **Add to basket**. Scroll to *Other sellers*. | Each size has its own price and stock; compare the same product elsewhere. |
| 3 | Buyer | Tap the seller card > the shop page (location, hours, delivery fee, pickup). | Every storefront: who, where, when, how. |
| 4 | Buyer | Shop > search `Tomatoes` > the one from *Demo Kimironko Fresh Stall* > **Add to basket**. | A food from a second seller. |
| 5 | Buyer | Basket (both items, seller on each line) > **Order from sellers**. Name and number are filled in; pick *Gasabo*, type an address, choose **MTN Mobile Money** > **Place order**. | One order per seller, delivery fee per seller. |
| 6 | Buyer | *Order placed* > **Pay now (simulated)** on the pot order. Tap **Simulate a failed payment**, then **Simulate a successful payment**. | Pending, failed, paid: a receipt number is made. A pretend screen; real Mobile Money is not connected. |
| 7 | Kitchen seller | Log in as `0780000005` in a second window: Me > My stall > My orders > the order > **Confirm** > **Preparing** > **Assign a rider** (made-up company and rider) > **Picked up by the rider** > **Out for delivery**. | Stock goes down on Confirm. The delivery card shows company, rider, reference and expected time. |
| 8 | Buyer | Open the order: *Tracking* lists each step with its time and the steps still to come. **I received it**. | Order placed → accepted → payment (simulated) → prepared → rider → picked up → in transit → delivered. |
| 9 | Seller | `0780000003`: My stall > **My orders** shows the tomato order. **Products** tab: stock per size, low stock in red, **Add a product**. | Sellers manage sizes, prices and stock. |
| 10 | Admin | `/admin` > **Shop**: cards (products, active sellers, orders, waiting, completed, deliveries, simulated payments, low stock), deliveries with riders, products and stock, payments, customers. Then **Prices** > *Price history*. | Simulated and test money are kept apart from real money. WFP months are historical, never "current"; demo prices say Demo. |

One presenter alone: as the admin, open any demo order (Admin > Orders > Open > *Move this demo order in the app*) to
move it as its seller would. This works only on a demo database, only for demo orders, and is written in the audit
log.

## Make a sample report and invoice

- **Report:** admin > Reports > choose the period and market > **Download PDF**. It appears in *Report history*.
  The Activity page's **Export PDF** makes the platform activity report in the same layout.
- **Invoice / receipt:** open any order in the seller app (or admin > Orders > Open). The invoice exists once the
  seller confirms; the receipt once the payment is recorded.
- **Signatories:** admin > Settings > Signing officials (1 to 3). Until you change them, reports print
  `[SIGNATORY NAME]`, `[TITLE]`.

## Files you must add

- `api/static/logos/university-of-rwanda.png`: the University of Rwanda logo (PNG, transparent background,
  about 300 px tall). Until it is there, reports print a dashed box saying where to add it. We did not draw the
  university's logo ourselves.
- Optional: `api/static/logos/yumodi.png`. Without it, the PDFs draw the Yumodi wordmark from the website's logo.

## On a phone

Camera access and "Install app" need **HTTPS** (or `localhost`). The laptop serves plain HTTP, so:

- **With internet:** start the demo, then in a second window run a tunnel, for example
  `cloudflared tunnel --url http://127.0.0.1:8000` (or `ngrok http 8000`). Open the `https://…` address it prints
  on the phone. **Close the tunnel right after the demo:** in test mode anyone with that address can log in as any
  number.
- **Without internet:** show the phone view on the laptop instead. In Edge or Chrome press F12, then Ctrl+Shift+M,
  and choose 360, 390 or 768 px wide. `127.0.0.1` counts as secure, so the service worker and installing work there.

**Install the app:** Android Chrome: Me > **Install the app** (or the browser menu > *Install app*). iPhone Safari:
Share > **Add to Home Screen** (Me shows this hint). Desktop Edge/Chrome: the install icon in the address bar.
To check installability: F12 > **Application** > Manifest (it lists any problem) and Service workers.

## If something fails during the demo

- **"Only 2 left" or "Out of stock" in the basket:** someone bought them in a rehearsal. Choose another size, or reset
  the demo database (above).

- **No internet:** everything except WhatsApp, Maps and outside links runs on the laptop. If WhatsApp does not open,
  the order is still made: show the *Order placed* screen and the seller's order list.
- **The photo AI picks nothing or the wrong food:** say why the person confirms (the AI shows how sure it is), then
  tap **Type it** and add `tomato`, `beans`, `ibirayi`. The rest of the demo is the same.
- **A login code is refused ("Too many tries"):** wait one minute (5 codes a minute per computer).
- **The page looks old after an update:** the app shows *A new version of Yumodi is ready* > **Update**.
- **A PDF does not download:** try once more; if a security program holds it, open admin > Reports > Report history.
