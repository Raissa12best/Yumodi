# Yumodi demo

Yumodi helps people in Rwanda decide what to cook: take a photo of your food or ask in English, Kinyarwanda or French,
get a meal, plan the week, and see real market prices. Our own trained AI models do the work.

## Run it

1. Double-click **`run-demo.bat`**.
2. Wait a few seconds. Your browser opens **http://127.0.0.1:8000**. If another program (for example Docker) already
   uses 8000, Yumodi takes the next free one, such as 8001: the black window shows the address.
3. Keep the black window open during the demo. Close it to stop.

No internet is needed. (Only the links to outside pages and WhatsApp need it.)

**If it does not start**
- Nothing opens: wait 20 seconds, then open the address shown in the black window yourself.
- To start with clean data: close the black window, delete the files `api/yumodi.db*`, and start again.

## What to show (about 7 minutes)

Two pages: the **landing page** (http://127.0.0.1:8000) and the **phone app** (http://127.0.0.1:8000/app).

| # | Do this | Say this |
|---|---|---|
| 1 | Landing page: press **Dark**, then choose moods under "Try it now". | The AI section answers live, not a picture. |
| 2 | **Photo AI** > Choose a photo > `demo-photos/cabbage.jpg`. | Our photo model names it and finds meals. |
| 3 | Scroll to **Cooks**, **AI tests**, **prices**. | Real cooks with sources, real test results, real prices. |
| 4 | **Open the app**. Continue three times, type `781234567`, then the code on screen. | No SMS company is connected yet, so the code is shown. |
| 5 | Choose language, moods (Comfort, Quick), people, budget, then **Peanuts**. On Home, tap each mood. | The mood model changes the meals. Every suggestion leaves out peanuts. The week is planned. |
| 6 | Round camera button > Gallery > `regular-tomato.jpg` > Add. Type `beans`, then `ibirayi`. **What can I cook?** | 78% right first time, 94% in its top 3. The person confirms. It knows Kinyarwanda food names. |
| 7 | Home > **Ask Yumodi**: `Mfite ibishyimbo n'ibirayi`, `Combien coutent les haricots ?`, `cheap meal under 3000 rwf` | It finds the language, the food and the budget. |
| 8 | **My plan** > Swap > Shopping list > Where to buy | Week plan, real prices, cheapest market. |
| 9 | Open a recipe > Unlock > Start cooking > timer, Read aloud > Finish > stars | Guided cooking. |
| 10 | Wallet > Continue > Approve (test). Person icon > Kinyarwanda, dark screen, large text. | Payments are in test mode. Three languages, easy reading. |

Ready to be asked? Try `avocado.jpg`: the AI is only 9% sure and picks nothing for you. That is why the person confirms.

## How we answered the lecturer's comments

| Comment | What we did |
|---|---|
| 1. Real names, no fake data | Five real cooks, each with a source link. Real recipes (Wikibooks), real prices (World Food Programme). Dish pictures are made by AI and say so; cooks have no pictures, because drawing real people would be fake. No invented users, ratings or reviews. |
| 2. Common words | Plain English. Wrong or unclear dish names were replaced by simple ones. |
| 3. Easy to use | Five tabs, big buttons, smooth moves between screens, large text, dark screen, three languages. |
| 4. AI drives it | Photo, chat, prices, suggestions, week plan and shopping list. |
| 5. Train and test a model | Six models trained and tested on data they never saw (below). |

## The AI models and their test results

| Model | Trained on | Test result | Simplest rule |
|---|---|---|---|
| Food photo | 1,776 real phone photos (Grocery Store Dataset), on top of a public network (MobileNetV4) | 78% right, 94% in top 3 (1,704 unseen photos) | 16% |
| Price | 87,053 real prices (World Food Programme) | 8.03% error (2,906 later prices) | 8.14% |
| Chat | 286 phrases written by our team, 3 languages | 66% meaning, 96% language (5-fold test) | 8%, 33% |
| Mood | 185,309 real recipes and their tags (Food.com) | 0.78 average score on 46,327 unseen recipes (high protein 0.93, quick 0.88, fresh 0.87, family 0.76, party 0.71, comfort 0.68, low cost 0.66) | 0.50 |
| Cooking time | same recipes | typical error 10 minutes | 20 minutes |
| Taste | 516,518 real ratings | finds a dish the person liked in its top 10 of 100 for 20% of 4,000 people | 10% (18% using text alone) |

Full reports: `api/reports/`. Training code: `ai/`.

**Say these limits if asked.** They are normal and show we tested honestly.
- Price: only 1.4% better than "same as last month". Prices move slowly, so that rule is hard to beat. The test year was scored twice (the first setup tied).
- Photo: knows 34 fresh foods; not cassava leaves, plantain, beans, rice, meat or cooked dishes.
- Chat: the phrases are ours, not from real users. The Kinyarwanda needs review by a native speaker.
- Mood, time and taste learned from Food.com, whose users are mostly North American. They are not yet measured on Rwandan users. Comfort and low cost are the weakest moods.
- The time model alone contradicted some recipes (it said 40 minutes for isombe, whose steps simmer for one hour). A rule now stops an estimate from being shorter than the written steps, and shows soaking time.
- Suggestions combine the mood and taste models with a rule that counts matching ingredients. Allergy filtering is only a rule, on purpose.
- Dish pictures are AI-made. They are not photos of these recipes, and a dish may look different.
- Costs say "at least" because surveys do not cover most vegetables. The main Kigali markets have not been surveyed since 2015, so the markets shown are in other districts.

## Not real yet

- SMS codes and Mobile Money: test mode, clearly labelled. No money moves. Login codes are shown on screen; they
  work 5 minutes, once, with 60 seconds between codes and at most 3 per number in 15 minutes (10 a day). Sending them
  by SMS is built for InTouchSMS (a Rwandan company) but switched off: it needs an account, credits and an approved
  sender name, and every SMS costs money. See `CLAUDE.md` (environment variables).
- The cooks are listed from public sources. They are **not** partners and have not agreed to anything.
- The phone app runs in the browser and can be installed from it (a PWA: Me > Install the app, or Add to Home Screen
  on an iPhone). Installing and the camera on a phone need HTTPS, so on a phone it needs a tunnel; see `DEMO.md`.
- Market sellers: none are real yet. The marketplace demo uses sample sellers, shops, products and prices, all
  marked Demo; the shops ("Demo Kigali Kitchen Supplies"…) are made up, not registered businesses.
- Deliveries: no courier company is connected. Riders and delivery companies in the demo are made up and labelled
  simulated.
- The design follows the first Figma file: its screens, order, colours and flow. Figma did not let us read exact details, photos or the Make prototype, so it is not pixel-perfect. Invented facts in the design were replaced by true ones. Video lessons and voice control are not built.

## Daily meals and Rwanda prices (2026-12-22)

**My plan** now gives every day a **breakfast, a lunch and a dinner** (Ifunguro rya mu gitondo / rya saa sita / rya
nimugoroba; Petit-déjeuner / Déjeuner / Dîner) for the number of people in Me, inside a daily budget (the weekly
budget / 7 unless set). Each meal shows what it is worth, what is left **to buy** after the food at home, the cost per
person, the time and the people it serves. Tap a meal to see every ingredient with its amount, what is at home, its
price and **where that price comes from** (kind, market, date). The day adds up the three meals (and says how much of
the budget is left or over); the week adds up the days. One meal can be swapped, or one day made again, without
touching the rest. The shopping list (per day or per week) adds up each food across meals, takes off what is at home
(Food at home now takes an amount, like "500 g"), shows the price source and the sellers who sell it, and fills the
marketplace basket. Nothing is ordered or paid from the plan.

**Where prices come from, honestly.** Every price is labelled: *Seller price*, *Checked at the market* (an admin
entered it, verified or not), *Published report*, *Reference estimate*, *Demo sample price* or *Historical survey* (the
World Food Programme's monthly survey, outside Kigali, never called current). The newest wins. Rwanda has no open
live price feed: e-Soko (MINAGRI) and the IFPRI monitor need permission, so they are not connected. The only recent
published figures Yumodi could read are in `api/data/reference_prices.json` (AGRA Food Security Monitor, August 2026:
rice and beans; The New Times, 14 April 2026: maize flour, rice by the bag, meat, tilapia, cooking oil, oranges,
mangoes), each with its link and exact wording, marked "not verified". A food with no price is shown as **No price
yet** and the meal says its estimate is incomplete; no price is ever made up. Admins add checked prices (one at a
time or by CSV, with duplicate protection), import the published ones, and see which foods have no price, only the
past survey, or an outdated one (admin > Prices).

## Marketplace, sellers and cooks

The app now also lets people buy what a recipe is missing from market sellers in Kimironko, Nyabugogo and
Nyarugenge: a basket priced across sellers, "Where should I buy?" per market, orders the seller sees in the app (and
a WhatsApp click-to-chat link, no bot, when the seller chose to show their number), order steps, payments recorded by
the seller and shown as "Paid (seller confirmed)" (Yumodi moves no money; test mode is a simulated confirmation), and
numbered invoice and receipt PDFs. Sellers register in the app and stay hidden until an admin
verifies them. Cooks can post their own recipes and answer reviews. The admin dashboard has new sections for all of
this, a complaints inbox, an audit log and a Marketplace PDF report with both logos and signatories.

**Shop (2026-12-22).** Sellers can also sell products beyond the 66 AI foods: pots, knives, plates, storage boxes,
appliances, cleaning things, and packed food (rice by the bag, oil by the bottle). Each product has sizes, colours or
packs with their own price and stock. Buyers browse 12 categories, search, filter by seller and price, compare the
same product at other sellers and visit each seller's shop page (location, hours, delivery or pickup). One checkout
holds foods and products from several sellers and makes one order per seller. Stock goes down when the seller
confirms and comes back if the order is cancelled. In test mode, MTN and Airtel open a **simulated** payment screen
(success or failure; no money moves, no PIN), and a delivery can go through a (made-up) rider: assigned, picked up,
in transit, delivered. Admin > Shop shows products, stock, deliveries, payments and customers, with simulated money
apart from real money. Admin > Prices keeps an append-only price history (WFP months as historical, checked market
prices with source and date, demo prices marked Demo).

**Honesty of data.** The normal database (`run-demo.bat`) has no invented sellers, prices, orders or reviews: they
appear only when real people add them. For the presentation, `run-market-demo.bat` starts a **separate** database
filled with sample data, and every sample seller, order, price, recipe, review and complaint says **Demo**. See
`DEMO.md` for the demo path, logins and phone setup.

## Activity reports

Yumodi records what people do (joining, logging in, unlocking recipes, asking the chat, payments and weekly
passes) once it has succeeded. The chat keeps only the language and the topic, never the message.

- **My activity**: everyone sees their own history in the app, under the person icon > *My activity*, and can
  download it as a PDF report (**Export PDF**).
- **Admin dashboard**: http://127.0.0.1:8000/admin (or the port shown in the black window). It shows numbers,
  charts and a list for any dates, with filters, search, and CSV and PDF downloads. Phone numbers are partly hidden.
  PDF reports are made fresh on each download and never stored. One PDF holds up to 5,000 activities; a bigger
  report asks for a shorter period instead of leaving records out.

To make someone an admin, they log in to the app once, then in the `api` folder:

```
..\ai\.venv\Scripts\python -m yumodi.grant 0781234567           make an admin
..\ai\.venv\Scripts\python -m yumodi.grant 0781234567 --remove   back to a normal account
..\ai\.venv\Scripts\python -m yumodi.grant --list                show the admins
```

Then they open *Me* in the app and tap **Admin dashboard**. The server checks the role on every request.

Tracking started when this feature was added, so older logins, chats and credit use are not in the reports.
Accounts, unlocks and payments were always kept, so those numbers cover all time. The dashboard marks each number
with where it comes from. Payments made in test mode are never counted as revenue.

## Folders

```
run-demo.bat     starts everything
api/yumodi/      the server: account.py, food.py, ai.py, db.py, activity.py + reports.py (activity reports),
                 grant.py (admin rights)
api/static/      landing.html, app.html + app.js (the phone app), admin.html (admin dashboard), style.css, photos
api/data/        recipes, foods, prices, cooks
api/models/      trained models
api/reports/     test results
api/tests/       automatic tests
ai/              code that trains and tests the models
```

Run the tests: `cd api`, then once `..\ai\.venv\Scripts\python -m pip install pytest httpx pypdf`, then
`..\ai\.venv\Scripts\python -m pytest -q`

Navigation in a real browser (Back, Forward, refresh, links, login return, phone size), with Node.js 22 or newer and
Edge or Chrome. It makes its own test accounts, so start a second server on a throwaway database first (in `api`):

```
set DATABASE_URL=sqlite:///%TEMP%\nav-test.db
set YUMODI_ENV=dev
..\ai\.venv\Scripts\python -m uvicorn yumodi.main:app --port 8002
```

Then, in another window in `api`:
`node tests\browser\navigation.mjs "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" http://127.0.0.1:8002`.
It asks for 4 login codes; the server allows 5 a minute, so wait a minute between runs.

## Set up on another computer

Install Python 3.12, then in this folder:

```
py -3.12 -m venv ai\.venv
ai\.venv\Scripts\python -m pip install -r api\requirements.txt
```

Then double-click `run-demo.bat`. Bring `demo-photos/` by USB: it is not in Git because we did not confirm the licence of those photos.

## Credits

Recipes: Wikibooks writers, CC BY-SA 4.0 (each recipe links to its page). Prices: WFP via HDX, CC BY-IGO.
Dish pictures: made by AI (FLUX.1 schnell and Stable Diffusion, through the AI Horde) and marked as AI. Photo data: Klasson et al., WACV 2019.
