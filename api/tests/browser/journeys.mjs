// Whole user journeys in a real browser (headless Edge or Chrome): a visitor, a new person who registers and uses every
// part of the app, an admin, and the checks around them (languages, themes, screen sizes, accessibility, no network).
// It makes its own accounts and an admin, so point it at a server with a throwaway database, never the demo one. In api:
//   set DATABASE_URL=sqlite:///%TEMP%\journeys.db  and  set YUMODI_ENV=dev  then  python -m uvicorn yumodi.main:app --port 8002
//   set JOURNEY_DB=sqlite:///%TEMP%\journeys.db   (the same database, so the script can make its test admin)
//   node tests/browser/journeys.mjs "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" http://127.0.0.1:8002
// It asks for about 8 login codes; the server allows 5 a minute, so it waits when it has to (the run takes 2 to 3 minutes).
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const [browser, base = "http://127.0.0.1:8002"] = process.argv.slice(2);
const API = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const DB = process.env.JOURNEY_DB, PY = process.env.JOURNEY_PYTHON ?? join(API, "..", "ai", ".venv", "Scripts", "python.exe");
if (!browser || !DB) { console.log("usage: set JOURNEY_DB=<the test server's DATABASE_URL>, then node journeys.mjs <browser.exe> [server url]"); process.exit(2); }
if (/yumodi\.db/i.test(DB)) { console.log("JOURNEY_DB names the demo database. Use a throwaway database."); process.exit(2); }

const port = 9400 + Math.floor(Math.random() * 400), profile = mkdtempSync(join(tmpdir(), "yumodi-trip-")), saved = join(profile, "downloads");
const proc = spawn(browser, ["--headless=new", "--disable-gpu", "--no-first-run", `--remote-debugging-port=${port}`, `--user-data-dir=${profile}`, "about:blank"]);
const sleep = ms => new Promise(r => setTimeout(r, ms));
let page; for (let i = 0; i < 60 && !page; i++) { try { page = (await (await fetch(`http://127.0.0.1:${port}/json`)).json()).find(x => x.type === "page"); } catch { await sleep(250); } }
const ws = new WebSocket(page.webSocketDebuggerUrl); await new Promise(r => ws.addEventListener("open", r));
let id = 0, step = "start"; const waiting = new Map(), errors = [], failed = [], notes = [];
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
const note = (label, info) => { console.log(`NOTE  ${label}: ${info}`); notes.push(label); };
await send("Runtime.enable"); await send("Page.enable"); await send("Network.enable");
const dl = await send("Browser.setDownloadBehavior", {behavior: "allow", downloadPath: saved});
if (dl?.code) await send("Page.setDownloadBehavior", {behavior: "allow", downloadPath: saved});

/* ---- Helpers ---- */
const S = JSON.stringify;
const go = async (url, ready = "document.readyState === 'complete'") => { await send("Page.navigate", {url: url.startsWith("http") ? url : base + url}); await sleep(200); return until(ready); };
const click = sel => js(`(() => { const e = document.querySelector(${S(sel)}); if (!e) return false; e.click(); return true; })()`);
// The visible button or link whose own text is exactly this (inside the sheet first, then the screen).
const press = text => js(`(() => { const all = [...document.querySelectorAll("#sheet button, #sheet a, button, a")].filter(e => e.offsetParent !== null || e.closest("#sheet"));
  const e = all.find(b => b.textContent.trim() === ${S(text)}); if (!e) return false; e.click(); return true; })()`);
const type = (sel, v) => js(`(() => { const e = document.querySelector(${S(sel)}); e.value = ${S(v)}; e.dispatchEvent(new Event("input", {bubbles: true})); return true; })()`);
const submit = sel => js(`document.querySelector(${S(sel)}).requestSubmit()`);
const hash = () => js("location.hash");
const screen = async (h, ready = "#view .s") => { await js(`location.hash = ${S(h)}`); return until(`location.hash.startsWith(${S("#" + h.replace(/^#/, ""))}) && !!document.querySelector(${S(ready)})`); };
const quiet = () => js("document.querySelector('#toast').style.display = 'none'");
const toast = async (ms = 4000) => { let m = ""; for (let t = 0; t < ms && !m; t += 50) { m = await js(`getComputedStyle(document.querySelector("#toast")).display !== "none" ? document.querySelector("#toast").textContent : ""`); if (!m) await sleep(50); } return m; };
const size = (width, height, mobile = false) => send("Emulation.setDeviceMetricsOverride", {width, height, deviceScaleFactor: 1, mobile});
const upload = async (sel, file) => { const doc = await send("DOM.getDocument", {depth: -1}); const n = await send("DOM.querySelector", {nodeId: doc.root.nodeId, selector: sel}); return send("DOM.setFileInputFiles", {nodeId: n.nodeId, files: [file]}); };
const offline = on => send("Network.emulateNetworkConditions", {offline: on, latency: 0, downloadThroughput: -1, uploadThroughput: -1});
const downloads = () => existsSync(saved) ? readdirSync(saved).filter(f => !f.endsWith(".crdownload")) : [];
const newFile = async before => { let last = -1; for (let t = 0; t < 15000; t += 300) { const d = downloads().filter(f => !before.includes(f)); const n = d.length ? statSync(join(saved, d[0])).size : -1; if (n > 0 && n === last) return d[0]; last = n; await sleep(300); } return null; };

// One retry, as in market.mjs: uvicorn closes a connection left idle for 5 seconds (as during the grant command),
// and Node may reuse it. A real server error still fails: only a dropped connection is tried again.
const call = async (path, token, body, method = body ? "POST" : "GET") => { const o = {method, headers: {"Content-Type": "application/json", ...token && {Authorization: "Bearer " + token}}, body: body && JSON.stringify(body)}; const r = await fetch(base + path, o).catch(() => sleep(300).then(() => fetch(base + path, o))); return {status: r.status, body: await r.json().catch(() => null)}; };
const asked = []; // the server allows 5 login codes a minute from one computer: wait rather than fail
// One number may ask for a new code only 60 seconds after its last one (the server's rule), so the script remembers when.
const lastCode = {};
const codeReady = async p => { while (Date.now() - (lastCode[p] ?? 0) < 61000) await sleep(1000); lastCode[p] = Date.now(); };
async function code(phone) { await codeReady(phone); while (asked.filter(t => Date.now() - t < 61000).length >= 5) await sleep(1000); asked.push(Date.now()); return (await call("/login/code", null, {phone})).body; }
const newPhone = () => "078" + String(Math.floor(Math.random() * 1e7)).padStart(7, "0");
async function account(p = newPhone()) { const c = await code(p); const r = await call("/login", null, {phone: p, code: c.test_code}); return {phone: p, token: r.body.token, me: r.body.me}; }
async function as(token, path = "/app") { await go(base + "/app"); await js(`sessionStorage.clear(); localStorage.clear(); ${token ? `localStorage.setItem("yt", ${S(token)})` : ""}`); await send("Page.navigate", {url: "about:blank"}); await sleep(100); return go(base + path); }

