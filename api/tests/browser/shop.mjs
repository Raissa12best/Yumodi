// The showcase journey on the DEMO database, in a real browser (headless Edge or Chrome): a demo buyer browses and
// filters the shop, picks a pot size and a food from another seller, checks out (one order per seller), pays with the
// simulated Mobile Money screen (a failure, then a success), the kitchen seller confirms (stock goes down), assigns a
// simulated rider and sends it, the buyer confirms delivery, the demo seller sees the food order and the demo admin sees
// it all in Admin > Shop, Prices and Orders. Plus stock, repeat and hidden-stall refusals, and page checks at phone and
// desktop size. It needs a server on a database made by yumodi.demo, never the real one. In api:
//   set DATABASE_URL=sqlite:///%TEMP%\shop-demo.db  and  set YUMODI_ENV=dev
//   ..\ai\.venv\Scripts\python -m yumodi.demo --reset
//   ..\ai\.venv\Scripts\python -m uvicorn yumodi.main:app --port 8003
//   node tests/browser/shop.mjs "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" http://127.0.0.1:8003
// It asks for 4 login codes (the server allows 5 a minute) and changes the demo data (orders, stock), so reset after.
import { spawn } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
const [browser, base = "http://127.0.0.1:8003"] = process.argv.slice(2);
if (!browser) { console.log("usage: node shop.mjs <browser.exe> [server url of a demo-database server]"); process.exit(2); }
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

async function demoLogin(local) { const c = (await call("/login/code", null, {phone: local})).body; const r = await call("/login", null, {phone: local, code: c?.test_code}); return {phone: local, token: r.body?.token, me: r.body?.me}; }

