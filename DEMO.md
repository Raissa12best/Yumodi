# Yumodi marketplace demo (one page)

Two ways to start, both from the repo folder:

| Double-click | Database | Use it for |
|---|---|---|
| `run-demo.bat` | `api/yumodi.db` (real accounts, no demo data) | The AI demo in `README.md`. |
| `run-market-demo.bat` | `api/demo-market.db` (made on first start, **everything marked Demo**) | The marketplace, seller, cook and admin demo below. |

The demo database holds sample sellers, sample prices, orders, reviews and complaints so the dashboards and reports
have something to show. Every seller, order, recipe, review and complaint in it says **Demo**. The people are called
"Demo …". It is not real trading, and the main Kigali markets have no official survey prices since 2015, so the
seller prices are sample numbers. Say this if asked. To start it again from scratch, close the window and delete
`api/demo-market.db*`.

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

- **No internet:** everything except WhatsApp, Maps and outside links runs on the laptop. If WhatsApp does not open,
  the order is still made: show the *Order placed* screen and the seller's order list.
- **The photo AI picks nothing or the wrong food:** say why the person confirms (the AI shows how sure it is), then
  tap **Type it** and add `tomato`, `beans`, `ibirayi`. The rest of the demo is the same.
- **A login code is refused ("Too many tries"):** wait one minute (5 codes a minute per computer).
- **The page looks old after an update:** the app shows *A new version of Yumodi is ready* > **Update**.
- **A PDF does not download:** try once more; if a security program holds it, open admin > Reports > Report history.