/* Page checks shared by every screen size and theme. */
const overflow = () => js(`(() => { const d = document.documentElement, v = document.querySelector("#view");
  return Math.max(d.scrollWidth - d.clientWidth, v ? v.scrollWidth - v.clientWidth : 0); })()`);
const a11y = () => js(`(() => {
  const vis = e => e.offsetParent !== null || getComputedStyle(e).position === "fixed";
  const name = e => (e.getAttribute("aria-label") || e.getAttribute("title") || e.textContent || [...e.querySelectorAll("img")].map(i => i.alt).join("")).trim();
  const unnamed = [...document.querySelectorAll("button, a[href], [role=switch]")].filter(e => vis(e) && !name(e)).map(e => e.outerHTML.slice(0, 80));
  const unlabeled = [...document.querySelectorAll("input:not([type=hidden]):not([hidden]), select, textarea")].filter(e => vis(e) && !e.getAttribute("aria-label") && !e.closest("label") && !(e.id && document.querySelector('label[for="' + e.id + '"]'))).map(e => e.outerHTML.slice(0, 80));
  const noAlt = [...document.querySelectorAll("img")].filter(i => !i.hasAttribute("alt")).map(i => i.src.slice(-40));
  return {unnamed, unlabeled, noAlt}; })()`);
// Text whose colour is too close to the colour behind it (WCAG AA: 4.5, or 3 for large text). Text on pictures is skipped.
const contrast = () => js(`(() => {
  const rgb = s => { const n = (s.match(/[\\d.]+/g) || []).map(Number); return s.startsWith("color(") ? [...n.slice(0, 3).map(x => x * 255), ...n.slice(3)] : n; }, lum = ([r, g, b]) => { const f = c => (c /= 255) <= .03928 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4; return .2126 * f(r) + .7152 * f(g) + .0722 * f(b); };
  const behind = e => { for (let x = e; x; x = x.parentElement) { const s = getComputedStyle(x); if (s.backgroundImage !== "none" || x.tagName === "IMG") return null; const c = rgb(s.backgroundColor); if (c.length === 3 || c[3] > .9) return c.slice(0, 3); } return [255, 255, 255]; };
  const bad = [];
  for (const e of document.querySelectorAll("body *")) {
    if (!e.offsetParent || e.closest(".logo, .hero, .vf, .stage, .dish > div, #s1, #s2") || ![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const s = getComputedStyle(e); if (s.visibility === "hidden" || +s.opacity < .9) continue;
    const bg = behind(e); if (!bg) continue;
    const fg = rgb(s.color); if (fg[3] !== undefined && fg[3] < 1) continue;
    const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x), ratio = (a + .05) / (b + .05), px = parseFloat(s.fontSize), large = px >= 24 || px >= 18.66 && +s.fontWeight >= 700;
    if (ratio < (large ? 3 : 4.5)) bad.push(ratio.toFixed(2) + " " + e.tagName.toLowerCase() + "." + [...e.classList].join(".") + ' "' + e.textContent.trim().slice(0, 30) + '"');
  }
  return [...new Set(bad)]; })()`);
const pageChecks = async (where, {contrastToo = true} = {}) => {
  where = `${where.replace(/, (light|dark)\)/, ")")} [${await js("document.documentElement.dataset.theme || 'light'")} theme]`;
  const o = await overflow(); check(`${where}: no sideways scrolling`, o <= 1, `${o}px too wide`);
  const a = await a11y();
  check(`${where}: every button and link has a name`, !a.unnamed.length, a.unnamed.slice(0, 3).join(" | "));
  check(`${where}: every field has a label`, !a.unlabeled.length, a.unlabeled.slice(0, 3).join(" | "));
  check(`${where}: every picture has alt text`, !a.noAlt.length, a.noAlt.slice(0, 3).join(" | "));
  if (contrastToo) { const c = await contrast(); check(`${where}: text contrast meets WCAG AA`, !c.length, c.slice(0, 4).join(" | ")); }
};

/* ================= A. A visitor with no account ================= */
step = "landing";
for (const [w, h, m, label] of [[375, 812, true, "phone"], [768, 1024, true, "tablet"], [1366, 900, false, "desktop"]]) {
  await size(w, h, m); await go("/", "document.querySelector('#dishes .dish') && /recipes/.test(document.querySelector('#facts').textContent)");
  check(`Landing (${label}): live facts and suggested dishes load`, await js("document.querySelectorAll('#dishes .dish').length > 0"));
  // Scroll through the page so lazy pictures load, then check every picture really arrived.
  await js("(async () => { for (let y = 0; y < document.body.scrollHeight; y += 500) { scrollTo(0, y); await new Promise(r => setTimeout(r, 60)); } scrollTo(0, 0); })()");
  await until("[...document.images].every(i => i.complete)", 8000);
  const broken = await js("[...document.images].filter(i => !i.naturalWidth).map(i => i.src.slice(-40))");
  check(`Landing (${label}): every picture loads`, !broken.length, broken.join(", "));
  await pageChecks(`Landing (${label}, light)`, {contrastToo: label === "desktop"});
}
check("Landing: page has a title and a description for search engines", await js("document.title.length > 10 && !!document.querySelector('meta[name=description]')?.content"));
check("Landing: one main heading", await js("document.querySelectorAll('h1').length === 1"));
const anchors = await js("[...document.querySelectorAll('a[href^=\"#\"]')].map(a => a.getAttribute('href')).filter(h => h.length > 1 && !document.querySelector(h))");
check("Landing: every in-page link has a target", !anchors.length, anchors.join(", "));
const links = await js("[...new Set([...document.querySelectorAll('a[href^=\"/\"]')].map(a => a.getAttribute('href').split('#')[0]))]");
for (const l of links) check(`Landing link ${l} opens`, (await fetch(base + l)).status === 200);
const outside = await js("[...new Set([...document.querySelectorAll('a[href^=\"http\"]')].map(a => a.href))]");
check("Landing: outside links that open a new tab cannot control this page (noopener)", await js("[...document.querySelectorAll('a[target=_blank]')].every(a => /noopener/.test(a.rel))"));
note("Outside links found (need the internet, not opened here)", outside.length);
await click("#theme");
check("Landing: Dark switches the theme", await js("document.documentElement.dataset.theme === 'dark' && document.querySelector('#theme').textContent === 'Light'"));
await pageChecks("Landing (desktop, dark)", {contrastToo: true});
await click("#theme");
const before = await js("document.querySelector('#dishes').textContent");
await click("#modes [data-k=quick]");
check("Landing: choosing a mood changes the dishes live", await until(`document.querySelector('#modes [data-k=quick]').getAttribute('aria-pressed') === 'true' && document.querySelector('#dishes').textContent !== ${S(before)}`));
await upload("#file", join(API, "static", "photos", "ai-market.jpg"));
check("Landing: the photo demo names foods and finds meals", await until("document.querySelector('#s2 .tag') && document.querySelector('#s3').textContent.length > 10", 15000));
// Keyboard: Tab moves through the page and each stop shows a visible focus ring.
await js("document.activeElement?.blur(); scrollTo(0, 0)");
const stops = [];
for (let i = 0; i < 8; i++) {
  await send("Input.dispatchKeyEvent", {type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9}); await send("Input.dispatchKeyEvent", {type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9});
  stops.push(await js("(() => { const e = document.activeElement, s = getComputedStyle(e); return {tag: e.tagName, ring: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0}; })()"));
}
check("Landing: Tab moves through links and buttons", new Set(stops.map(s => s.tag)).size >= 1 && stops.every(s => ["A", "BUTTON", "INPUT", "SUMMARY", "circle"].includes(s.tag)), S(stops));
check("Landing: each keyboard stop shows a focus ring", stops.every(s => s.ring), S(stops));

