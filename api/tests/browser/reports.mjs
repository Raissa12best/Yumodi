// Filtered reports in a real browser (headless Edge or Chrome): My activity and the admin Reports page, on a phone and
// a desktop, in light and dark. Filters are applied, combined, kept in the address, cleared; the CSV holds exactly the
// records counted on screen and the PDF downloads; Back goes where it should; the usual page checks (width, names,
// labels, tap size, contrast) run on both pages. Point it at a server with a throwaway database, never the demo one:
//   set DATABASE_URL=sqlite:///%TEMP%\nav-test.db  and  set YUMODI_ENV=dev  then  python -m uvicorn yumodi.main:app --port 8002
//   set JOURNEY_DB=sqlite:///%TEMP%\nav-test.db
//   node tests/browser/reports.mjs "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" http://127.0.0.1:8002
// It asks for 2 login codes.
import { spawn, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const [browser, base = "http://127.0.0.1:8002"] = process.argv.slice(2);
const API = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const DB = process.env.JOURNEY_DB, PY = process.env.JOURNEY_PYTHON ?? join(API, "..", "ai", ".venv", "Scripts", "python.exe");
if (!browser || !DB) { console.log("usage: set JOURNEY_DB=<the test server's DATABASE_URL>, then node reports.mjs <browser.exe> [server url]"); process.exit(2); }
if (/yumodi\.db/i.test(DB)) { console.log("JOURNEY_DB names the demo database. Use a throwaway database."); process.exit(2); }

const port = 9400 + Math.floor(Math.random() * 400), profile = mkdtempSync(join(tmpdir(), "yumodi-reports-")), saved = join(profile, "downloads");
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
  /* ---- Setup: a person with some activity, and an admin ---- */
  step = "setup";
  const name = `Report Person ${Date.now() % 100000}`, [boss, who] = [await account("Report Admin"), await account(name)];
  const g = spawnSync(PY, ["-m", "yumodi.grant", boss.phone], {cwd: API, env: {...process.env, DATABASE_URL: DB, YUMODI_ENV: "dev"}, encoding: "utf8"});
  check("Test admin made with the grant command", g.status === 0, g.stderr || g.stdout);
  await call("/unlock/isombe", who.token, {});
  await call("/chat", who.token, {text: "how much are beans"});
  const pay = (await call("/payments", who.token, {bundle: "starter"})).body;
  await call(`/payments/${pay.id}/confirm`, who.token, {});
  const count = sel => js(`(() => { const m = /([\\d,]+) matching/.exec(document.querySelector(${S(sel)})?.textContent ?? ""); return m ? +m[1].replace(/,/g, "") : -1; })()`);
  const lines = text => text.replace(/^﻿/, "").trim().split(/\r?\n/).length - 1;
  /* Reads the file an export button makes, at the link the page clicks. Chrome may stop a site's later downloads
     ("multiple files"), which says nothing about Yumodi, so the download folder itself is not used here. */
  const grab = async sel => {
    await js(`window.__got = null; if (!HTMLAnchorElement.prototype.__seen) { const o = HTMLAnchorElement.prototype.click; HTMLAnchorElement.prototype.click = function () { if (this.download && this.href.startsWith("blob:")) { const a = this; fetch(a.href).then(r => r.text()).then(x => { window.__got = {name: a.download, text: x}; }); } return o.call(this); }; HTMLAnchorElement.prototype.__seen = true; }`);
    await click(sel); await until("!!window.__got", 15000); return js("window.__got");
  };

  /* ---- My activity, on a phone in light and on a desktop in dark ---- */
  for (const [w, h, mobile, theme] of [[390, 844, true, "light"], [1280, 900, false, "dark"]]) {
    step = `my activity ${w} ${theme}`;
    await size(w, h, mobile);
    await as(who.token, "/app#me"); await js(`localStorage.setItem("yd", ${S(theme)}); location.reload()`); await until("!!document.querySelector('[data-go=activity]')");
    await click("[data-go=activity]"); await until("!!document.querySelector('#al')");
    await click('[data-p="all"]');
    check(`My activity (${w}): the count and the period are shown`, await until("/matching activities/.test(document.querySelector('#af').textContent) && /All time/.test(document.querySelector('#af').textContent)"));
    const all = await count("#af");
    await js(`{ const k = document.querySelector("#ki"); k.value = "g:money"; k.dispatchEvent(new Event("change")) }`);
    check(`My activity (${w}): a group filter goes into the address and narrows the list`, await until(`/group=money/.test(location.hash) && ${S(all)} > +(/([\\d,]+) matching/.exec(document.querySelector('#af').textContent)?.[1] ?? 1e9)`));
    await js(`document.querySelector("#aq").value = "credits"; document.querySelector("#sf").requestSubmit()`);
    check(`My activity (${w}): a search is added to the other filters`, await until(`/group=money/.test(location.hash) && /q=credits/.test(location.hash) && /Search: "credits"/.test(document.querySelector('#af').textContent)`));
    const n = await count("#af");
    let f = await grab("#csv");
    check(`My activity (${w}): the CSV holds exactly the matching activities`, !!f && lines(f.text) === n && f.name.endsWith(".csv"), f ? `${f.name}: ${lines(f.text)} rows, ${n} shown` : "nothing made");
    f = await grab("#pdf");
    check(`My activity (${w}): the PDF is made`, !!f && f.text.startsWith("%PDF") && f.name.endsWith(".pdf"), f?.name ?? "nothing made");
    check(`My activity (${w}): the filters are kept after exporting`, await until(`/group=money/.test(location.hash) && /q=credits/.test(location.hash) && document.querySelector("#pdf").textContent === "PDF"`));
    await js(`document.querySelector("#rh").open = true; document.querySelector("#rh").dispatchEvent(new Event("toggle"))`);
    check(`My activity (${w}): my report history lists the exports`, await until("/CSV/.test(document.querySelector('#rl').textContent) && /YMD-P-/.test(document.querySelector('#rl').textContent)"));
    await pageChecks(`My activity filtered (${w})`);
    await click("#rs");
    check(`My activity (${w}): Reset filters clears them`, await until("location.hash === '#activity?period=7d' && !document.querySelector('#rs') && document.querySelector('#aq').value === ''"));
    await click("[data-back]");
    check(`My activity (${w}): Back goes to Me`, await until("location.hash === '#me'"));
  }

  /* ---- Admin reports, on a desktop in light and on a phone in dark ---- */
  for (const [w, h, mobile, theme] of [[1280, 900, false, "light"], [390, 844, true, "dark"]]) {
    step = `admin reports ${w} ${theme}`;
    await size(w, h, mobile);
    await as(boss.token, "/admin"); await js(`localStorage.setItem("yd", ${S(theme)}); location.reload()`); await until("document.querySelectorAll('#cards .card').length > 0", 10000);
    await js(`location.hash = "reports?report=payments&period=all"`);
    check(`Admin reports (${w}): the report from the address opens with its own filters`, await until("/matching records/.test(document.querySelector('#rshown')?.textContent ?? '') && !!document.querySelector('[data-f=source]') && !document.querySelector('[data-f=role]')", 10000));
    await js(`{ const x = document.querySelector('[data-f=customer]'); x.value = ${S(name)}; x.dispatchEvent(new Event("change")) }`);
    await js(`{ const x = document.querySelector('[data-f=source]'); x.value = "credits"; x.dispatchEvent(new Event("change")) }`);
    check(`Admin reports (${w}): filters combine, in the address and in words`, await until(`/source=credits/.test(location.hash) && /customer=/.test(location.hash) && /Source: Credits and passes/.test(document.querySelector('#rshown').textContent) && /Customer/.test(document.querySelector('#rshown').textContent)`), await js("location.hash + ' | ' + document.querySelector('#rshown').textContent + ' | ' + document.querySelector('#rlist').textContent.slice(0, 120)"));
    const n = await count("#rshown");
    check(`Admin reports (${w}): the summary counts the same records as the list`, await js(`[...document.querySelectorAll('#rcards .card')].some(c => /Matching payments/.test(c.textContent) && c.querySelector('.v').textContent.trim() === ${S(String(n))})`));
    let f = await grab("#rcsv");
    check(`Admin reports (${w}): the CSV holds exactly the matching records`, !!f && lines(f.text) === n, f ? `${f.name}: ${lines(f.text)} rows, ${n} shown` : "nothing made");
    f = await grab("#rpdf");
    check(`Admin reports (${w}): the PDF is made`, !!f && f.text.startsWith("%PDF"), f?.name ?? "nothing made");
    check(`Admin reports (${w}): both exports are in the history with their record count`, await until(`/YMD-PAY-/.test(document.querySelector('#rhist').textContent) && /source: credits/.test(document.querySelector('#rhist').textContent)`));
    check(`Admin reports (${w}): the filters are kept after exporting`, /source=credits/.test(await js("location.hash")));
    await pageChecks(`Admin reports (${w})`);
    await js(`{ const k = document.querySelector('#rk'); k.value = "customers"; k.dispatchEvent(new Event("change")) }`);
    check(`Admin reports (${w}): another report shows only its own filters`, await until("/report=customers/.test(location.hash) && !!document.querySelector('[data-f=role]') && !document.querySelector('[data-f=source]') && /matching records/.test(document.querySelector('#rshown').textContent)"));
    await js(`{ const x = document.querySelector('[data-f=status]'); x.value = "suspended"; x.dispatchEvent(new Event("change")) }`);
    await until("/status=suspended/.test(location.hash)");
    await click("#rreset");
    check(`Admin reports (${w}): Reset filters clears them`, await until("location.hash === '#reports?report=customers&period=30d' && document.querySelector('[data-f=status]').value === ''"));
    await js(`location.hash = "reports?report=orders&period=custom&from=2021-01-01&to=2021-01-02"`);
    check(`Admin reports (${w}): no matches says so`, await until("/No records match/.test(document.querySelector('#rlist').textContent) && /0 matching records/.test(document.querySelector('#rshown').textContent)"));
    await js(`location.hash = "reports?report=orders&status=lost"`);
    check(`Admin reports (${w}): a bad filter is explained and nothing can be exported`, await until("/please choose from the list/.test(document.querySelector('#rlist').textContent) && document.querySelector('#rpdf').disabled"));
    await js("history.back()");
    check(`Admin reports (${w}): Back returns to the report before`, await until("/report=orders/.test(location.hash) && /period=custom/.test(location.hash)"));
  }
  const normal = await call("/admin/reports/payments/export?format=csv", who.token);
  check("A normal account calling an admin export directly is refused (403)", normal.status === 403);
} catch (e) {
  check(`The run reached its end (stopped at: ${step})`, false, String(e.stack ?? e).split("\n").slice(0, 3).join(" | "));
} finally {
  check("No JavaScript errors", !errors.length, errors.slice(0, 5).join(" | "));
  console.log(failed.length ? `\n${failed.length} FAILED` : "\nALL PASSED");
  ws.close(); proc.kill(); await sleep(500); try { rmSync(profile, {recursive: true, force: true}); } catch { /* the browser may still hold a file */ }
  process.exit(failed.length ? 1 : 0);
}
