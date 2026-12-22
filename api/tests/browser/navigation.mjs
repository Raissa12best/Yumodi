// Navigation checks for the Yumodi app in a real browser (headless Edge or Chrome), against a running server.
// The script makes its own test accounts, so point it at a server with a throwaway database, never the demo one:
//   set DATABASE_URL=sqlite:///%TEMP%\nav-test.db  and  set YUMODI_ENV=dev  then  python -m uvicorn yumodi.main:app --port 8002
//   node tests/browser/navigation.mjs "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" http://127.0.0.1:8002 [folder for screenshots]
import { spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const [browser, base = "http://127.0.0.1:8002", shots] = process.argv.slice(2);
if (!browser) { console.log("usage: node navigation.mjs <browser.exe> [server url] [screenshot folder]"); process.exit(2); }
const port = 9400 + Math.floor(Math.random() * 400), profile = mkdtempSync(join(tmpdir(), "yumodi-nav-"));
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
});
const send = (method, params = {}) => new Promise(r => { waiting.set(++id, r); ws.send(JSON.stringify({id, method, params})); });
const js = async e => (await send("Runtime.evaluate", {expression: e, returnByValue: true, awaitPromise: true, userGesture: true})).result?.value;
const until = async (e, ms = 6000) => { for (let t = 0; t < ms; t += 100) { if (await js(e)) return true; await sleep(100); } return false; };
const check = (label, ok, info = "") => { console.log(`${ok ? "PASS" : "FAIL"}  ${label}${ok || !info ? "" : "  -> " + info}`); if (!ok) failed.push(label); };
const where = () => js("location.hash");
await send("Runtime.enable"); await send("Page.enable");

/* Accounts made the way the app makes them (test mode shows the code). */
const call = async (path, token, body, method = body ? "POST" : "GET") => (await fetch(base + path, {method, headers: {"Content-Type": "application/json", ...token && {Authorization: "Bearer " + token}}, body: body && JSON.stringify(body)})).json();
const phone = () => "078" + String(Math.floor(Math.random() * 1e7)).padStart(7, "0");
// One number may ask for a new code only 60 seconds after its last one (the server's rule), so the script remembers when.
const lastCode = {};
const codeReady = async p => { while (Date.now() - (lastCode[p] ?? 0) < 61000) await sleep(1000); lastCode[p] = Date.now(); };
async function account(p = phone()) { await codeReady(p); const c = await call("/login/code", null, {phone: p}); return {phone: p, token: (await call("/login", null, {phone: p, code: c.test_code})).token}; }

/* A new tab at this address: no app screen behind it, as when someone opens a link or types the address. */
async function fresh(path, token) {
  await send("Page.navigate", {url: base + "/app"}); await until("document.readyState === 'complete'");
  await js(`sessionStorage.clear(); ${token ? `localStorage.setItem("yt", ${JSON.stringify(token)})` : `localStorage.removeItem("yt")`}`);
  await send("Page.navigate", {url: "about:blank"}); await sleep(150);
  await send("Page.navigate", {url: base + path}); await until("document.readyState === 'complete' && !!document.querySelector('#view .s')");
  await sleep(400);
}
const screen = h1 => `[...document.querySelectorAll("#view h1")].some(h => h.textContent.includes(${JSON.stringify(h1)}))`;
async function logIn(p) {
  await until("!!document.querySelector('#ph')"); await codeReady(p);
  await js(`document.querySelector("#ph").value = ${JSON.stringify(p)}; document.querySelector("#f").requestSubmit()`);
  await until("location.hash === '#code' && !!document.querySelector('#tc')");
  await js(`[...document.querySelector("#tc").textContent].forEach(k => document.querySelector('[data-k="' + k + '"]').click())`);
}

// The server allows 5 login codes a minute from one address: this script asks for 4.
const one = await account(), two = await account();

step = "login keeps the destination";
await fresh("/app#wallet", null);
check("Logged out: a screen that needs login shows Welcome, and the address says so", await until("location.hash === '#welcome'"), await where());
await js(`document.querySelector('[data-go="login"]').click()`); await until("location.hash === '#login'");
await logIn(one.phone);
check("After logging in, the person lands on the screen they asked for", await until(`location.hash === "#wallet" && ${screen("Wallet")}`), await where());