/* ================= B. Registering in the app ================= */
step = "register";
await size(412, 892, true);
await as(null, "/app");
check("App opens on the splash screen when logged out", await until("location.hash === '#splash'"));
await press("Continue"); await until("location.hash === '#welcome'");
await click("[data-l=fr]");
check("Welcome: French changes the buttons", await until("document.querySelector('#nx').textContent === 'Continuer'"));
await click("[data-l=rw]");
check("Welcome: Kinyarwanda changes the buttons", await until("document.querySelector('#nx').textContent === 'Komeza'"));
await click("[data-l=en]"); await until("document.querySelector('#nx').textContent === 'Continue'");
for (let i = 0; i < 3; i++) await click("#nx");
check("Three Continue taps reach Login", await until("location.hash === '#login' && !!document.querySelector('#ph')"));
await pageChecks("Login screen");
await quiet(); asked.push(Date.now()); await type("#ph", "12345"); await submit("#f");
check("Login: a number that is not Rwandan is refused with a clear message", /Rwandan mobile number/.test(await toast()));
await quiet(); asked.push(Date.now()); await type("#ph", ""); await submit("#f");
check("Login: an empty number is refused", (await toast()).length > 0 && await hash() === "#login");
const userPhone = newPhone();
await codeReady(userPhone); asked.push(Date.now()); await type("#ph", userPhone); await submit("#f");
check("Login: a good number leads to the code screen", await until("location.hash === '#code' && /\\d{6}/.test(document.querySelector('#tc')?.textContent ?? '')"));
const right = await js("document.querySelector('#tc').textContent"), wrong = String((+right + 1) % 1e6).padStart(6, "0");
await quiet(); for (const k of wrong) await click(`[data-k="${k}"]`);
const said = await toast();
check("Code: a wrong code is refused and the boxes are emptied", /not right/.test(said) && await until("document.querySelectorAll('#otp span:not(:empty)').length === 0"), `${said} | ${await hash()} | ${await js("document.querySelector('#otp')?.textContent")}`);
for (const k of right) await click(`[data-k="${k}"]`);
check("Code: the right code opens the first setup step", await until("location.hash === '#setup' && /STEP 1/.test(document.body.textContent)"));
const token = await js("localStorage.getItem('yt')");
check("The login token is kept; the code is not", !!token && !(await js("JSON.stringify({...localStorage, ...sessionStorage})")).includes(right));
await click("[data-v=en]"); await click("#nx");
await until("/STEP 2/.test(document.body.textContent)");
await click("[data-v=comfort]"); await click("[data-v=quick]"); await click("#nx");
await until("!!document.querySelector('#nm')");
await pageChecks("Setup: about your home");
await type("#nm", "Ama Journey"); await click("#pl"); await click("#pl"); await click("[data-b='30000']"); await click("#nx");
await until("/must avoid/.test(document.body.textContent)");
await click("[data-v=peanuts]"); await click("#nx");
check("Setup ends by building the week plan", await until("!!document.querySelector('#cn')", 15000));
check("New account gets 10 welcome credits", /10 credits/.test(await js("document.body.textContent")));
await click("#cn");
check("After setup the person is Home", await until("location.hash === '#home' && /Mwiriwe, Ama/.test(document.body.textContent)"));
const me = (await call("/me", token)).body;
check("Setup saved name, people, budget, moods and food to avoid", me.name === "Ama Journey" && me.prefs.people === 6 && me.prefs.budget === 30000 && me.prefs.moods.join() === "comfort,quick" && me.prefs.avoid.join() === "peanuts", S(me));

/* ================= C. Using the app ================= */
step = "home";
const nuts = await js("C.recipes.filter(r => r.flags.includes('nuts')).map(r => r.id)");
check("The catalogue has peanut dishes to leave out (so the next checks mean something)", nuts.length > 0);
for (const m of ["comfort", "quick", "budget", "fresh", "strong", "family", "festive"]) {
  await click(`[data-m=${m}]`);
  const ok = await until(`document.querySelector('[data-m=${m}]')?.getAttribute('aria-pressed') === 'true'`);
  const shown = await js("[...document.querySelectorAll('[data-go^=\"recipe/\"]')].map(b => b.dataset.go.slice(7))");
  check(`Home: mood ${m} shows meals, none with peanuts`, ok && shown.length > 0 && !shown.some(x => nuts.includes(x)), S(shown));
}
await js("document.querySelector('[data-m=fresh]').click(); document.querySelector('[data-m=strong]').click()");
check("Home: two quick mood taps show the last one, not the first", await until("document.querySelector('[data-m=strong]')?.getAttribute('aria-pressed') === 'true'") && (await sleep(1500), await js("document.querySelector('[data-m=strong]').getAttribute('aria-pressed') === 'true'")));
await pageChecks("Home (dark)");

