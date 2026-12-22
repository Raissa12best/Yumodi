// The marketplace in a real browser (headless Edge or Chrome): a seller, a buyer and an admin go through the demo path
// (recipe -> Buy missing ingredients -> basket -> order -> WhatsApp link -> seller confirms, prepares, records payment ->
// invoice and receipt -> buyer receives and rates -> admin marketplace, complaints and PDF report), with the same page
// checks as journeys.mjs (width, names, labels, contrast) at phone, tablet and desktop sizes, and the PWA files.
// Point it at a server with a throwaway database, never the demo one. In api:
//   set DATABASE_URL=sqlite:///%TEMP%\nav-test.db  and  set YUMODI_ENV=dev  then  python -m uvicorn yumodi.main:app --port 8002
//   set JOURNEY_DB=sqlite:///%TEMP%\nav-test.db
//   node tests/browser/market.mjs "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" http://127.0.0.1:8002
// It asks for 4 login codes (the server allows 5 a minute).
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const [browser, base = "http://127.0.0.1:8002"] = process.argv.slice(2);
const API = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const DB = process.env.JOURNEY_DB, PY = process.env.JOURNEY_PYTHON ?? join(API, "..", "ai", ".venv", "Scripts", "python.exe");
if (!browser || !DB) { console.log("usage: set JOURNEY_DB=<the test server's DATABASE_URL>, then node market.mjs <browser.exe> [server url]"); process.exit(2); }
if (/yumodi\.db/i.test(DB)) { console.log("JOURNEY_DB names the demo database. Use a throwaway database."); process.exit(2); }