step = "new account";
await fresh("/app#login", null); await logIn(phone()); await until("location.hash === '#setup'");
check("New account, first setup step: no Back (nothing behind it)", await js(`!document.querySelector("#sb")`));
await js(`document.querySelector("#nx").click()`); await sleep(200);
check("Second setup step has Back to the first step", await js(`!!document.querySelector("#sb")`));
await js(`document.querySelector("#sb").click()`); await sleep(200);
check("Setup Back goes to the previous step", await js(`document.querySelector(".tiny.brand").textContent.startsWith("STEP 1")`));

step = "direct open";
await fresh("/app#activity", one.token); await until("!!document.querySelector('#al')");
let len = await js("history.length");
check("Opened directly, the page title names the screen", (await js("document.title")).startsWith("My activity"), await js("document.title"));
await js(`document.querySelector(".top [data-back]").click()`);
check("Opened directly, Back on My activity goes to Me", await until(`location.hash === "#me" && ${screen("Me")}`), await where());
check("...without adding a history step", (await js("history.length")) === len);
await js(`document.querySelector(".top [data-back]").click()`);
check("Back on Me (opened that way) goes Home", await until("location.hash === '#home'"), await where());

step = "me and activity";
await fresh("/app#me", one.token);
check("Me has no admin link for a normal account", await js(`!document.querySelector('a[href="/admin"]')`));
await js(`document.querySelector('[data-go="activity"]').click()`); await until("!!document.querySelector('#al')");
await js(`document.querySelector('[data-p="all"]').click()`); await until("location.hash.includes('period=all') && !!document.querySelector('#ki option[value=login]')");
await js(`const k = document.querySelector("#ki"); k.value = "login"; k.dispatchEvent(new Event("change"))`);
check("Activity filters are written into the address", await until("location.hash === '#activity?period=all&kind=login'"), await where());
await send("Page.reload"); await until("document.readyState === 'complete' && !!document.querySelector('#ki option[value=login]')");
check("After a refresh the filters are still chosen", await js(`document.querySelector("#ki").value === "login" && document.querySelector('[data-p="all"]').getAttribute("aria-pressed") === "true"`));
await js(`document.querySelector(".top [data-back]").click()`);
check("Back on My activity (after a refresh) still goes to Me", await until("location.hash === '#me'"), await where());
await fresh("/app#activity?period=all", one.token); await until("!!document.querySelector('#pdf')");
await send("Browser.setDownloadBehavior", {behavior: "allow", downloadPath: profile}).catch(() => {});
await js(`document.querySelector("#pdf").click()`); await sleep(300);
check("Export PDF keeps the person on My activity", await until(`document.querySelector("#pdf").textContent === "Export PDF"`) && (await where()) === "#activity?period=all", await where());

step = "explore and recipe";
await fresh("/app#explore", one.token);
await js(`document.querySelector("#view").scrollTop = 1500`); await sleep(150);
const top = await js(`document.querySelector("#view").scrollTop`);
await js(`[...document.querySelectorAll('#ls [data-go^="recipe/"]')].find(b => b.getBoundingClientRect().top > 0).click()`);
await until("location.hash.startsWith('#recipe/') && !!document.querySelector('#sv')");
len = await js("history.length");
await js("history.back()"); await until("location.hash === '#explore' && !!document.querySelector('#ls .item')"); await sleep(200);
check("Browser Back from a recipe returns to Explore where it was scrolled", Math.abs((await js(`document.querySelector("#view").scrollTop`)) - top) < 30, `${await js(`document.querySelector("#view").scrollTop`)} vs ${top}`);
await js("history.forward()");
check("Browser Forward opens the recipe again", await until("location.hash.startsWith('#recipe/') && !!document.querySelector('#sv')"), await where());
await js("history.back()"); await until("location.hash === '#explore'");
await js(`const q = document.querySelector("#q"); q.value = "bean"; q.dispatchEvent(new Event("input"))`);
check("The Explore search is written into the address", await until("location.hash === '#explore?q=bean'"), await where());
await js(`document.querySelector('#ls [data-go^="recipe/"]').click()`); await until("!!document.querySelector('#sv')");
await js(`document.querySelector(".hero [data-back]").click()`);
check("Back from the recipe keeps the search", await until(`location.hash === "#explore?q=bean" && document.querySelector("#q")?.value === "bean"`), await where());
await send("Page.reload"); await until("document.readyState === 'complete' && !!document.querySelector('#q')");
check("A refresh keeps the search", await js(`document.querySelector("#q").value === "bean" && document.querySelectorAll("#ls .item").length > 0`));
await fresh("/app#recipe/isombe", one.token);
await js(`document.querySelector(".hero [data-back]").click()`);
check("A recipe opened from a link: Back goes Home", await until("location.hash === '#home'"), await where());
await fresh("/app#book", one.token);
check("A page under Explore lights up the Explore tab", await js(`document.querySelector('#tabs a[href="#explore"]').getAttribute("aria-current") === "true"`));