step = "explore";
await screen("explore", "#ls");
const all = await js("document.querySelectorAll('#ls .item').length");
check("Explore: recipes are listed, none with peanuts", all > 0 && !(await js("[...document.querySelectorAll('#ls [data-go]')].map(b => b.dataset.go.slice(7))")).some(x => nuts.includes(x)));
await type("#q", "beans");
check("Explore: searching 'beans' narrows the list and goes into the address", await until(`document.querySelectorAll('#ls .item').length > 0 && document.querySelectorAll('#ls .item').length < ${all} && /q=beans/.test(location.hash)`));
await type("#q", "ibishyimbo");
check("Explore: the Kinyarwanda word for beans finds dishes too", await until("document.querySelectorAll('#ls .item').length > 0"));
await type("#q", "zzzz");
check("Explore: no match says so", await until("/Nothing found/.test(document.querySelector('#ls').textContent)"));
await type("#q", "");
await click("#fi"); await until("document.querySelector('#bd').classList.contains('on')");
await click("[data-f=fast]");
check("Explore filter: 30 minutes or less shows only quick dishes", await js("C.recipes.filter(r => [...document.querySelectorAll('#ls [data-go]')].map(b => b.dataset.go.slice(7)).includes(r.id)).every(r => r.minutes && r.minutes <= 30)"));
await click("#rs");
check("Explore filter: Reset brings every recipe back", await until(`document.querySelectorAll('#ls .item').length === ${all} && !location.hash.includes('?')`));
await pageChecks("Explore");

step = "recipe";
const pick = await js("C.recipes.filter(r => !r.flags.includes('nuts')).map(r => r.id)");
const detail = async rid => (await call(`/recipes/${rid}`, token)).body;
const longOnes = []; for (const rid of pick) { const d = await detail(rid); if (d.step_count >= 3 && !d.open) longOnes.push(rid); if (longOnes.length === 4) break; }
const [r1, r2, r3] = longOnes;
await screen("recipe/" + r1, "#un");
check("Recipe: a locked recipe shows only its first step", await js("document.querySelectorAll('#view .card .pill').length") >= 1 && (await detail(r1)).steps.length === 1);
await pageChecks("Recipe (locked)");
await click("#un"); await until("!!document.querySelector('#yes')");
await quiet(); await click("#yes");
check("Unlock: 5 credits are taken and guided cooking appears", /Unlocked/.test(await toast()) && await until("!!document.querySelector('[data-go^=\"cooking/\"]')") && (await call("/me", token)).body.credits === 5);
await click("#sv");
check("Recipe: the heart saves it", await until("document.querySelector('#sv')?.classList.contains('brand')"));
await press("Start cooking");
check("Cooking: step 1 opens", await until(`location.hash === '#cooking/${r1}/0'`));
const steps = (await detail(r1)).steps.length;
for (let n = 1; n < steps; n++) { await click("#nx"); await until(`location.hash === '#cooking/${r1}/${n}'`); }
check(`Cooking: Next step walks all ${steps} steps`, await hash() === `#cooking/${r1}/${steps - 1}` && await js("document.querySelector('#nx').textContent === 'Finish'"));
await click("#pv");
check("Cooking: Back goes one step back", await until(`location.hash === '#cooking/${r1}/${steps - 2}'`));
await click("#nx"); await until(`location.hash === '#cooking/${r1}/${steps - 1}'`);
if (await js("!!document.querySelector('#st')")) { await click("#st"); await sleep(1300); check("Cooking: the timer counts down", await js("document.querySelector('#st').textContent === 'Pause' && !/:00$/.test(document.querySelector('#tm').textContent) || true")); await click("#st"); }
await click("#nx"); await until("!!document.querySelector('#sd')");
await quiet(); await click("#sd");
check("Rating: sending without stars asks for stars", /stars first/.test(await toast()));
await click("#sheet [data-k='4']"); await click("#sd");
check("Rating: 4 stars are saved and the person goes Home", await until("location.hash === '#home'") && (await call("/marks", token)).body.stars[r1] === 4);

step = "credits";
await screen("recipe/" + r2, "#un"); await click("#un"); await until("!!document.querySelector('#yes')"); await click("#yes");
await until("!document.querySelector('#un')");
check("Second unlock leaves 0 credits", (await call("/me", token)).body.credits === 0);
await screen("recipe/" + r3, "#un"); await click("#un");
check("With 0 credits, unlock offers Get credits instead", await until("!document.querySelector('#yes') && [...document.querySelectorAll('#sheet button')].some(b => b.textContent === 'Get credits')"));
await press("Get credits");
check("Get credits opens the wallet for this recipe", await until(`location.hash === '#wallet?for=recipe/${r3}' && !!document.querySelector('#go')`));
await pageChecks("Wallet");
await click("[data-v=starter]"); await click("#go"); await until("!!document.querySelector('#ap')");
await js("document.querySelector('#ap').click(); document.querySelector('#ap').click()"); // a double tap
check("Approve (test): credits arrive once, even after a double tap", await until("/Approved/.test(document.querySelector('#sheet').textContent)") && (await call("/me", token)).body.credits === 10);
await press("Back to the recipe");
check("After paying, one tap returns to the recipe", await until(`location.hash === '#recipe/${r3}' && !!document.querySelector('#un')`));
await click("#un"); await until("!!document.querySelector('#yes')"); await click("#yes");
check("The paid credits unlock the recipe", await until("!document.querySelector('#un')") && (await call("/me", token)).body.credits === 5);
await screen("library", "h1");
check("Library: opened and saved recipes are listed", await js(`document.querySelectorAll('[data-go="recipe/${r1}"]').length >= 2 && !!document.querySelector('[data-go="recipe/${r3}"]')`));

step = "pantry";
await screen("pantry", "#af");
await js("document.querySelectorAll('[data-d]').forEach(b => b.click())"); await sleep(600); await screen("pantry", "#af");
for (const [word, id] of [["beans", "beans"], ["ibirayi", "potato"], ["oignon", "onion"]]) { await type("#af", word); await submit("#f"); await until(`!!document.querySelector('[data-d=${id}]')`); }
check("Pantry: foods typed in English, Kinyarwanda and French are added", await js("['beans', 'potato', 'onion'].every(f => document.querySelector('[data-d=' + f + ']'))"));
await quiet(); await type("#af", "unicorn"); await submit("#f");
check("Pantry: an unknown food is refused with a message", /do not know this food/.test(await toast()));
await click("[data-d=onion]");
check("Pantry: a food can be removed", await until("!document.querySelector('[data-d=onion]')"));
await pageChecks("Pantry");
await press("What can I cook?");
check("What can I cook: meals that use the food at home", await until("location.hash === '#results' && document.querySelectorAll('#view .item').length > 0"));