try {
  /* ---- 1. The demo server, its notice and the demo logins ---- */
  step = "setup";
  const info = (await call("/shop/info")).body;
  check("The server uses a demo database (shown as demonstration mode)", info?.demo === true && info.test === true);
  if (!info?.demo) throw new Error("Start the server on a database made by python -m yumodi.demo");
  const [buyer, seller, kitchen, boss] = [await demoLogin("0780000001"), await demoLogin("0780000003"), await demoLogin("0780000005"), await demoLogin("0780000004")];
  check("The four demo accounts log in with the code shown on screen (no SMS)", [buyer, seller, kitchen, boss].every(a => a.token));

  /* ---- 2-3. Browse, search and filter the catalogue ---- */
  step = "browse";
  await size(390, 844, true);
  await as(buyer.token, "/app#goods");
  await until(`document.querySelectorAll(".pcard").length > 0`);
  check("The DEMONSTRATION MODE notice is on the screen", await js(`/Demonstration mode/.test(document.querySelector("#demo-banner")?.textContent ?? "")`));
  check("The shop shows at least 40 products", await js(`document.querySelectorAll(".pcard").length >= 40`), String(await js(`document.querySelectorAll(".pcard").length`)));
  check("Food and kitchen categories are offered", await js(`["Pots and pans", "Kitchen appliances", "Cereals and grains", "Vegetables and fruits"].every(n => [...document.querySelectorAll("[data-cat]")].some(b => b.textContent === n))`));
  await pageChecks("Shop (phone)");
  await js(`document.querySelector("#pq").value = "cooking pot"; document.querySelector("#pf").requestSubmit()`);
  await until(`location.hash.includes("q=cooking") && document.querySelectorAll(".pcard").length > 0`);
  check("Searching 'cooking pot' finds the aluminium pot", await js(`[...document.querySelectorAll(".pcard")].some(c => c.textContent.includes("Aluminium cooking pot"))`));
  await js(`location.hash = "goods?c=appliances&hi=30000"`); await until(`location.hash.includes("appliances") && !!document.querySelector("#pq")`); await sleep(400);
  check("Filtering appliances under 30,000 RWF shows only cheap appliances", await js(`[...document.querySelectorAll(".pcard")].length > 0 && [...document.querySelectorAll(".pcard")].every(c => !/Microwave|Rice cooker/.test(c.textContent))`));

  /* ---- 4-6. A kitchen product with a variant, then a food from another seller ---- */
  step = "product";
  const pot = (await call("/shop/products?q=Aluminium cooking pot")).body[0], tomato = (await call("/shop/products?q=Tomatoes")).body.find(p => p.seller.business === "Demo Kimironko Fresh Stall");
  check("The pot and the tomatoes come from two different sellers", pot && tomato && pot.seller.id !== tomato.seller.id);
  await screen(`product/${pot.id}`, "#add");
  await pageChecks("Product (phone)");
  check("The product shows its three sizes with prices and stock", await js(`document.querySelectorAll("#vs [data-v]").length === 3 && /17,000 RWF/.test(document.querySelector("#vs").textContent)`));
  check("Other sellers' similar products are listed for comparison", await js(`/Other sellers/.test(document.querySelector("#view").textContent)`));
  const five = pot.variants.find(v => v.label === "5 litres");
  await click(`#vs [data-v="${five.id}"]`); await sleep(150);
  check("Choosing 5 litres shows its price", await js(`document.querySelector("#vp").textContent === "17,000 RWF"`));
  await click("#add"); await sleep(200);
  await screen(`product/${tomato.id}`, "#add"); await until(`document.querySelector("#view h1")?.textContent === "Tomatoes"`); await click("#add"); await sleep(200);
  check("Both products are in the phone's basket", await js(`Object.keys(JSON.parse(localStorage.getItem("yp") || "{}")).length === 2`));
  await screen(`store/${pot.seller.id}`, ".pgrid");
  await pageChecks("Storefront (phone)");
  check("The storefront shows the business, location, hours and delivery", await js(`(t => /Demo Kigali Kitchen Supplies/.test(t) && /Opening hours/.test(t) && /Nyarugenge/.test(t) && /Delivery/.test(t))(document.querySelector("#view").textContent)`));

  /* ---- 7-11. Basket, checkout, simulated payment ---- */
  step = "checkout";
  await screen("basket", "[data-go=checkout]");
  check("The basket names each item's seller", await js(`(t => t.includes("Demo Kigali Kitchen Supplies") && t.includes("Demo Kimironko Fresh Stall"))(document.querySelector("#view").textContent)`));
  await pageChecks("Basket with products (phone)");
  await click("[data-go=checkout]"); await until(`!!document.querySelector("#go")`);
  await pageChecks("Checkout (phone)");
  check("Checkout shows a simulated-payment notice", await js(`/payments are simulated and move no money/.test(document.querySelector("#co").textContent)`));
  await js(`document.querySelector("#cd").value = "Gasabo"; document.querySelector("#addr").value = "KG 11 Ave, house 7"`);
  await click(`[data-p="mtn"]`); await sleep(150);
  await js(`document.querySelector("#cd").value = "Gasabo"; document.querySelector("#addr").value = "KG 11 Ave, house 7"`);
  await click("#go");
  check("Placing the order shows one order per seller", await until(`location.hash === "#placed" && document.querySelectorAll("[data-go^='pay/']").length === 2`, 10000));
  const refs = await js(`[...document.querySelectorAll("[data-go^='pay/']")].map(b => b.dataset.go.slice(4))`);
  const orders = await Promise.all(refs.map(r => call(`/orders/${r}`, buyer.token)));
  const potRef = orders.find(o => o.body.seller.business === "Demo Kigali Kitchen Supplies").body.ref, foodRef = orders.find(o => o.body.seller.business === "Demo Kimironko Fresh Stall").body.ref;
  check("The orders keep the district, contact and products", orders.every(o => o.body.district === "Gasabo" && o.body.contact.includes("+250780000001") && o.body.demo && o.body.test));
  await click(`[data-go="pay/${potRef}"]`); await until(`!!document.querySelector("[data-sim=paid]")`);
  await pageChecks("Simulated payment (phone)");
  check("The payment screen says no money moves and asks no PIN", await js(`/No money moves, no PIN is asked/.test(document.querySelector("#view").textContent)`));
  await click("[data-sim=failed]"); await until(`/the pretend company refused it/.test(document.querySelector("#view").textContent)`);
  check("A failed simulated payment is shown and can be tried again", await js(`!!document.querySelector("[data-sim=paid]")`));
  await click("[data-sim=paid]");
  check("A successful simulated payment is confirmed", await until(`/Payment confirmed \\(simulated\\)/.test(document.querySelector("#view").textContent)`));
  await call(`/orders/${foodRef}/simulate`, buyer.token, {result: "paid"});

  /* ---- 12-15. The order and its delivery ---- */
  step = "delivery";
  await screen(`order/${potRef}`, ".pill");
  check("The order shows Paid (simulated)", await js(`/Paid \\(simulated\\)/.test(document.querySelector("#view").textContent)`));
  check("The tracking list shows the steps still to come", await js(`/Not yet/.test(document.querySelector("#view").textContent) && /Rider assigned/.test(document.querySelector("#view").textContent)`));
  const before = (await call(`/shop/products/${pot.id}`)).body.variants.find(v => v.label === "5 litres").stock;
  // The kitchen seller moves the pot order in the app: confirm, prepare, assign a rider, picked up, in transit.
  await as(kitchen.token, `/app#order/${potRef}`); await until(`!!document.querySelector("[data-st=confirmed]")`);
  check("The seller sees the receiver's name and number", await js(`/Receiver: Demo Buyer, \\+250780000001/.test(document.querySelector("#view").textContent)`));
  await click("[data-st=confirmed]"); await until(`!!document.querySelector("[data-st=preparing]")`);
  check("Confirming takes the pot out of stock", (await call(`/shop/products/${pot.id}`)).body.variants.find(v => v.label === "5 litres").stock === before - 1);
  await click("[data-st=preparing]"); await until(`!!document.querySelector("#rider")`);
  await pageChecks("Seller order, preparing (phone)");
  await click("#rider"); await until(`!!document.querySelector("#arf")`);
  await js(`document.querySelector("#arf").requestSubmit()`);
  await until(`!!document.querySelector("[data-st=picked]")`);
  check("The delivery card shows the simulated company, rider and reference", await js(`(t => /Demo Moto Express \\(simulated\\)/.test(t) && /Demo rider Eric/.test(t) && /DL-/.test(t))(document.querySelector("#view").textContent)`));
  await click("[data-st=picked]"); await until(`!!document.querySelector("[data-st=out]")`);
  await click("[data-st=out]"); await until(`!!document.querySelector("[data-st=delivered]")`);
  await as(buyer.token, `/app#order/${potRef}`); await until(`!!document.querySelector("[data-st=delivered]")`);
  check("The buyer follows the delivery: in transit, with the rider", await js(`(t => /Out for delivery/.test(t) && /Demo rider Eric/.test(t))(document.querySelector("#view").textContent)`));
  await click("[data-st=delivered]");
  check("The buyer confirms it arrived: Delivered", await until(`/Delivered/.test(document.querySelector(".pill")?.textContent ?? "")`));

  /* ---- 16. The seller dashboard shows the food order ---- */
  step = "seller";
  await as(seller.token, "/app#seller/orders");
  check("Demo Seller sees the new food order in My orders", await until(`[...document.querySelectorAll("[data-go^='order/']")].some(b => b.dataset.go === "order/${foodRef}")`));
  await screen("seller/products", "[data-go='item/new']");
  check("The seller's Products tab lists products with stock", await js(`document.querySelectorAll("[data-stock]").length > 0`));
  await pageChecks("Seller products (phone)");

  /* ---- 17. The admin dashboard shows the demonstration transaction ---- */
  step = "admin";
  await size(1280, 900);
  await as(boss.token, "/admin#shop");
  check("Admin > Shop shows the demonstration notice and the cards", await until(`/Demonstration mode/.test(document.body.textContent) && document.querySelectorAll(".cards .card").length >= 8`));
  check("Admin > Shop lists the delivered pot order with its rider", await js(`(t => t.includes(${S(potRef)}) && t.includes("Demo rider Eric"))(document.querySelector("#main").textContent)`));
  check("Simulated money is shown apart from real money", await js(`/Simulated payments/.test(document.body.textContent) && /Paid value \\(real\\)/.test(document.body.textContent)`));
  await pageChecks("Admin shop (desktop)");
  await js(`location.hash = "prices"`); await until(`/Price history/.test(document.querySelector("#main").textContent)`);
  check("Admin > Prices shows the append-only price history with kinds", await js(`/Historical survey/.test(document.querySelector("#main").textContent) && /Published report/.test(document.querySelector("#main").textContent) && /Demo sample price/.test(document.querySelector("#main").textContent)`));
  await js(`location.hash = "orders"`); await until(`!!document.querySelector("[data-o]")`);
  check("Admin > Orders lists the new orders", await js(`document.querySelector("#main").textContent.includes(${S(foodRef)})`));

  /* ---- Refusals: stock, sellers, repeats ---- */
  step = "refusals";
  const big = (await call("/shop/products?q=Microwave")).body[0], v = big.variants[0];
  const key = `journey-${Date.now()}`, body = {lines: [{variant_id: v.id, qty: v.stock + 1, seller_id: big.seller.id}], method: "pickup", pay_mode: "cash_pickup", key};
  check("Ordering more than the stock is refused", (await call("/orders", buyer.token, body)).status === 422);
  const ok = {...body, lines: [{variant_id: v.id, qty: 1, seller_id: big.seller.id}], key: key + "b"};
  const [a, b] = [await call("/orders", buyer.token, ok), await call("/orders", buyer.token, ok)];
  check("The same checkout twice makes one order", a.status === 200 && b.body?.[0]?.ref === a.body?.[0]?.ref);
  const pending = (await call("/shop/sellers")).body.some(x => x.business === "Demo New Stall (waiting)");
  check("A stall waiting for its check is not shown to buyers", !pending);

  /* ---- Desktop and theme ---- */
  step = "desktop";
  await as(buyer.token, "/app#goods"); await until(`document.querySelectorAll(".pcard").length > 0`);
  await pageChecks("Shop (desktop)");
  await js(`document.documentElement.dataset.theme = "light"`); await sleep(800); // after the colour transitions
  await pageChecks("Shop (desktop)");
} catch (e) {
  check(`The run reached its end (stopped at: ${step})`, false, String(e.stack ?? e).split("\n").slice(0, 3).join(" | "));
} finally {
  check("No JavaScript errors", !errors.length, errors.slice(0, 5).join(" | "));
  console.log(failed.length ? `\n${failed.length} FAILED` : "\nALL PASSED");
  ws.close(); proc.kill(); await sleep(500); try { rmSync(profile, {recursive: true, force: true}); } catch { /* the browser may still hold a file */ }
  process.exit(failed.length ? 1 : 0);
}