step = "late answers";
await fresh("/app#explore", one.token);
await js(`window._f = fetch; window.fetch = (u, o) => String(u).includes("/recipes/") ? new Promise(r => setTimeout(() => r(window._f(u, o)), 1200)) : window._f(u, o)`);
await js(`document.querySelector('#ls [data-go^="recipe/"]').click()`); await sleep(150); await js("history.back()");
await sleep(1800);
check("A recipe that loads after the person went back does not cover Explore", (await where()) === "#explore" && await js(`!!document.querySelector("#q") && !document.querySelector("#sv")`), await where());
await js("window.fetch = window._f");

step = "addresses";
await fresh("/app#nothing-here", one.token);
check("An unknown address becomes Home", await until("location.hash === '#home'"), await where());
await js("location.hash = 'login'");
check("Logged in, the login address becomes Home", await until("location.hash === '#home'"), await where());
await js("location.hash = 'recipe/not-a-recipe'");
check("A failed screen shows its message, Try again and Back", await until(`!!document.querySelector("#rt") && !!document.querySelector(".top [data-back]")`));
check("...and the tabs stay", await js(`document.querySelectorAll("#tabs a").length === 5`));
await js(`document.querySelector(".top [data-back]").click()`);
check("Back from the failed screen returns to the screen before", await until("location.hash === '#home'"), await where());

step = "cooking";
await call("/unlock/isombe", two.token, {});
await fresh("/app#recipe/isombe", two.token);
await js(`document.querySelector('[data-go="cooking/isombe/0"]').click()`); await until("location.hash === '#cooking/isombe/0'");
len = await js("history.length");
await js(`document.querySelector("#nx").click()`); await until("location.hash === '#cooking/isombe/1'");
check("Next step does not add a history step", (await js("history.length")) === len);
await js(`document.querySelector(".top [data-back]").click()`);
check("Close (✕) during cooking returns to the recipe", await until("location.hash === '#recipe/isombe' && !!document.querySelector('#sv')"), await where());
await js(`document.querySelector('[data-go="cooking/isombe/0"]').click()`); await until("location.hash === '#cooking/isombe/0'");
for (let i = 0; i < 40 && await js(`document.querySelector("#nx")?.textContent !== "Finish"`); i++) { await js(`document.querySelector("#nx").click()`); await sleep(250); }
await js(`document.querySelector("#nx").click()`); await until("!!document.querySelector('#sheet #sk')");
await js(`document.querySelector("#sheet #sk").click()`); await until("location.hash === '#home'");
await js("history.back()");
check("After finishing, browser Back returns to the recipe, not the last step", await until("location.hash === '#recipe/isombe'"), await where());

step = "week plan";
const week = await js(`new Date().toLocaleDateString("sv")`);
await call(`/plan/${week}`, two.token, {});
await call(`/plan/${week}`, two.token, {day: 0, recipe: "ugali"}, "PUT");
await fresh("/app#building", two.token);
check("The plan-building screen opened again goes to My plan", await until("location.hash === '#plan'"), await where());
check("...and does not make the week plan again", (await call(`/plan/${week}`, two.token)).days[0]?.dinner?.id === "ugali");

step = "choices";
await fresh("/app#me", two.token); await js(`document.querySelector("#ch").click()`); await until("location.hash === '#setup'");
await js(`document.querySelector("#sb").click()`);
check("My choices: Back on the first step returns to Me", await until("location.hash === '#me'"), await where());