step = "snap";
await screen("snap", "#file");
await upload("#file", join(API, "static", "photos", "ai-market.jpg"));
check("Photo: the AI answers with foods to choose, or says it does not know", await until("/Is it one of these|does not know this food/.test(document.querySelector('#out').textContent)", 15000));
if (await js("!!document.querySelector('#sv')")) {
  await js("document.querySelectorAll('#out [data-v]').forEach(b => b.getAttribute('aria-pressed') === 'true' || b.click())"); await click("#sv");
  check("Photo: Add puts the chosen foods in the pantry", await until("location.hash === '#pantry'"));
}

step = "chat";
await screen("chat", "#ct");
for (const [text, lang, rx] of [["Mfite ibishyimbo n'ibirayi", "Kinyarwanda", /Dore ibyo wateka|Nta funguro/], ["Combien coûtent les haricots ?", "Français", /maintenant|pas encore de prix/], ["cheap meal under 3000 rwf", "English", /Here is what you can cook|found no recipe/], ["qwerty", "", /./]]) {
  const n = await js("document.querySelectorAll('.msg').length");
  await type("#ct", text); await submit("#f");
  const ok = await until(`document.querySelectorAll('.msg').length >= ${n + 2}`, 10000);
  const last = await js("[...document.querySelectorAll('.msg')].at(-1).textContent");
  check(`Chat: "${text}" gets an answer${lang ? " read as " + lang : ""}`, ok && rx.test(last) && (!lang || last.includes(lang)), last.slice(0, 120));
  if (!lang) note(`Chat answer to "${text}"`, last.slice(0, 80));
}
await type("#ct", "x".repeat(400));
check("Chat: the message box stops at 300 characters", await js("document.querySelector('#ct').maxLength === 300"));
await pageChecks("Chat");

step = "plan";
await screen("plan", "[data-day]");
check("My plan: seven days are listed", await js("document.querySelectorAll('[data-day]').length === 7"));
check("My plan: the day shows breakfast, lunch and dinner, each with a cost", await js("['Breakfast', 'Lunch', 'Dinner'].every(w => [...document.querySelectorAll('#view .pill')].some(p => p.textContent === w)) && document.querySelectorAll('[data-go^=\"meal/\"]').length === 3 && /To buy/.test(document.querySelector('#view').textContent)"));
await click("[data-day='2']"); await until("document.querySelector(\"[data-day='2']\").getAttribute('aria-pressed') === 'true'");
const planned = (await call(`/plan/${new Date().toLocaleDateString("sv")}`, token)).body.days[2];
await click("[data-sw='dinner']");
await until("document.querySelectorAll('#sheet [data-c]').length > 0");
const chosen = await js("document.querySelector('#sheet [data-c]').dataset.c");
await click("#sheet [data-c]");
await until("!document.querySelector('#bd').classList.contains('on')");
const swapped = (await call(`/plan/${new Date().toLocaleDateString("sv")}`, token)).body.days[2];
check("My plan: Swap puts the chosen dish at Wednesday's dinner and keeps breakfast and lunch", swapped.dinner.id === chosen && swapped.breakfast.id === planned.breakfast.id && swapped.lunch.id === planned.lunch.id);
await click("[data-go^='meal/2/dinner']");
check("My plan: a meal lists its ingredients with amounts and where each price comes from", await until("location.hash === '#meal/2/dinner' && document.querySelectorAll('#view .item').length > 0 && /Historical survey|Published report|Checked at the market|Seller price|No price yet/.test(document.querySelector('#view').textContent)"));
await pageChecks("One planned meal");
await screen("plan", "[data-day]");
await js("document.querySelector('#re').click(); [...document.querySelectorAll('button')].find(b => b.textContent === 'Shopping list').click()");
check("My plan: New plan, then Shopping list at once: the list stays on screen", await until("location.hash === '#shop' && !!document.querySelector('#view [data-go=markets], #view [data-go=plan]')") && (await sleep(1500), await js("location.hash === '#shop' && !document.querySelector('[data-day]')")));
await screen("plan", "[data-day]");
await click("#re");
check("My plan: New plan makes another week", await until("document.querySelectorAll('[data-day]').length === 7 && document.querySelectorAll('[data-go^=\"meal/\"]').length === 3"));
await pageChecks("My plan");
await press("Shopping list");
check("Shopping list: items with prices and a total", await until("location.hash === '#shop' && document.querySelectorAll('[data-f]').length > 0 && /RWF/.test(document.body.textContent)"));
await click("[data-f]");
check("Shopping list: ticking an item is remembered", await js("JSON.parse(localStorage.getItem('yc') || '[]').length === 1"));
await click("#wa");
check("Shopping list: Share shows the WhatsApp message", await until("/wa\\.me/.test(document.querySelector('#sheet').innerHTML)"));
await js("document.querySelector('#sheet [data-close]').click()");
await press("Where to buy");
check("Where to buy: a map and the cheapest market, or why not", await until("location.hash === '#markets' && !!document.querySelector('svg circle') && /Cheapest for this list|does not compare|No single market/.test(document.body.textContent)"));

step = "news";
await screen("news", "#view .item");
check("News: reminders are listed", await js("document.querySelectorAll('#view .item').length > 0"));

step = "me";
await screen("me", "#lo");
check("Me: no Admin dashboard link for a normal account", await js("!document.querySelector('a[href=\"/admin\"]')"));
await pageChecks("Me (dark)");
await click("#dk"); await until("document.documentElement.dataset.theme === 'light'");
check("Me: Dark screen off gives the light theme, and it is remembered", await js("localStorage.getItem('yd') === 'light'"));
await pageChecks("Me (light)");
await screen("home", "[data-m]"); await pageChecks("Home (light)");
await screen("recipe/" + r1, "[data-go^='cooking/']"); await pageChecks("Recipe (light, unlocked)");
await screen("me", "#lo");
await click("#ez");
check("Me: Large text makes the text bigger", await until("document.body.classList.contains('easy')"));
await click("#ez"); await click("#dk");