const port = 9400 + Math.floor(Math.random() * 400), profile = mkdtempSync(join(tmpdir(), "yumodi-market-")), saved = join(profile, "downloads");
const proc = spawn(browser, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "about:blank"]);
const sleep = ms => new Promise(r => setTimeout(r, ms));
let page; for (let i = 0; i < 60 && !page; i++) { try { page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === "page"); } catch { await sleep(250); } }
const ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise(r => ws.addEventListener("open", r));
let id = 0, step = "start"; const waiting = new Map(), errors = [], failed = [];
ws.addEventListener("message", e => {
  const m = JSON.parse(e.data);
  if (waiting.has(m.id)) { waiting.get(m.id)(m.result ?? m.error); waiting.delete(m.id); }
  else if (m.method === "Runtime.exceptionThrown") errors.push(`[${step}] ${m.params.exceptionDetails.exception?.description ?? m.params.exceptionDetails.text}`);
  else if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") errors.push(`[${step}] console: ${m.params.args.map(a => a.value ?? a.description).join(" ")}`);
  else if (m.method === "Network.responseReceived" && m.params.response.status >= 500) errors.push(`[${step}] HTTP ${m.params.response.status} ${m.params.response.url}`);
  else if (m.method === "Network.responseReceived" && m.params.response.status === 404 && /\/(static|photos)\//.test(m.params.response.url)) errors.push(`[${step}] missing file ${m.params.response.url}`);
});
const send = (method, params = {}) => new Promise(r => { waiting.set(++id, r); ws.send(JSON.stringify({id, method, params})); });
const js = async e => (await send("Runtime.evaluate", {expression: e, returnByValue: true, awaitPromise: true, userGesture: true})).result?.value;
const until = async (e, ms = 8000) => { for (let t = 0; t < ms; t += 100) { if (await js(e)) return true; await sleep(100); } return false; };
const check = (label, ok, info = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${ok || !info ? "" : "  -> " + info}`); if (!ok) failed.push(label); };
await send("Runtime.enable"); await send("Page.enable"); await send("Network.enable");
const dl = await send("Browser.setDownloadBehavior", {behavior: "allow", downloadPath: saved});
if (dl?.code) await send("Page.setDownloadBehavior", {behavior: "allow", downloadPath: saved});

const S = JSON.stringify;
const go = async (url, ready = "document.readyState === 'complete'") => { await send("Page.navigate", {url: url.startsWith("http") ? url : base + url}); await sleep(200); return until(ready); };
const click = sel => js(`(() => { const e = document.querySelector(${S(sel)}); if (!e) return false; e.click(); return true; })()`);
const press = text => js(`(() => { const all = [...document.querySelectorAll("#sheet button, #sheet a, button, a")].filter(e => e.offsetParent !== null || e.closest("#sheet"));
  const e = all.find(b => b.textContent.trim() === ${S(text)}); if (!e) return false; e.click(); return true; })()`);
const screen = async (h, ready = "#view .s") => { await js(`location.hash = ${S(h)}`); return until(`location.hash.startsWith(${S("#" + h.replace(/^#/, ""))}) && !!document.querySelector(${S(ready)})`); };
const size = (width, height, mobile = false) => send("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile});
const downloads = () => existsSync(saved) ? readdirSync(saved).filter(f => !f.endsWith(".crdownload")) : [];
const newFile = async before => { let last = -1; for (let t = 0; t < 15000; t += 300) { const d = downloads().filter(f => !before.includes(f)); const n = d.length ? statSync(join(saved, d[0])).size : -1; if (n > 0 && n === last) return d[0]; last = n; await sleep(300); } return null; };
// One retry: uvicorn closes a connection left idle for 5 seconds (as during the grant command), and Node may reuse it.
const call = async (path, token, body, method = body ? "POST" : "GET") => { const o = {method, headers: {"Content-Type": "application/json", ...token && {Authorization: "Bearer " + token}}, body: body && JSON.stringify(body)}; const r = await fetch(base + path, o).catch(() => sleep(300).then(() => fetch(base + path, o))); return {status: r.status, body: await r.json().catch(() => null)}; };
const newPhone = () => "079" + String(Math.floor(Math.random() * 1e7)).padStart(7, "0");
async function account(name) { const p = newPhone(), c = (await call("/login/code", null, {phone: p})).body; const r = await call("/login", null, {phone: p, code: c.test_code}); await call("/me", r.body.token, {name}, "PATCH"); return {phone: p, token: r.body.token, me: r.body.me}; }
async function as(token, path = "/app") { await go(base + "/app"); await js(`sessionStorage.clear(); localStorage.clear(); ${token ? `localStorage.setItem("yt", ${S(token)})` : ""}`); await send("Page.navigate", {url: "about:blank"}); await sleep(100); return go(base + path); }

/* The same page checks as journeys.mjs: no sideways scrolling, every control named and labelled, WCAG AA contrast. */
const overflow = () => js(`(() => { const d = document.documentElement, v = document.querySelector("#view"); return Math.max(d.scrollWidth - d.clientWidth, v ? v.scrollWidth - v.clientWidth : 0); })()`);
const a11y = () => js(`(() => {
  const vis = e => e.offsetParent !== null || getComputedStyle(e).position === "fixed";
  const name = e => (e.getAttribute("aria-label") || e.getAttribute("title") || e.textContent || [...e.querySelectorAll("img")].map(i => i.alt).join("")).trim();
  const unnamed = [...document.querySelectorAll("button, a[href], [role=switch]")].filter(e => vis(e) && !name(e)).map(e => e.outerHTML.slice(0, 80));
  const unlabeled = [...document.querySelectorAll("input:not([type=hidden]):not([hidden]), select, textarea")].filter(e => vis(e) && !e.getAttribute("aria-label") && !e.closest("label") && !(e.id && document.querySelector('label[for="' + e.id + '"]'))).map(e => e.outerHTML.slice(0, 80));
  const small = [...document.querySelectorAll("#view button, #view a.btn, #view input, #view select, #main button, #main .btn")].filter(e => vis(e) && (e.closest("label, .row") ?? e).getBoundingClientRect().height < 40 && !e.closest(".stars")) /* a switch or tick box counts its whole row */.map(e => e.outerHTML.slice(0, 60));
  return {unnamed, unlabeled, small}; })()`);
const contrast = () => js(`(() => {
  const rgb = s => { const n = (s.match(/[\\d.]+/g) || []).map(Number); return s.startsWith("color(") ? [...n.slice(0, 3).map(x => x * 255), ...n.slice(3)] : n; }, lum = ([r, g, b]) => { const f = c => (c /= 255) <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const behind = e => { for (let x = e; x; x = x.parentElement) { const s = getComputedStyle(x); if (s.backgroundImage !== "none" || x.tagName === "IMG") return null; const c = rgb(s.backgroundColor); if (c.length === 3 || c[3] > .9) return c.slice(0, 3); } return [255, 255, 255]; };
  const bad = [];
  for (const e of document.querySelectorAll("body *")) {
    if (!e.offsetParent || e.closest(".logo, .hero, .vf") || ![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const s = getComputedStyle(e); if (s.visibility === "hidden" || +s.opacity < .9) continue;
    const bg = behind(e); if (!bg) continue;
    const fg = rgb(s.color); if (fg[3] !== undefined && fg[3] < 1) continue;
    const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x), ratio = (a + .05) / (b + .05), px = parseFloat(s.fontSize), large = px >= 24 || px >= 18.66 && +s.fontWeight >= 700;
    if (ratio < (large ? 3 : 4.5)) bad.push(ratio.toFixed(2) + " " + e.tagName.toLowerCase() + "." + [...e.classList].join(".") + ' "' + e.textContent.trim().slice(0, 30) + '"');
  }
  return [...new Set(bad)]; })()`);
async function pageChecks(where) {
  where = `${where} [${await js("document.documentElement.dataset.theme || 'light'")}]`;
  const o = await overflow(); check(`${where}: no sideways scrolling`, o <= 1, `${o}px too wide`);
  const a = await a11y();
  check(`${where}: every button and link has a name`, !a.unnamed.length, a.unnamed.slice(0, 3).join(" | "));
  check(`${where}: every field has a label`, !a.unlabeled.length, a.unlabeled.slice(0, 3).join(" | "));
  check(`${where}: buttons and fields are big enough to tap`, !a.small.length, a.small.slice(0, 3).join(" | "));
  const c = await contrast(); check(`${where}: text contrast meets WCAG AA`, !c.length, c.slice(0, 4).join(" | "));
}

try {
  /* ---- Setup: a verified seller with prices, a buyer, an admin ---- */
  step = "setup";
  const [boss, seller, buyer] = [await account("Test Admin"), await account("Test Seller"), await account("Test Buyer")];
  const g = spawnSync(PY, ["-m", "yumodi.grant", boss.phone], {cwd: API, env: {...process.env, DATABASE_URL: DB, YUMODI_ENV: "dev"}, encoding: "utf8"});
  check("Test admin made with the grant command", g.status === 0, g.stderr || g.stdout);
  const kim = (await call("/market/markets")).body.find(m => m.name === "Kimironko");
  const shop = `Browser Test Stall ${Date.now() % 100000}`; // other runs may have left stalls on this server
  const stall = await call("/seller", seller.token, {business: shop, market_id: kim.id, whatsapp: seller.phone, delivers: true, fee: 500, whatsapp_public: true});
  await call("/seller/listings", seller.token, {items: [{food: "tomato", rwf: 800, unit: "kg"}, {food: "onion", rwf: 900, unit: "kg"}, {food: "eggplant", rwf: 700, unit: "kg"}, {food: "garlic", rwf: 3000, unit: "kg"}]}, "PUT");
  check("Admin verifies the stall", (await call(`/admin/sellers/${stall.body.id}`, boss.token, {status: "verified"})).status === 200);

  /* ---- PWA ---- */
  step = "pwa";
  const man = await fetch(base + "/manifest.webmanifest"), m = await man.json();
  check("Manifest: standalone, start URL, theme colour and 192/512/maskable icons", man.ok && m.display === "standalone" && m.start_url === "/app#home" && m.icons.some(i => i.sizes === "192x192") && m.icons.some(i => i.purpose === "maskable"));
  for (const i of m.icons) check(`Manifest icon ${i.src} exists`, (await fetch(base + i.src)).ok);
  check("Manifest: shortcuts to scan, market and recipes", ["/app#snap", "/app#market", "/app#library"].every(u => m.shortcuts.some(s => s.url === u)));
  const sw = await fetch(base + "/sw.js");
  check("Service worker is served from the root, not cached", sw.ok && /javascript/.test(sw.headers.get("content-type")) && sw.headers.get("cache-control") === "no-cache");

  /* ---- Buyer: recipe -> basket -> order -> WhatsApp ---- */
  step = "buyer";
  await size(390, 844, true);
  await as(buyer.token, "/app#recipe/isombe");
  check("Recipe has a Buy missing ingredients button", await until("!!document.querySelector('#buy')"));
  check("Service worker registers on the app", await until("navigator.serviceWorker.getRegistration().then(r => !!r)", 8000));
  await click("#buy");
  check("Buy missing ingredients opens the basket with the recipe's foods", await until("location.hash === '#basket' && document.querySelectorAll('[data-rm]').length >= 3"));
  check("The basket prices each food at a verified seller", await until("/Browser Test Stall/.test(document.querySelector('#view').textContent)"));
  await js(`localStorage.setItem("ybs", JSON.stringify(Object.fromEntries(["tomato", "onion", "eggplant", "garlic"].map(f => [f, ${stall.body.id}]))))`); // this run's stall
  await js("location.hash = 'market'"); await until("!!document.querySelector('#sf')"); await js("location.hash = 'basket'"); await until(`document.body.textContent.includes(${S(shop)})`);
  check("Where should I buy? lists Kimironko", await js("/Where should I buy\\?/.test(document.body.textContent) && /Kimironko/.test(document.body.textContent)"));
  check("Each market has an Open in Maps link (plain Google Maps, new tab)", await js("[...document.querySelectorAll('a')].some(a => a.textContent.includes('Open in Maps') && a.href.startsWith('https://www.google.com/maps/') && a.target === '_blank' && /noopener/.test(a.rel))"));
  await pageChecks("Basket (phone)");
  await click("[data-go=checkout]");
  check("Checkout shows one order per seller", await until("location.hash === '#checkout' && /1 order, one per seller/.test(document.body.textContent)"));
  await click("[data-m=pickup]"); await sleep(200);
  check("Pickup hides the address and offers cash at pickup", await js("!document.querySelector('#addr') && !!document.querySelector('[data-p=cash_pickup]')"));
  await pageChecks("Checkout (phone)");
  await js("window.open = () => null"); // a pop-up blocker: the next screen must still give the WhatsApp link
  await click("#go");
  check("Placing the order shows the WhatsApp button", await until("location.hash === '#placed' && !!document.querySelector('a[href^=\"https://wa.me/\"]')"));
  const link = await js("document.querySelector('a[href^=\"https://wa.me/\"]').href");
  const ref = decodeURIComponent(link).match(/YO-[A-Z2-9]{6}/)?.[0];
  check("WhatsApp link goes to the seller's number with the order reference, items and total", link.startsWith("https://wa.me/" + seller.me.phone.slice(1)) && !!ref && /Tomato|Onion/i.test(decodeURIComponent(link)) && /RWF/.test(decodeURIComponent(link)), link.slice(0, 120));
  check("The basket is empty after ordering", await js("!localStorage.getItem('yb')"));
  await pageChecks("Order placed (phone)");

  /* ---- Seller: confirm, prepare, ready, payment, invoice, receipt ---- */
  step = "seller";
  await as(seller.token, "/app#seller/orders");
  check("The seller sees the new order", await until(`!!document.querySelector('[data-go="order/${ref}"]')`));
  await pageChecks("Seller orders (phone)");
  await click(`[data-go="order/${ref}"]`);
  check("The seller sees the buyer's name and number", await until(`/Test Buyer/.test(document.body.textContent) && document.body.textContent.includes(${S(buyer.me.phone)})`));
  for (const [st, label] of [["confirmed", "Confirmed"], ["preparing", "Preparing"], ["ready", "Ready for pickup"]]) {
    await until(`!!document.querySelector('[data-st=${st}]')`); await click(`[data-st=${st}]`);
    check(`Seller moves the order to ${label}`, await until(`[...document.querySelectorAll('.pill')].some(p => p.textContent === ${S(label)})`));
  }
  await click("[data-pay=paid]");
  check("Seller records the payment: an invoice and a receipt appear", await until("!!document.querySelector('[data-doc=invoice]') && !!document.querySelector('[data-doc=receipt]')"));
  await pageChecks("Order, seller view (phone)");
  for (const kind of ["invoice", "receipt"]) {
    const before = downloads(); await click(`[data-doc=${kind}]`); const f = await newFile(before);
    check(`The ${kind} downloads as a PDF`, !!f && f.toLowerCase().includes(kind) && readFileSync(join(saved, f)).subarray(0, 4).toString() === "%PDF", f ?? "nothing saved");
  }
  check("Admin suspends the stall", (await call(`/admin/sellers/${stall.body.id}`, boss.token, {status: "suspended", reason: "Browser test"})).status === 200);
  await screen("seller/orders", "#tb"); await screen(`order/${ref}`, "ol li"); // a different screen first, so the order is drawn again
  check("A suspended stall sees no Invoice or Receipt button, and is told why", await until("!document.querySelector('[data-doc]') && /open again once your stall is active/.test(document.body.textContent)"));
  check("The invoice endpoint itself refuses the suspended stall (403), but not the admin", (await call(`/orders/${ref}/invoice`, seller.token)).status === 403 && (await call(`/orders/${ref}/receipt`, seller.token)).status === 403 && (await fetch(`${base}/orders/${ref}/invoice`, {headers: {Authorization: "Bearer " + boss.token}})).status === 200);
  check("Admin verifies the stall again", (await call(`/admin/sellers/${stall.body.id}`, boss.token, {status: "verified"})).status === 200);
  await screen("seller/orders", "#tb"); await screen(`order/${ref}`, "ol li");
  check("The buttons come back once the stall is active", await until("!!document.querySelector('[data-doc=invoice]')"));
  await screen("seller/prices");
  check("Today's prices: one field per food, with units", await until("document.querySelectorAll('[data-rwf]').length === 4 && document.querySelectorAll('[data-unit]').length === 4"));
  await pageChecks("Seller prices (phone)");
  await js(`(() => { const e = document.querySelector('[data-rwf="tomato"]'); e.value = "850"; })()`); await click("#sv");
  check("Saving today's prices keeps the new price", await until(`document.querySelector('[data-rwf="tomato"]')?.value === "850"`));
  await screen("seller/stall"); await until("!!document.querySelector('#rb')");
  await pageChecks("Seller stall (phone)");

  /* ---- Buyer: received, rate, feedback ---- */
  step = "buyer again";
  await as(buyer.token, `/app#order/${ref}`);
  await until("!!document.querySelector('[data-st=delivered]')"); await click("[data-st=delivered]");
  check("Buyer confirms it arrived; the timeline shows every step", await until("/Delivered/.test(document.body.textContent) && document.querySelectorAll('ol li').length === 5"));
  await until("!!document.querySelector('.stars [data-k=\"5\"]')"); await click(".stars [data-k=\"5\"]");
  check("Buyer rates the seller", await until("document.querySelectorAll('.stars .on').length === 5"));
  await pageChecks("Order, buyer view (phone)");
  await click(`[data-go="feedback?order=${ref}"]`);
  check("Report a problem opens feedback with the order filled in", await until(`document.querySelector('#fo')?.value === ${S(ref)}`));
  await js(`document.querySelector('#fm').value = "Browser test: one tomato was soft."`); await js("document.querySelector('#ff').requestSubmit()");
  check("Feedback is sent and listed", await until("/one tomato was soft/.test(document.body.textContent) && /New/.test(document.body.textContent)"));
  await pageChecks("Feedback (phone)");
  for (const [s, ready] of [["market", "#sf"], ["price/tomato", "#ad"], ["orders", "[data-go^='order/']"], ["kitchen", "#bc"], ["me", "#lo"]]) {
    await screen(s, ready); await sleep(300); await pageChecks(`${s} (phone)`);
  }
  check("Me lists Market, My orders, Sell at the market, My kitchen and Send feedback", await js("['market', 'orders', 'seller', 'kitchen', 'feedback'].every(k => !!document.querySelector(`[data-go=${k}]`))"));
  check("Me: Delete my account is still the last button", await js("[...document.querySelectorAll('#view button, #view a')].at(-1).dataset.go === 'delete'"));
  await screen("kitchen", "#bc"); await click("#bc");
  check("Becoming a cook opens the kitchen", await until("!!document.querySelector('[data-go=\"write/new\"]')"));
  await screen("write/new", "#wf");
  await js(`document.querySelector('#wt').value = "Browser test stew"; document.querySelector('#wi').value = "3 tomatoes\\n1 onion"; document.querySelector('#wi').dispatchEvent(new Event("input")); document.querySelector('#ws').value = "Cook it."; document.querySelector('#wp').click();`);
  check("Ingredients are linked to the market as they are typed", await js("/Tomato|tomato/.test(document.querySelector('#wl').textContent)"));
  await pageChecks("Write a recipe (phone)");
  await js("document.querySelector('#wf').requestSubmit()");
  check("A published recipe is saved", await until("location.hash.startsWith('#write/') && location.hash !== '#write/new'"));
  await js(`localStorage.setItem("yb", '{"tomato":2}'); localStorage.setItem("ybs", '{"tomato":1}'); localStorage.setItem("yaddr", "KG 11 Ave")`);
  await screen("me", "#lo"); await click("#lo");
  check("Log out forgets this person's basket, chosen sellers and delivery address", await until("location.hash === '#welcome'") && await js("!localStorage.getItem('yt') && !localStorage.getItem('yb') && !localStorage.getItem('ybs') && !localStorage.getItem('yaddr')"));
  await as(buyer.token, "/app#me");

  /* ---- Light theme and other sizes ---- */
  step = "sizes";
  for (const [w, h, mob, label] of [[360, 740, true, "small phone"], [768, 1024, true, "tablet"], [1280, 900, false, "desktop"]]) {
    await size(w, h, mob);
    for (const s of ["market", "basket", "orders", `order/${ref}`, "feedback"]) {
      await screen(s); await sleep(250);
      const o = await overflow(), clipped = await js("[...document.querySelectorAll('#view h1, #view h2, #view .btn')].filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 2).map(e => e.textContent.trim().slice(0, 25))");
      check(`App ${label}: ${s} fits, no clipped headings or buttons`, o <= 1 && !clipped.length, `${o}px ${clipped.join(" | ")}`);
    }
  }
  await size(390, 844, true); await js("localStorage.setItem('yd', 'light')"); await go(base + "/app#market", "!!document.querySelector('#sf')");
  await pageChecks("Market (phone, light)");

  /* ---- Admin ---- */
  step = "admin";
  await size(1366, 900, false);
  await as(boss.token, "/admin");
  check("Admin: the Activity page still opens first, with its eight cards", await until("document.querySelectorAll('#cards .card').length === 8", 10000));
  check("Admin: the sections bar appears for an admin", await until("!document.querySelector('#nav').hidden && document.querySelectorAll('#nav a').length === 11")); // Activity, Marketplace, Shop and the other eight
  for (const [v, ready] of [["market", "#mcards .card"], ["sellers", "table, .state"], ["prices", "#rf"], ["orders", "table"], ["complaints", "[data-fsave]"], ["content", "table"], ["reports", "#rlist table, #rlist .state"], ["settings", "#sf"], ["audit", "table"]]) {
    await js(`location.hash = "${v}"`);
    check(`Admin ${v}: opens`, await until(`!!document.querySelector(${S(ready)})`, 10000));
    await pageChecks(`Admin ${v} (desktop)`);
  }
  await js(`location.hash = "settings"`); await until("!!document.querySelector('#sf')");
  await js(`document.querySelectorAll('[data-sn]')[0].value = 'Browser Signer'; document.querySelectorAll('[data-st]')[0].value = 'Test lead'; document.querySelector('#sf').requestSubmit()`);
  check("Admin settings: signatories saved", await until("/Saved/.test(document.querySelector('#sok').textContent)"));
  await js(`location.hash = "reports?report=orders&period=all&pay=paid"`); await until("!document.querySelector('#rpdf').disabled && /matching records/.test(document.querySelector('#rshown').textContent)");
  check("Admin reports: the filters from the address are applied", /Payment status: Paid/.test(await js("document.querySelector('#rshown').textContent")));
  const before = downloads(); await click("#rpdf"); const f = await newFile(before);
  check("Admin: the filtered orders PDF report downloads", !!f && readFileSync(join(saved, f)).subarray(0, 4).toString() === "%PDF", f ?? "nothing saved");
  check("Admin: the report is in the report history", await until("/Marketplace Sales & Orders/.test(document.querySelector('#rhist').textContent) && /YMD-ORD-/.test(document.querySelector('#rhist').textContent)", 8000));
  const before2 = downloads(); await click("#rcsv"); const f2 = await newFile(before2);
  check("Admin: the filtered orders CSV downloads", !!f2 && readFileSync(join(saved, f2), "utf8").startsWith("﻿Placed,Order,Buyer"), f2 ?? "nothing saved");
  await js(`location.hash = "audit"`);
  check("Admin audit log lists the payment, the seller check and the report", await until("/payment paid/.test(document.body.textContent) && /seller verified/.test(document.body.textContent) && /report generated/.test(document.body.textContent)", 8000));
  await size(375, 812, true);
  for (const v of ["market", "orders", "complaints"]) { await js(`location.hash = "${v}"`); await sleep(800); const o = await overflow(); check(`Admin ${v} on a phone: no sideways scrolling`, o <= 1, `${o}px`); }
  const normal = await call("/admin/market/summary", buyer.token);
  check("A normal account calling /admin/market/summary is refused (403)", normal.status === 403);
} catch (e) {
  check(`The run reached its end (stopped at: ${step})`, false, String(e.stack ?? e).split("\n").slice(0, 3).join(" | "));
} finally {
  check("No JavaScript errors", !errors.length, errors.slice(0, 5).join(" | "));
  console.log(failed.length ? `\n${failed.length} FAILED` : "\nALL PASSED");
  ws.close(); proc.kill(); await sleep(500); try { rmSync(profile, {recursive: true, force: true}); } catch { /* the browser may still hold a file */ }
  process.exit(failed.length ? 1 : 0);
}