step = "credits for a recipe";
await call("/unlock/ugali", two.token, {}); // with isombe before, the 10 welcome credits are spent
await fresh("/app#recipe/goat-brochettes", two.token);
await js(`document.querySelector("#un").click()`); await until(`!!document.querySelector('#sheet [data-go="wallet?for=recipe/goat-brochettes"]')`);
await js(`document.querySelector('#sheet [data-go^="wallet"]').click()`); await until("!!document.querySelector('#go')");
await js(`document.querySelector("#go").click()`); await until("!!document.querySelector('#ap')");
await js(`document.querySelector("#ap").click()`); await until("!!document.querySelector('#sheet [data-back]')");
await js(`document.querySelector("#sheet [data-back]").click()`);
check("After paying for credits from a recipe, one tap returns to that recipe", await until("location.hash === '#recipe/goat-brochettes' && !!document.querySelector('#un')"), await where());
await fresh("/app#wallet?for=recipe/goat-brochettes", two.token);
await js(`document.querySelector(".top [data-back]").click()`);
check("Wallet opened from such a link: Back goes to the recipe", await until("location.hash === '#recipe/goat-brochettes'"), await where());

step = "admin";
await fresh("/admin?period=all", null); await sleep(300);
check("Admin page logged out: Log in link returns to the dashboard", await js(`document.querySelector("#main a.btn").getAttribute("href")`) === "/app#login?next=%2Fadmin%3Fperiod%3Dall");
await js(`document.querySelector("#main a.btn").click()`); await until("location.hash.startsWith('#login')");
check("...and the app remembers to return there", await until(`sessionStorage.getItem("ya") === "/admin?period=all"`));
await js(`localStorage.setItem("yt", ${JSON.stringify(one.token)})`); await send("Page.reload"); // logging in again is checked above
check("After logging in, the admin page opens again with its filters", await until("location.pathname === '/admin' && location.search === '?period=all'"), await js("location.href"));
check("A normal account sees 'Admins only' and a way back, no admin data", await until(`document.body.textContent.includes("Admins only") && !!document.querySelector('#main a[href="/app"]') && !document.querySelector("#pdf")`));
check("The admin header links to the app", await js(`!!document.querySelector('header a[href="/app"]')`));

step = "phone size";
await send("Emulation.setDeviceMetricsOverride", {width: 360, height: 680, deviceScaleFactor: 2, mobile: true});
for (const theme of ["dark", "light"]) {
  await fresh("/app#activity", one.token); await js(`localStorage.setItem("yd", "${theme}")`); await send("Page.reload"); await until("!!document.querySelector('#al .item, #al .card')"); await sleep(600); // let the screen's slide-in finish
  const m = await js(`(() => { const b = document.querySelector(".top [data-back]").getBoundingClientRect(), t = document.querySelector("#tabs").getBoundingClientRect(), v = document.querySelector("#view").getBoundingClientRect(); return {b: [b.left, b.top, b.width, b.height], tabsBottom: t.bottom, viewBottom: v.bottom, tabsTop: t.top, h: innerHeight, w: innerWidth, sx: document.documentElement.scrollWidth}; })()`);
  check(`Phone (${theme}): Back is on screen and at least 44px`, m.b[0] >= 0 && m.b[1] >= 0 && m.b[2] >= 44 && m.b[3] >= 44, JSON.stringify(m));
  check(`Phone (${theme}): tabs are on screen and do not cover the page`, m.tabsBottom <= m.h + 1 && m.viewBottom <= m.tabsTop + 1 && m.sx <= m.w, JSON.stringify(m));
  if (shots) writeFileSync(join(shots, `nav-phone-${theme}.png`), Buffer.from((await send("Page.captureScreenshot")).data, "base64"));
}
await js(`localStorage.setItem("yd", "dark")`);

step = "end";
check("No JavaScript errors", !errors.length, errors.join(" | "));
console.log(failed.length ? `\n${failed.length} FAILED` : "\nALL PASSED");
ws.close(); proc.kill(); await sleep(500); try { rmSync(profile, {recursive: true, force: true}); } catch { /* the browser may still hold it */ }
process.exit(failed.length ? 1 : 0);