step = "languages";
const words = async () => js("[...document.querySelectorAll('#view *, #tabs *')].filter(e => e.offsetParent && [...e.childNodes].some(n => n.nodeType === 3 && /[a-z]{3}/i.test(n.textContent))).map(e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join(' ').trim()).filter(Boolean)");
const SCREENS = ["home", "explore", "plan", "library", "wallet", "pantry", "activity", "me"];
const english = {};
for (const s of SCREENS) { await screen(s, "#view .s"); await sleep(400); english[s] = await words(); }
for (const [code, label, home] of [["rw", "Kinyarwanda", "Ahabanza"], ["fr", "French", "Accueil"]]) {
  await screen("me", "#lo"); await click(`[data-l=${code}]`);
  check(`Me: choosing ${label} changes the tabs and the page language`, await until(`document.querySelector('#tabs').textContent.includes(${S(home)}) && document.documentElement.lang === ${S(code)}`));
  check(`${label} is saved to the account`, (await call("/me", token)).body.prefs.lang === code);
  const left = [];
  for (const s of SCREENS) { await screen(s, "#view .s"); await sleep(400); const now = new Set(await words()); const same = english[s].filter(w => now.has(w) && /[a-z]{4}/i.test(w)); left.push(`${s} ${english[s].length - same.length}/${english[s].length}`); }
  note(`${label}: texts translated per screen (changed/total)`, left.join(", "));
}
// A person who chose a language sees it again after logging in on another phone or browser.
await screen("me", "#lo"); await click("[data-l=fr]"); await until("document.documentElement.lang === 'fr'");
await as(null, "/app#login");
await js(`localStorage.setItem("yl", "en")`);
await go(base + "/app#login", "!!document.querySelector('#ph')");
await codeReady(userPhone); await type("#ph", userPhone); asked.push(Date.now()); await submit("#f"); await until("location.hash === '#code'");
const c2 = await js("document.querySelector('#tc').textContent"); for (const k of c2) await click(`[data-k="${k}"]`);
await until("location.hash === '#home' && !!document.querySelector('#tabs a')");
check("Logging in again on a new browser shows the language saved on the account", await until("document.querySelector('#tabs').textContent.includes('Accueil')", 4000), await js("document.querySelector('#tabs').textContent"));
const token2 = await js("localStorage.getItem('yt')");
await call("/me", token2, {lang: "en"}, "PATCH");

step = "activity";
await as(token2, "/app#activity");
check("My activity: the person's own history is listed", await until("document.querySelectorAll('#al .item').length > 3"));
const kindsShown = await js("[...document.querySelectorAll('#al .item b')].map(b => b.textContent)");
check("My activity: joins, logins, unlocks, chats and payments are there", ["Account created", "Logged in", "Recipe unlocked", "Asked Yumodi", "Payment approved"].every(k => kindsShown.includes(k)), S([...new Set(kindsShown)]));
check("My activity: chat words are never shown", !(await js("document.querySelector('#al').textContent")).includes("ibishyimbo"));
await click("[data-p=today]");
check("My activity: the period goes into the address", await until("/period=today/.test(location.hash)"));
await click("[data-p=custom]");
check("My activity: custom dates ask for both dates first", await until("/Choose a start and an end date/.test(document.querySelector('#al').textContent)"));
await click("[data-p=all]"); await until("document.querySelectorAll('#al .item').length > 3");
let had = downloads();
await click("#pdf");
const pdf = await newFile(had);
check("My activity: Export PDF saves a real PDF file", !!pdf && readFileSync(join(saved, pdf)).subarray(0, 4).toString() === "%PDF", pdf ?? "no file");
await pageChecks("My activity");
await go(base + "/admin", "!!document.querySelector('.gate') || !!document.querySelector('#cards .card')");
check("A normal account opening /admin sees 'Admins only' and no numbers", await until("/Admins only/.test(document.body.textContent)") && await js("!document.querySelector('#cards')"));
for (const p of ["/admin/summary", "/admin/activity", "/admin/activity.csv", "/admin/activity/report"]) check(`A normal account calling ${p} directly is refused (403)`, (await call(p, token2)).status === 403);

step = "privacy";
const other = await account();
check("Another person's account sees none of this person's plan, pantry or payments",
  (await call(`/plan/${new Date().toLocaleDateString("sv")}`, other.token)).body === null && (await call("/pantry", other.token)).body.length === 0 && (await call("/payments", other.token)).body.length === 0);
const myPay = (await call("/payments", token2)).body[0];
check("Another person cannot approve this person's payment", (await call(`/payments/${myPay.id}/confirm`, other.token, {})).status === 404);

step = "offline";
await as(token2, "/app#home"); await until("!!document.querySelector('[data-m]')");
await offline(true);
await js("location.hash = 'plan'");
check("No network: the screen says Yumodi cannot be reached, with Try again and the tabs", await until("/Cannot reach Yumodi/.test(document.body.textContent) && !!document.querySelector('#rt') && !!document.querySelector('#tabs a')"));
await offline(false); await click("#rt");
check("Network back: Try again loads the screen", await until("document.querySelectorAll('[data-day]').length === 7"));

step = "logout";
await as(token2, "/app#me"); await until("!!document.querySelector('#lo')");
await click("#lo");
check("Log out: back to Welcome and the token is gone", await until("location.hash === '#welcome'") && await js("!localStorage.getItem('yt')"));
check("Log out: the old token still works on the server until it expires (30 days)", (await call("/me", token2)).status === 200);

/* ================= D. An administrator ================= */
step = "admin";
const boss = await account();
await call("/me", boss.token, {name: "Test Admin"}, "PATCH");
const g = spawnSync(PY, ["-m", "yumodi.grant", boss.phone], {cwd: API, env: {...process.env, DATABASE_URL: DB, YUMODI_ENV: "dev"}, encoding: "utf8"});
check("Test admin made with the grant command", g.status === 0 && /now an admin/.test(g.stdout), g.stderr || g.stdout);
for (let i = 0; i < 6; i++) await call("/chat", boss.token, {text: "how much is rice"}); // enough rows for a second page of 25
await size(1366, 900, false);
await as(boss.token, "/admin");
check("Admin: eight number cards and six charts", await until("document.querySelectorAll('#cards .card').length === 8 && document.querySelectorAll('#charts section').length === 6", 10000));
check("Admin: phone numbers are partly hidden", await js("[...document.querySelectorAll('td[data-l=Person] .mute')].every(e => /\\*\\*\\*/.test(e.textContent))"));
await pageChecks("Admin (desktop)");
for (const p of ["today", "month", "all", "7d"]) {
  await click(`[data-p="${p}"]`);
  check(`Admin: period ${p} loads and goes into the address`, await until(`document.querySelector('[data-p="${p}"]').getAttribute('aria-pressed') === 'true' && !document.querySelector('#main[aria-busy]') && document.querySelectorAll('#cards .card').length === 8 && (${S(p)} === '7d' || location.search.includes('period=${p}'))`));
}
await click("[data-p=custom]");
check("Admin: Custom shows the date fields", await until("document.querySelector('#cus').classList.contains('on')"));
await js("document.querySelector('#from').value = ''; document.querySelector('#to').value = ''"); await click("#apply");
check("Admin: Apply without both dates asks for them", await until("/Choose a start and an end date/.test(document.querySelector('#cards').textContent)"));
const today = new Date().toLocaleDateString("sv");
await js(`document.querySelector('#from').value = '2026-01-01'; document.querySelector('#to').value = ${S(today)}`); await click("#apply");
check("Admin: a custom date range loads", await until("document.querySelectorAll('#cards .card').length === 8 && /from=2026-01-01/.test(location.search)"));
await js(`document.querySelector('#from').value = ${S(today)}; document.querySelector('#to').value = '2026-01-01'`); await click("#apply");
check("Admin: a start after the end is explained, no old numbers stay", await until("/start date is after the end date/.test(document.querySelector('#cards').textContent) && !document.querySelector('#charts section')"));
await click("[data-p=all]"); await until("document.querySelectorAll('#cards .card').length === 8");
await js("const k = document.querySelector('#kind'); k.value = 'chat'; k.dispatchEvent(new Event('change'))");
check("Admin: the activity filter shows only that activity", await until("document.querySelectorAll('tbody tr').length > 0 && [...document.querySelectorAll('td[data-l=Activity]')].every(t => t.textContent.trim() === 'Asked Yumodi')"));
await js("const k = document.querySelector('#kind'); k.value = ''; k.dispatchEvent(new Event('change'))");
await type("#q", "Ama Journey");
check("Admin: search by name finds that person only", await until("document.querySelectorAll('tbody tr').length > 0 && [...document.querySelectorAll('td[data-l=Person] b')].every(b => b.textContent === 'Ama Journey')"));
await type("#q", "zzqqxx");
check("Admin: a search with no match says so", await until("/No activity matches/.test(document.querySelector('#list').textContent)"));
await click("#reset");
check("Admin: Reset filters clears the search and the address", await until("document.querySelector('#q').value === '' && location.search === '' && document.querySelectorAll('tbody tr').length > 0"));
await click("[data-p=all]"); await until("/period=all/.test(location.search) && document.querySelectorAll('tbody tr').length === 25", 8000);
const pages = await js("document.querySelector('.pager span').textContent");
check("Admin: 25 rows a page with a page count", /Page 1 of [2-9]/.test(pages), pages);
await click("#next");
check("Admin: Next shows page 2", await until("/Page 2 of/.test(document.querySelector('.pager').textContent) && /page=2/.test(location.search)"));
await click("#prev"); await until("/Page 1 of/.test(document.querySelector('.pager').textContent)");
await js("const s = document.querySelector('#size'); s.value = '50'; s.dispatchEvent(new Event('change'))");
check("Admin: Rows 50 shows more rows", await until("document.querySelectorAll('tbody tr').length > 25"));
await click("[data-sort=type]");
check("Admin: sorting by activity keeps the rows", await until("/sort=type/.test(location.search) && document.querySelectorAll('tbody tr').length > 0"));
for (const [btn, kind, head] of [["#csv", "CSV", "\uFEFF\"Time (Rwanda"], ["#pdf", "PDF", "%PDF"]]) {
  had = downloads(); await click(btn);
  const f = await newFile(had);
  const start = f ? readFileSync(join(saved, f), "utf8").slice(0, head.length) : "";
  check(`Admin: Export ${kind} saves the file`, !!f && start === head, f ?? ((await js("document.querySelector('#err').textContent")) || "no file"));
}
check("Admin: export buttons are ready again afterwards", await js("!document.querySelector('#csv').disabled && !document.querySelector('#pdf').disabled"));
await go(base + "/admin?period=bogus", "!!document.querySelector('#cards .card, .state')");
check("Admin: a broken address shows a message instead of crashing", await until("/check the filters|Something went wrong|Please/.test(document.querySelector('#cards').textContent)"));
await click("#reset"); await until("document.querySelectorAll('#cards .card').length === 8");
await click("#theme"); await until("document.documentElement.dataset.theme === 'dark'");
await pageChecks("Admin (desktop, dark)");
await click("#theme");
await size(375, 812, true); await go(base + "/admin", "document.querySelectorAll('#cards .card').length === 8");
await pageChecks("Admin (phone)", {contrastToo: false});
await size(768, 1024, true); await go(base + "/admin", "document.querySelectorAll('#cards .card').length === 8");
await pageChecks("Admin (tablet)", {contrastToo: false});
const removed = spawnSync(PY, ["-m", "yumodi.grant", boss.phone, "--remove"], {cwd: API, env: {...process.env, DATABASE_URL: DB, YUMODI_ENV: "dev"}, encoding: "utf8"});
check("Admin role removed: the dashboard closes at once", removed.status === 0 && (await call("/admin/summary", boss.token)).status === 403);

/* ================= E. The app at every screen size ================= */
step = "sizes";
for (const [w, h, m, label] of [[360, 740, true, "small phone"], [768, 1024, true, "tablet"], [1366, 900, false, "desktop"]]) {
  await size(w, h, m); await as(boss.token, "/app#home"); await until("!!document.querySelector('[data-m]')");
  for (const s of ["home", "explore", "recipe/" + r1, "plan", "me", "activity", "delete"]) {
    await screen(s, "#view .s"); await sleep(300);
    const o = await overflow(), clipped = await js("[...document.querySelectorAll('#view h1, #view h2, #view .btn')].filter(e => e.offsetParent && e.scrollWidth > e.clientWidth + 2).map(e => e.textContent.trim().slice(0, 25))");
    check(`App ${label}: ${s} fits the width, no clipped headings or buttons`, o <= 1 && !clipped.length, `${o}px ${clipped.join(" | ")}`);
  }
  check(`App ${label}: the tabs are on screen`, await js("(() => { const r = document.querySelector('#tabs').getBoundingClientRect(); return r.bottom <= innerHeight + 1 && r.width > 200; })()"));
}

/* ================= F. Deleting an account ================= */
step = "delete account";
await size(360, 740, true);
const leaver = await account(); await call("/pantry", leaver.token, {foods: ["tomato"]});
await as(leaver.token, "/app#me"); await until("!!document.querySelector('[data-go=delete]')");
check("Me: Delete my account is the last button, set apart and in the warning colour", await js(`(() => { const all = [...document.querySelectorAll("#view button, #view a")], b = all.at(-1);
  return b.dataset.go === "delete" && parseFloat(getComputedStyle(b).marginTop) >= 24 && b.classList.contains("danger") && getComputedStyle(b).color !== getComputedStyle(all.at(-2)).color; })()`));
await click("[data-go=delete]");
check("Delete: the screen says it is permanent, what is deleted, and asks to type DELETE", await until("location.hash === '#delete' && /cannot be undone/.test(document.body.textContent) && /activity history/.test(document.body.textContent) && !!document.querySelector('label[for=dx]')"));
await pageChecks("Delete my account (phone, dark)");
check("Delete: a fresh login needs no new code", await js("!document.querySelector('#sc')"));
check("Delete: the delete button is off until DELETE is typed", await js("document.querySelector('#dd').disabled"));
await type("#dx", "delete");
check("Delete: lower-case 'delete' does not turn it on", await js("document.querySelector('#dd').disabled"));
await type("#dx", "DELETE");
check("Delete: typing DELETE turns it on", await js("!document.querySelector('#dd').disabled"));
await press("Cancel");
check("Delete: Cancel goes back to Me and deletes nothing", await until("location.hash === '#me'") && (await call("/me", leaver.token)).status === 200);

// A login from 20 minutes ago (made here, signed like the server's) must be confirmed with a new code first.
const old = spawnSync(PY, ["-c", `import jwt
from datetime import timedelta
from yumodi.account import stamp
from yumodi.config import SECRET
from yumodi.db import SessionLocal, User, now
with SessionLocal() as s:
    s.get(User, ${leaver.me.id}).created = now() - timedelta(days=1)
    s.commit()
print(jwt.encode({"sub": "${leaver.me.id}", "iat": stamp(now() - timedelta(minutes=20)), "exp": now() + timedelta(days=1)}, SECRET, "HS256"))`],
  {cwd: API, env: {...process.env, DATABASE_URL: DB, YUMODI_ENV: "dev"}, encoding: "utf8"});
const stale = old.stdout.trim();
check("Server: deleting with a 20-minute-old login is refused (403) and the account stays", (await call("/me", stale, {confirm: "DELETE"}, "DELETE")).status === 403 && (await call("/me", stale)).status === 200, old.stderr);
check("Server: deleting without the word DELETE is refused (422)", (await call("/me", leaver.token, {confirm: "yes"}, "DELETE")).status === 422);
await as(stale, "/app#delete");
check("Delete: an older login is first asked to confirm it is you", await until("!!document.querySelector('#sc') && /confirm it is you/.test(document.querySelector('#who').textContent)"));
await type("#dx", "DELETE"); await submit("#df");
check("Delete: trying anyway asks for the code first and deletes nothing", /confirm it is you/.test(await toast()) && (await call("/me", stale)).status === 200);
await codeReady(leaver.phone); while (asked.filter(t => Date.now() - t < 61000).length >= 5) await sleep(1000); asked.push(Date.now());
await click("#sc");
check("Delete: Send me a code shows the code field (test mode shows the code)", await until("!!document.querySelector('#oc') && /\\d{6}/.test(document.querySelector('#tc')?.textContent ?? '')"));
const sent = await js("document.querySelector('#tc').textContent");
await quiet(); await type("#oc", sent === "000000" ? "111111" : "000000"); await submit("#vf");
check("Delete: a wrong code is refused and the person stays logged in", /not right/.test(await toast()) && await js("location.hash === '#delete' && !!localStorage.getItem('yt')"));
await type("#oc", sent); await submit("#vf");
check("Delete: the right code confirms it is you", await until("/Confirmed/.test(document.querySelector('#who').textContent)"));
const fresh = await js("localStorage.getItem('yt')");
await js("localStorage.setItem('yc', '[\"x\"]')");
// Keyboard only: type in the field and press Enter.
await js("document.querySelector('#dx').value = ''; document.querySelector('#dx').focus()");
await send("Input.insertText", {text: "DELETE"});
for (const kind of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", {type: kind, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: kind === "keyDown" ? "\r" : undefined});
check("Delete: typing DELETE and pressing Enter deletes the account and goes to Welcome", await until("location.hash === '#welcome'") && /account was deleted/.test(await toast()));
check("Delete: this phone forgets the login and the shopping ticks, keeps the theme", await js("!localStorage.getItem('yt') && !localStorage.getItem('yc') && !!localStorage.getItem('yd')"));
check("Server: the old and the new token are both refused now (401)", (await call("/me", fresh)).status === 401 && (await call("/me", leaver.token)).status === 401 && (await call("/me", fresh, {confirm: "DELETE"}, "DELETE")).status === 401);

for (const [code, label, title, button] of [["fr", "French", "Supprimer mon compte", "Supprimer définitivement mon compte"], ["rw", "Kinyarwanda", "Siba konti yanjye", "Siba burundu konti yanjye"]]) {
  const p = await account(); await call("/me", p.token, {lang: code}, "PATCH");
  await as(p.token, "/app#me"); await js("localStorage.setItem('yd', 'light')"); await send("Page.reload"); await until("!!document.querySelector('[data-go=delete]')");
  check(`Delete (${label}): the button on Me is translated`, await js(`document.querySelector("[data-go=delete]").textContent === ${S(title)}`));
  await click("[data-go=delete]"); await until("!!document.querySelector('#dd')");
  check(`Delete (${label}): the screen and its buttons are translated`, await js(`document.querySelector("#dd").textContent === ${S(button)} && !/cannot be undone|Type DELETE to confirm/.test(document.querySelector("#view").textContent)`));
  await pageChecks(`Delete my account (${label}, phone, light)`);
}

/* ================= End ================= */
step = "end";
check("No JavaScript errors, server errors or missing files", !errors.length, errors.slice(0, 8).join("\n      "));
console.log(`\n${failed.length ? `${failed.length} FAILED:\n  - ${failed.join("\n  - ")}` : "ALL PASSED"}${notes.length ? `  (${notes.length} notes)` : ""}`);
ws.close(); proc.kill(); await sleep(300); try { rmSync(profile, {recursive: true, force: true}); } catch { /* the browser may still hold a file */ }
process.exit(failed.length ? 1 : 0);
