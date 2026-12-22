"use strict";
/* The Yumodi phone app. Each screen is one function in SCREENS; the address (#home, #recipe/id) says which one is open. */
const $ = s => document.querySelector(s), $$ = s => [...document.querySelectorAll(s)], view = $("#view");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const rwf = n => Math.round(n).toLocaleString("en") + " RWF", WEEK = new Date().toLocaleDateString("sv");
const keep = (k, v) => { try { if (v === null) localStorage.removeItem(k); else if (v !== undefined) localStorage.setItem(k, v); return localStorage.getItem(k); } catch { return null; } };
let C, me = null, token = keep("yt"), lang = keep("yl") || "en", mood = null, chatLog = [], clock = null, cam = null, filters = {q: "", origin: "", fast: false, photo: false};
let act = {period: "7d", from: "", to: "", kind: "", status: "", q: "", sort: "new"}; // My activity filters

/* ---- Words: English is the key. Kinyarwanda and French must be checked by native speakers. ---- */
const WORDS = {rw: {Home:"Ahabanza", Explore:"Shakisha", "My plan":"Gahunda", Library:"Ibyanjye", Continue:"Komeza", "Phone number":"Nimero ya telefoni", "Enter your code":"Andika kode", "The code works for 5 minutes.":"Kode imara iminota 5.", "We sent a code by SMS to":"Twohereje kode kuri SMS kuri", "Send a new code":"Ohereza kode nshya", "A new code is on its way.":"Kode nshya iri mu nzira.", "Skip for now":"Simbuka", "Choose your language":"Hitamo ururimi", "Your name":"Izina ryawe", "People at home":"Abantu bo mu rugo", "Weekly budget":"Amafaranga y'icyumweru", "Anything you must avoid?":"Hari ibyo utarya?", "What shall we cook today?":"Duteke iki uyu munsi?", "Ask Yumodi":"Baza Yumodi", "Got food on the table?":"Ufite ibiryo ku meza?", "Take a photo":"Fata ifoto", "Use soon":"Koresha vuba", "More for you":"Ibindi byakunogera", "See recipe":"Reba uko bitekwa", "See all":"Reba byose", "Shopping list":"Urutonde rwo guhaha", "Plan my week":"Ntegurira icyumweru", "New plan":"Indi gahunda", Swap:"Hindura", "Food at home":"Ibiryo mu rugo", "What can I cook?":"Nateka iki?", Add:"Ongeraho", Send:"Ohereza", Ingredients:"Ibikoresho", Steps:"Uko bikorwa", Unlock:"Fungura", "Start cooking":"Tangira guteka", "Next step":"Intambwe ikurikira", Finish:"Soza", Back:"Subira inyuma", "Read aloud":"Soma n'ijwi", "Save recipe":"Bika", Saved:"Byabitswe", Wallet:"Ikofi", Pantry:"Ibiryo", News:"Amakuru", Me:"Njye", "Log out":"Sohoka", Language:"Ururimi", "Dark screen":"Ecran yijimye", "Large text":"Inyandiko nini", "My choices":"Ibyo nahisemo", "My activity":"Ibyo nakoze", Monday:"Ku wa mbere", Tuesday:"Ku wa kabiri", Wednesday:"Ku wa gatatu", Thursday:"Ku wa kane", Friday:"Ku wa gatanu", Saturday:"Ku wa gatandatu", Sunday:"Ku cyumweru", credits:"kredi", "at home":"irahari", "Delete my account":"Siba konti yanjye", "Permanently delete my account":"Siba burundu konti yanjye", "Cancel":"Reka", "This cannot be undone.":"Ntibishobora gusubizwaho.", "Your name, phone number, choices, food at home, week plans, saved and unlocked recipes, ratings, payments and activity history are deleted for good.":"Izina ryawe, nimero ya telefoni, ibyo wahisemo, ibiryo byo mu rugo, gahunda z'icyumweru, ibyo wabitse n'ibyo wafunguye, amanota, ubwishyu n'ibyo wakoze bisibwa burundu.", "You lose access at once. Unused credits and any weekly pass are lost.":"Uhita utakaza konti yawe. Kredi utakoresheje n'ifatabuguzi ry'icyumweru biratakara.", "You can join again with the same number, but as a new, empty account.":"Ushobora kongera kwiyandikisha ukoresheje nimero imwe, ariko nka konti nshya irimo ubusa.", "Orders you placed stay with the sellers for their records, without your name, number, address or notes.":"Ibyo watumije bigumana n'abacuruzi nk'inyandiko zabo, nta zina, nimero, aderesi cyangwa icyitonderwa byawe.", "First, confirm it is you":"Banza wemeze ko ari wowe", "For your safety, we send a new code to":"Kubw'umutekano wawe, twohereza kode nshya kuri", "Send me a code":"Nyoherereza kode", "Confirm":"Emeza", "Confirmed. You can delete your account now.":"Byemejwe. Ubu ushobora gusiba konti yawe.", "Type DELETE to confirm":"Andika DELETE kugira ngo wemeze", "Deleting…":"Birimo gusibwa…", "Your account was deleted.":"Konti yawe yasibwe."},
fr: {Home:"Accueil", Explore:"Explorer", "My plan":"Mon plan", Library:"Mes recettes", Continue:"Continuer", "Phone number":"Numéro de téléphone", "Enter your code":"Entrez votre code", "The code works for 5 minutes.":"Le code est valable 5 minutes.", "We sent a code by SMS to":"Nous avons envoyé un code par SMS au", "Send a new code":"Envoyer un nouveau code", "A new code is on its way.":"Un nouveau code arrive.", "Skip for now":"Passer", "Choose your language":"Choisissez votre langue", "Your name":"Votre nom", "People at home":"Personnes à la maison", "Weekly budget":"Budget de la semaine", "Anything you must avoid?":"Que devez-vous éviter ?", "What shall we cook today?":"Que cuisiner aujourd'hui ?", "Ask Yumodi":"Demander à Yumodi", "Got food on the table?":"Des aliments sur la table ?", "Take a photo":"Prendre une photo", "Use soon":"À utiliser vite", "More for you":"Plus pour vous", "See recipe":"Voir la recette", "See all":"Voir tout", "Shopping list":"Liste de courses", "Plan my week":"Planifier ma semaine", "New plan":"Nouveau plan", Swap:"Changer", "Food at home":"Aliments à la maison", "What can I cook?":"Que puis-je cuisiner ?", Add:"Ajouter", Send:"Envoyer", Ingredients:"Ingrédients", Steps:"Étapes", Unlock:"Débloquer", "Start cooking":"Commencer", "Next step":"Étape suivante", Finish:"Terminer", Back:"Retour", "Read aloud":"Lire à voix haute", "Save recipe":"Enregistrer", Saved:"Enregistrée", Wallet:"Portefeuille", Pantry:"Réserve", News:"Nouvelles", Me:"Moi", "Log out":"Se déconnecter", Language:"Langue", "Dark screen":"Écran sombre", "Large text":"Grand texte", "My choices":"Mes choix", "My activity":"Mon activité", Monday:"Lundi", Tuesday:"Mardi", Wednesday:"Mercredi", Thursday:"Jeudi", Friday:"Vendredi", Saturday:"Samedi", Sunday:"Dimanche", credits:"crédits", "at home":"à la maison", "Delete my account":"Supprimer mon compte", "Permanently delete my account":"Supprimer définitivement mon compte", "Cancel":"Annuler", "This cannot be undone.":"Cette action est définitive.", "Your name, phone number, choices, food at home, week plans, saved and unlocked recipes, ratings, payments and activity history are deleted for good.":"Votre nom, numéro de téléphone, choix, aliments à la maison, plans de la semaine, recettes enregistrées et débloquées, notes, paiements et historique d'activité sont supprimés pour toujours.", "You lose access at once. Unused credits and any weekly pass are lost.":"Vous perdez l'accès tout de suite. Les crédits non utilisés et le pass de la semaine sont perdus.", "You can join again with the same number, but as a new, empty account.":"Vous pourrez revenir avec le même numéro, mais avec un nouveau compte vide.", "Orders you placed stay with the sellers for their records, without your name, number, address or notes.":"Vos commandes restent chez les vendeurs pour leurs comptes, sans votre nom, numéro, adresse ni remarques.", "First, confirm it is you":"D'abord, confirmez que c'est vous", "For your safety, we send a new code to":"Pour votre sécurité, nous envoyons un nouveau code au", "Send me a code":"Envoyez-moi un code", "Confirm":"Confirmer", "Confirmed. You can delete your account now.":"Confirmé. Vous pouvez maintenant supprimer votre compte.", "Type DELETE to confirm":"Tapez DELETE pour confirmer", "Deleting…":"Suppression…", "Your account was deleted.":"Votre compte a été supprimé."}};
const t = s => WORDS[lang]?.[s] ?? s, food = id => { const f = C.foods.find(f => f.id === id); return f ? (f[lang] ?? f.en)[0] ?? f.en[0] : id; };
/* Breakfast, lunch and dinner. REVIEW TRANSLATION: the Kinyarwanda here still needs a native speaker's check. */
Object.assign(WORDS.rw, {Breakfast:"Ifunguro rya mu gitondo", Lunch:"Ifunguro rya saa sita", Dinner:"Ifunguro rya nimugoroba", "To buy":"Ibyo kugura", Worth:"Agaciro", "per person":"ku muntu", people:"abantu", left:"bisigaye", "over budget":"birenze ingengo y'imari", "No price yet":"Nta giciro kiraboneka", "At home":"Biri mu rugo", "New plan for this day":"Gahunda nshya y'uyu munsi", "Plan today only":"Tegura uyu munsi gusa", "Shopping list for this day":"Ibyo guhaha uyu munsi", "Estimated shopping cost":"Igiteranyo giteganyijwe cyo guhaha", "Daily budget":"Ingengo y'imari y'umunsi", Week:"Icyumweru", Amount:"Ingano", Substitutions:"Ibisimbura", "Seller price":"Igiciro cy'umucuruzi", "Checked at the market":"Cyagenzuwe ku isoko", "Published report":"Raporo yatangajwe", "Reference estimate":"Igereranya", "Demo sample price":"Igiciro cy'igerageza", "Historical survey":"Ubushakashatsi bwa kera", "No quantity in the recipe":"Ingano ntiyanditse", "Not in the food list":"Ntibiri ku rutonde"});
Object.assign(WORDS.fr, {Breakfast:"Petit-déjeuner", Lunch:"Déjeuner", Dinner:"Dîner", "To buy":"À acheter", Worth:"Valeur", "per person":"par personne", people:"personnes", left:"restant", "over budget":"au-dessus du budget", "No price yet":"Pas encore de prix", "At home":"À la maison", "New plan for this day":"Nouveau plan pour ce jour", "Plan today only":"Planifier aujourd'hui seulement", "Shopping list for this day":"Liste de courses du jour", "Estimated shopping cost":"Coût estimé des courses", "Daily budget":"Budget du jour", Week:"Semaine", Amount:"Quantité", Substitutions:"Remplacements", "Seller price":"Prix du vendeur", "Checked at the market":"Vérifié au marché", "Published report":"Rapport publié", "Reference estimate":"Estimation de référence", "Demo sample price":"Prix d'exemple (démo)", "Historical survey":"Enquête historique", "No quantity in the recipe":"Quantité non donnée", "Not in the food list":"Hors de la liste des aliments"});
Object.assign(WORDS.rw, {Today:"Uyu munsi", "7 days":"Iminsi 7", "30 days":"Iminsi 30", "This month":"Uku kwezi", "This year":"Uyu mwaka", "All time":"Igihe cyose", "Choose dates":"Hitamo amatariki", Activity:"Igikorwa", Status:"Uko bihagaze", "All activity":"Ibikorwa byose", "Any status":"Uko byaba bihagaze kose", "Search your activity":"Shakisha mu byo wakoze", Search:"Shakisha", "Sort order":"Uko bikurikirana", "Newest first":"Ibishya mbere", "Oldest first":"Ibya kera mbere", "By type":"Ukurikije ubwoko", "Reset filters":"Siba amahitamo", "Export filtered report":"Kuramo raporo y'ibyo wahisemo", "The file holds every matching activity, not only this screen.":"Dosiye irimo ibikorwa byose bihuye n'amahitamo, si ibiri kuri iyi paji gusa.", "Reports you made":"Raporo wakoze", "matching activities":"ibikorwa bihuye", "not made":"ntiyakozwe", "No reports yet.":"Nta raporo uraakora.", "Preparing…":"Birategurwa…", Groups:"Amatsinda", "One kind":"Ubwoko bumwe", "Nothing matches these filters.":"Nta kintu gihuye n'amahitamo yawe.", "Try a longer time, another activity or Reset filters. An export now would hold no records.":"Gerageza igihe kirekire, ikindi gikorwa cyangwa usibe amahitamo. Raporo ubu ntiyagira icyo irimo.", Account:"Konti", Logins:"Kwinjira", "Questions to Yumodi":"Ibibazo kuri Yumodi", "Recipes and cooking":"Uko bitekwa no guteka", "Credits, passes and payments":"Kredi, ifatabuguzi n'ubwishyu", "Marketplace orders":"Ibyatumijwe ku isoko", Feedback:"Ibitekerezo"});
Object.assign(WORDS.fr, {Today:"Aujourd'hui", "7 days":"7 jours", "30 days":"30 jours", "This month":"Ce mois-ci", "This year":"Cette année", "All time":"Depuis le début", "Choose dates":"Choisir les dates", Activity:"Activité", Status:"Statut", "All activity":"Toute l'activité", "Any status":"Tout statut", "Search your activity":"Chercher dans votre activité", Search:"Chercher", "Sort order":"Ordre de tri", "Newest first":"Plus récent d'abord", "Oldest first":"Plus ancien d'abord", "By type":"Par type", "Reset filters":"Effacer les filtres", "Export filtered report":"Exporter le rapport filtré", "The file holds every matching activity, not only this screen.":"Le fichier contient toute l'activité correspondante, pas seulement cet écran.", "Reports you made":"Vos rapports", "matching activities":"activités correspondantes", "not made":"non créé", "No reports yet.":"Aucun rapport pour l'instant.", "Preparing…":"Préparation…", Groups:"Groupes", "One kind":"Un seul type", "Nothing matches these filters.":"Rien ne correspond à ces filtres.", "Try a longer time, another activity or Reset filters. An export now would hold no records.":"Essayez une période plus longue, une autre activité ou effacez les filtres. Un export maintenant serait vide.", Account:"Compte", Logins:"Connexions", "Questions to Yumodi":"Questions à Yumodi", "Recipes and cooking":"Recettes et cuisine", "Credits, passes and payments":"Crédits, pass et paiements", "Marketplace orders":"Commandes au marché", Feedback:"Avis"});
const SLOTS = ["breakfast", "lunch", "dinner"], SLOT = {breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner"};
const amount = g => g == null ? "" : g >= 1000 ? (g / 1000).toFixed(1).replace(/\.0$/, "") + " kg" : Math.round(g) + " g";
/* Where a price comes from, in words: its kind, market and date, and a warning when it is old. Never "today's price". */
const src = pr => pr ? `${t(pr.label)} · ${esc(pr.market)} · ${esc(pr.observed)}${pr.stale ? " · " + t("Price may be outdated") : ""}${pr.demo && pr.kind !== "demo" ? " · Demo" : ""}` : t("No price yet");
const short = n => t(DAYS[n]).replace("Ku wa ", "").replace("Ku ", "").slice(0, 3);
const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"], today = (new Date().getDay() + 6) % 7;
const MOOD = {comfort:"Comfort", quick:"Quick", budget:"Low cost", fresh:"Fresh & light", strong:"High protein", family:"Family", festive:"Party"};
const AVOID = {peanuts:"Peanuts", dairy:"Milk", gluten:"Gluten (wheat)", fish:"Fish and shellfish", eggs:"Eggs", halal:"Pork and alcohol", vegetarian:"All meat and fish", pescatarian:"Meat, but fish is fine"};
const FLAGS = {peanuts:["nuts"], dairy:["milk"], gluten:["gluten"], fish:["fish"], eggs:["egg"], halal:["pork", "alcohol"], vegetarian:["meat", "fish"], pescatarian:["meat"]};
const P = {home:"M3 11 12 4l9 7v9h-6v-6H9v6H3z", search:"M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zm5 12 5 5", cam:"M4 8h4l2-3h4l2 3h4v11H4zm8 2a3.5 3.5 0 1 0 0 7 3.5 3.5 0 0 0 0-7z", cal:"M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", book:"M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3z", back:"m15 5-7 7 7 7", bell:"M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 21h4", user:"M12 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM4 21c0-4 4-6 8-6s8 2 8 6", heart:"M12 20S4 15 4 9a4 4 0 0 1 8-1 4 4 0 0 1 8 1c0 6-8 11-8 11z", coin:"M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zm0 4v8m-3-4h6", basket:"M4 9h16l-2 11H6zM8 9l4-5 4 5", chat:"M4 5h16v11H9l-5 4z", lock:"M6 11h12v9H6zM8 11V8a4 4 0 1 1 8 0v3", map:"M12 21s-7-6-7-11a7 7 0 1 1 14 0c0 5-7 11-7 11zm0-13a2 2 0 1 0 0 4 2 2 0 0 0 0-4z", check:"m5 12 5 5 9-10", filter:"M4 7h16M7 12h10M10 17h4"};
const ic = n => `<svg class="i" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[n]}"/></svg>`;

/* ---- Talking to the server ---- */
const STALE = Object.assign(Error("This screen was left."), {stale: true});
async function api(path, o = {}) {
  const h = token ? {Authorization: "Bearer " + token} : {}, n = drawn;
  if (o.json) { h["Content-Type"] = "application/json"; o.body = JSON.stringify(o.json); o.method ??= "POST"; }
  let r; try { r = await fetch(path, {...o, headers: h}); } catch { throw n !== drawn && !o.method ? STALE : Error("Cannot reach Yumodi. Is the server running?"); }
  if (n !== drawn && !o.method) throw STALE; // a reading that arrives after the person moved on must not draw over the new screen
  const d = await r.json().catch(() => ({}));
  if (r.status === 401 && token && path !== "/login") { logout(); throw Error("Please log in again."); } // a wrong code while logged in (Delete my account) is not a lost login
  if (r.status === 403 && token && String(d.detail).startsWith("Your account is suspended")) { logout(); throw Error(d.detail); }
  if (!r.ok) throw Object.assign(Error(typeof d.detail === "string" ? d.detail : "Please check what you typed."), {status: r.status});
  return d;
}
/* Saves a file the server makes for this person, such as a PDF report, under the name the server gives it. */
async function download(path) {
  let r; try { r = await fetch(path, {headers: token ? {Authorization: "Bearer " + token} : {}}); } catch { throw Error("Cannot reach Yumodi. Is the server running?"); }
  if (r.status === 401 && token) { logout(); throw Error("Please log in again."); }
  if (!r.ok) { const d = await r.json().catch(() => ({})); throw Error(typeof d.detail === "string" ? d.detail : "We could not make the report. Please try again."); }
  const a = Object.assign(document.createElement("a"), {href: URL.createObjectURL(await r.blob()), download: r.headers.get("x-report-filename") ?? "Yumodi_report.pdf"});
  document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
/* After a change is saved, draws the screen again, but only if the person is still on it: a slow answer must not cover the screen they moved to. */
const redraw = async (write, f) => { const h = location.hash; await write; if (location.hash === h) await f(); };
const toast = m => { const e = $("#toast"); e.textContent = m; e.style.display = "block"; clearTimeout(toast.t); toast.t = setTimeout(() => e.style.display = "none", 2000); };
const run = f => async (...a) => { try { await f(...a); } catch (e) { if (!e.stale) toast(e.message); } };
/* The signed-in person, in the language saved on their account (chosen in setup or Me, perhaps on another phone). */
function own(m) { me = m; if (m.prefs.lang) { lang = m.prefs.lang; keep("yl", lang); } }
/* What this phone keeps for the signed-in person: the basket, its recipe, chosen sellers, items already bought, the
   delivery address and the shopping-list ticks. Forgotten at logout and deletion, so the next person on the phone starts clean. */
const MINE = ["yb", "ybr", "ybs", "ybd", "yaddr", "yc", "yp", "ydist"];
function logout() { token = me = null; chatLog = []; keep("yt", null); for (const k of MINE) keep(k, null); go("welcome"); }

/* ---- Where the person is. The address says the screen; each app screen in the browser history has a number (at),
   so Back knows whether an app screen is behind it, and falls back to the screen's parent (UP) when it was opened directly. ---- */
let at = 0, started = false, swapping = false, drawn = 0; const scrolls = {};
const go = h => location.hash === "#" + h ? render() : location.hash = h;
const swap = h => { if (location.hash === "#" + h) return render(); swapping = true; location.replace("#" + h); }; // instead of this screen, no new history step
const UP = {login: "welcome", code: "login", setup: "me", cook: "explore", book: "explore", snap: "home", pantry: "home", results: "pantry", chat: "home", shop: "plan", meal: "plan", markets: "shop", recipe: "home", wallet: "home", news: "home", activity: "me", delete: "me", me: "home"};
const SECTION = {cook: "explore", book: "explore", shop: "plan", meal: "plan", markets: "plan"}; // the tab to light up on screens under it
const route = () => { const [path, q = ""] = location.hash.slice(1).split("?"), [name, ...args] = path.split("/"); return {name, args, query: new URLSearchParams(q)}; };
const forRecipe = q => /^recipe\/[\w-]+$/.test(q.get("for") ?? "") ? q.get("for") : null; // wallet?for=recipe/x: came to buy credits for that recipe
function up() { const {name, args, query} = route(); return name === "cooking" ? "recipe/" + args[0] : name === "wallet" && forRecipe(query) || UP[name] || "home"; }
function back() { if (at > 0) history.back(); else swap(up()); }
const note = q => { try { history.replaceState(history.state, "", location.hash.split("?")[0] + (String(q) ? "?" + q : "")); } catch { /* the browser limits how often */ } }; // filters into the address, no history step
/* Where to go after logging in: a screen of this app, or the admin page (only that page, never another site). */
const later = v => { try { if (v === undefined) return sessionStorage.getItem("ya"); v ? sessionStorage.setItem("ya", v) : sessionStorage.removeItem("ya"); } catch { /* private mode */ } };
function arrive() { const a = later(); later(null); if (/^\/admin(\?|$)/.test(a ?? "")) location.assign(a); else swap(a || "home"); }
const mark = (kind, item, value = 1) => api("/marks", {json: {kind, item, value}});

/* ---- Small pieces ---- */
const pic = (r, c = "") => r.photo ? `<img class="${c}" src="/photos/${r.photo}.jpg" alt="${esc(r.name)}" loading="lazy">` : `<div class="nopic ${c}">${esc(r.name)}</div>`;
const time = r => r.minutes ? r.minutes + " min" + (r.minutes_ai ? " (AI estimate)" : "") + (r.waits ? " + soaking or resting" : "") : "";
const cost = c => c.main ? `at least ${rwf(c.rwf)}` : "main price not known";
const why = r => [r.have?.length && "uses your " + r.have.slice(0, 3).map(food).join(", "), r.why?.mood >= .7 && mood && "fits " + MOOD[mood].toLowerCase(), r.why?.taste >= .6 && "like dishes you rated well"].filter(Boolean).join(" · ");
const item = (r, a = `data-go="recipe/${r.id}"`) => `<button class="item" ${a}>${pic(r, "th")}<span class="grow"><b>${esc(r.name)}</b><br><span class="tiny mute">${[r.origin, time(r), cost(r.cost)].filter(Boolean).join(" · ")}</span>${why(r) ? `<br><span class="tiny b green">${esc(why(r))}</span>` : ""}</span></button>`;
const top_ = (h, right = "") => `<div class="top"><button class="ic" data-back aria-label="${t("Back")}">${ic("back")}</button><h1>${h}</h1>${right}</div>`;
const shortTime = r => r.minutes ? (r.minutes_ai ? "about " : "") + r.minutes + " min" + (r.waits ? " + waiting" : "") : "";
const chips = (list, on, attr) => list.map(([k, n]) => `<button class="chip" ${attr}="${k}" aria-pressed="${on(k)}">${esc(n)}</button>`).join("");
const safe = r => !r.flags.some(f => (me?.prefs.avoid ?? []).some(a => FLAGS[a].includes(f)));
const byId = id => C.recipes.find(r => r.id === id);
function set(html) { drawn++; view.innerHTML = `<div class="s">${html}</div>`; view.scrollTop = 0; view.classList.remove("in"); void view.offsetWidth; view.classList.add("in"); }
let lastFocus;
function sheet(html) { lastFocus = document.activeElement; $("#sheet").innerHTML = `<div class="s">${html}</div>`; $("#bd").classList.add("on"); $("#sheet").focus(); }
function close_() { $("#bd").classList.remove("on"); clearInterval(sheet.t); lastFocus?.focus?.(); }
$("#bd").onclick = e => { if (e.target.id === "bd") close_(); };
addEventListener("keydown", e => { if (e.key === "Escape") close_(); });
const stop = () => { clearInterval(clock); window.speechSynthesis?.cancel(); cam?.getTracks().forEach(x => x.stop()); cam = null; };
document.addEventListener("click", e => { const b = e.target.closest("[data-go],[data-back],[data-close]"); if (!b) return; if (b.dataset.go !== undefined) { close_(); go(b.dataset.go); } else if ("back" in b.dataset) back(); else close_(); });

/* ---- Welcome and login ---- */
const OPEN = new Set(["splash", "welcome", "login", "code"]);
let slide = 0, login = {}, setup = {}, planNow = false, homeAsks = 0;
const SLIDES = [["ai-isombe", "Cook with what you have", "Take a photo of your food and get meals you can cook today."], ["ai-market", "Know the price first", "Real market prices from the World Food Programme, next to every plan."], ["ai-githeri", "Your week, planned", "Seven dinners for your family, with your budget in mind."]];
const SCREENS = {
  splash() { set(`<div class="center" style="padding:200px 0 120px"><div class="logo" style="font-size:64px">yum<i></i>di</div><p class="mute" style="margin-top:14px">Food that matches your mood</p></div><button class="btn wide" data-go="welcome">${t("Continue")}</button>`); },
  welcome() {
    const [p, h, d] = SLIDES[slide];
    set(`<div class="row bt"><span class="logo">yum<i></i>di</span><div class="row" style="gap:4px">${chips([["rw", "RW"], ["en", "EN"], ["fr", "FR"]], k => k === lang, "data-l")}</div></div><div class="card p0"><div class="hero" style="height:380px"><img src="/photos/${p}.jpg" alt=""><span class="aimark">AI picture</span></div><div style="padding:20px"><h1>${h}</h1><p class="mute" style="margin-top:8px">${d}</p></div></div><div class="seg" style="width:90px;margin-inline:auto">${SLIDES.map((_, n) => `<i class="${n === slide ? "on" : ""}"></i>`).join("")}</div><button class="btn wide" id="nx">${t("Continue")}</button><button class="btn wide line" data-go="login">I already have an account</button>`);
    $("#nx").onclick = () => slide < 2 ? (slide++, SCREENS.welcome()) : (slide = 0, go("login"));
    $$("[data-l]").forEach(b => b.onclick = () => { lang = b.dataset.l; keep("yl", lang); SCREENS.welcome(); });
  },
  login() {
    set(`${top_("")}<div class="center"><h1>Welcome to Yumodi</h1><p class="mute" style="margin-top:8px">New or coming back, start with your phone number.</p></div><form class="card s" id="f"><div><label class="l" for="ph">${t("Phone number")}</label><div class="row"><span class="pill">RW +250</span><input class="field grow" id="ph" inputmode="tel" autocomplete="tel" placeholder="78 123 4567"></div></div><button class="btn wide">${t("Continue")}</button></form><div class="item"><img class="th" src="/photos/ai-goat-brochettes.jpg" alt="Goat brochettes"><span class="small"><b>${C.recipes.length} open recipes</b><br><span class="mute">Every one shows who wrote it.</span></span></div>`);
    $("#f").onsubmit = run(async e => { e.preventDefault(); login = await api("/login/code", {json: {phone: $("#ph").value}}); login.typed = ""; go("code"); });
  },
  code() {
    if (!login.phone) return swap("login");
    set(`${top_("")}<div class="center"><h1>${t("Enter your code")}</h1><p class="mute">${esc(login.phone)}</p></div><div class="otp" id="otp" aria-live="polite"></div><div class="card tintc center small">${login.test_code ? `${login.sms_failed ? "Test mode: the SMS could not be sent." : "Test mode: no SMS is sent."}<br>Your code is <b id="tc">${esc(login.test_code)}</b>` : `${t("We sent a code by SMS to")} ${esc(login.phone)}.`}<br>${t(`The code works for ${login.minutes ?? 5} minutes.`)}</div><button class="btn wide line" id="rs" type="button" disabled>${t("Send a new code")}</button><button class="btn wide" id="ok">${t("Continue")}</button><div class="keys">${[1, 2, 3, 4, 5, 6, 7, 8, 9, "", 0, "⌫"].map(k => k === "" ? "<span></span>" : `<button data-k="${k}" ${k === "⌫" ? 'aria-label="Delete"' : ""}>${k}</button>`).join("")}</div>`);
    const draw = () => { $("#otp").innerHTML = [0, 1, 2, 3, 4, 5].map(n => `<span class="${n === login.typed.length ? "on" : ""}">${login.typed[n] ?? ""}</span>`).join(""); $("#ok").disabled = login.typed.length < 6; };
    const key = k => { if (k === "⌫") login.typed = login.typed.slice(0, -1); else if (login.typed.length < 6) login.typed += k; draw(); if (login.typed.length === 6 && k !== "⌫") enter(); };
    const enter = run(async () => { try { const r = await api("/login", {json: {phone: login.phone, code: login.typed}}); token = r.token; keep("yt", token); if (r.new) { me = r.me; setup = {step: 0, name: "", ...me.prefs, lang, fresh: true}; swap("setup"); } else { own(r.me); arrive(); } } catch (e) { login.typed = ""; draw(); throw e; } });
    $$("[data-k]").forEach(b => b.onclick = () => key(b.dataset.k)); $("#ok").onclick = enter; draw();
    // A new code may be asked for once the server's wait is over; until then the button counts down.
    const ready = (login.at ??= Date.now()) + (login.resend_seconds ?? 60) * 1000, rs = $("#rs");
    const tick = () => { if (!document.body.contains(rs)) return; const left = Math.ceil((ready - Date.now()) / 1000); rs.disabled = left > 0; rs.textContent = t("Send a new code") + (left > 0 ? ` (${left})` : ""); if (left > 0) setTimeout(tick, 1000); };
    tick();
    rs.onclick = run(async () => { rs.disabled = true; login = {...await api("/login/code", {json: {phone: login.phone}}), typed: "", at: Date.now()}; toast(t("A new code is on its way.")); SCREENS.code(); });
    SCREENS.key = e => { if (location.hash === "#code" && (/^\d$/.test(e.key) || e.key === "Backspace")) key(e.key === "Backspace" ? "⌫" : e.key); };
  },
  setup() {
    if (setup.step === undefined) setup = {step: 0, name: me.name, ...me.prefs, lang};
    const steps = ["lang", ...(C.moods.length ? ["moods"] : []), "house", "avoid"], s = steps[setup.step], tog = (k, v) => setup[k] = setup[k].includes(v) ? setup[k].filter(x => x !== v) : [...setup[k], v];
    const opt = (k, n, on, d = "") => `<button class="opt" data-v="${k}" aria-pressed="${on}"><span class="o"></span><span><b>${n}</b>${d ? `<br><span class="small mute">${d}</span>` : ""}</span></button>`;
    const body = {lang: () => `<h1>${t("Choose your language")}</h1><p class="mute">You can change it any time.</p><div>${opt("rw", "Ikinyarwanda", setup.lang === "rw")}${opt("en", "English", setup.lang === "en")}${opt("fr", "Français", setup.lang === "fr")}</div>`,
      moods: () => `<h1>How do you like to cook?</h1><div>${C.moods.map(m => opt(m, MOOD[m], setup.moods.includes(m))).join("")}</div>`,
      house: () => `<h1>About your home</h1><img src="/photos/ai-market.jpg" alt="Market vegetables (AI picture)" style="height:130px;width:100%;object-fit:cover;border-radius:24px"><div><label class="l" for="nm">${t("Your name")}</label><input class="field" id="nm" maxlength="60" value="${esc(setup.name)}"></div><div class="card"><b>${t("People at home")}</b><div class="row bt" style="margin-top:10px"><button class="ic" id="mn" aria-label="Fewer people" style="background:var(--raise)">−</button><span class="big" id="pp">${setup.people}</span><button class="ic" id="pl" aria-label="More people" style="background:var(--brand);color:var(--onbrand)">+</button></div></div><div class="card"><b>${t("Weekly budget")}</b><div class="big center" id="bv">${rwf(setup.budget)}</div><input type="range" id="bd2" min="5000" max="100000" step="1000" value="${setup.budget}" aria-label="${t("Weekly budget")}"><div class="chips wrap" style="justify-content:center">${chips([[15000, "15,000"], [30000, "30,000"], [70000, "70,000"]], k => k === setup.budget, "data-b")}</div></div>`,
      avoid: () => `<h1>${t("Anything you must avoid?")}</h1><p class="mute">Yumodi leaves these out every time. Always check labels yourself if you have an allergy.</p><div>${Object.entries(AVOID).map(([k, n]) => opt(k, n, setup.avoid.includes(k))).join("")}</div>`}[s];
    const prev = setup.step > 0 || !setup.fresh; // a new account has no screen behind its first step
    set(`<div class="row bt">${prev ? `<button class="ic" id="sb" aria-label="${t("Back")}">${ic("back")}</button>` : ""}<span class="tiny b brand grow">STEP ${setup.step + 1} OF ${steps.length}</span><button class="small b brand" id="sk" style="min-height:44px">${t("Skip for now")}</button></div><div class="seg">${steps.map((_, n) => `<i class="${n <= setup.step ? "on" : ""}"></i>`).join("")}</div>${body()}<button class="btn wide" id="nx">${t("Continue")}</button>`);
    $$("[data-v]").forEach(b => b.onclick = () => { if (s === "lang") { setup.lang = lang = b.dataset.v; keep("yl", lang); SCREENS.setup(); } else { tog(s === "moods" ? "moods" : "avoid", b.dataset.v); b.setAttribute("aria-pressed", b.getAttribute("aria-pressed") !== "true"); } });
    if (s === "house") { const n = d => { setup.people = Math.min(20, Math.max(1, setup.people + d)); $("#pp").textContent = setup.people; }, bud = v => { setup.budget = +v; $("#bv").textContent = rwf(v); $("#bd2").value = v; $$("[data-b]").forEach(b => b.setAttribute("aria-pressed", +b.dataset.b === +v)); }; $("#mn").onclick = () => n(-1); $("#pl").onclick = () => n(1); $("#bd2").oninput = e => bud(e.target.value); $$("[data-b]").forEach(b => b.onclick = () => bud(b.dataset.b)); $("#nm").oninput = e => setup.name = e.target.value; }
    const next = run(async () => { if (setup.step < steps.length - 1) { setup.step++; return SCREENS.setup(); } const {name, people, budget, avoid, moods} = setup; me = await api("/me", {method: "PATCH", json: {name, people, budget, avoid, moods, lang}}); setup = {}; mood = null; planNow = true; swap("building"); });
    $("#nx").onclick = next; $("#sk").onclick = next;
    if (prev) $("#sb").onclick = () => { if (setup.step > 0) { setup.step--; SCREENS.setup(); } else { setup = {}; back(); } }; // first step: leave without saving
  },
  async building() {
    if (!planNow) return swap("plan"); // only right after setup: coming back here must not make the week plan again
    planNow = false;
    const L = ["Your choices are saved", "Food to avoid is blocked", "Planning breakfast, lunch and dinner", "Adding prices and their sources"];
    set(`<div class="center" style="padding-top:40px"><h1>Building your plan…</h1></div><div class="card"><div class="bar"><i id="pb" style="width:20%"></i></div><br><ul class="s">${L.map((x, n) => `<li class="row small" id="l${n}">${n < 2 ? `<span class="green">${ic("check")}</span>` : '<span style="width:20px"></span>'}${x}</li>`).join("")}</ul></div><div id="done"></div>`);
    const p = await api("/plan/" + WEEK, {json: {}}); for (const n of [2, 3]) $("#l" + n).innerHTML = `<span class="green">${ic("check")}</span>${L[n]}`; $("#pb").style.width = "100%";
    $("#done").innerHTML = `<div class="card tintc"><h2 class="brand">Your gift: ${me.credits} credits</h2><p class="small" style="margin:8px 0">${p.days.reduce((a, d) => a + SLOTS.filter(k => d[k]).length, 0)} meals are planned. Use your credits to open guided cooking.</p></div><br><button class="btn wide" id="cn">${t("Continue")}</button>`;
    $("#cn").onclick = arrive;
  },
  /* ---- Home ---- */
  async home() {
    const ask = ++homeAsks, d = await api("/home" + (mood ? "?mood=" + mood : ""));
    if (ask !== homeAsks) return; // a newer mood was tapped while this one loaded: that one draws the screen
    if (C.moods.length) mood = d.mood;
    const [a, ...rest] = d.picks, pl = d.plan, plan = pl?.days[today], any = x => x && SLOTS.some(k => x[k]);
    set(`<div class="row bt"><span class="logo">yum<i></i>di</span><div class="row"><a class="pill" href="#wallet" style="text-decoration:none;min-height:44px">${ic("coin")} ${me.pass ? "Pass" : me.credits}</a><a class="ic" href="#news" aria-label="${t("News")}" style="color:inherit">${ic("bell")}<span class="dot"></span></a><a class="ic" href="#me" aria-label="${t("Me")}" style="color:inherit">${ic("user")}</a></div></div>
    <div><h1>Mwiriwe${me.name ? ", " + esc(me.name.split(" ")[0]) : ""}</h1><p class="mute">${t("What shall we cook today?")}</p></div>
    ${C.moods.length ? `<div class="chips">${chips(C.moods.map(m => [m, MOOD[m]]), k => k === mood, "data-m")}</div>` : ""}
    ${a ? `<div class="card p0"><div class="hero">${pic(a)}<div class="tl">${time(a) ? `<span class="glass">${shortTime(a)}</span>` : ""}<span class="glass">${esc(a.origin)}</span></div>${a.photo ? '<span class="aimark">AI picture</span>' : ""}</div><div style="padding:18px" class="s"><h2>${esc(a.name)}</h2><p class="small mute">${cost(a.cost)}${why(a) ? `<br><span class="green b">${esc(why(a))}</span>` : ""}</p><button class="btn wide" data-go="recipe/${a.id}">${t("See recipe")}</button></div></div>` : '<div class="card">No recipe fits your choices. Change them in Me.</div>'}
    <div class="card"><button class="field row" data-go="chat"><span class="brand">${ic("chat")}</span><span class="mute">${t("Ask Yumodi")}…</span></button><div class="chips wrap" style="margin-top:10px"><button class="chip" data-say="I have eggs and tomatoes">Eggs and tomatoes</button><button class="chip" data-say="how much is rice">Price of rice</button></div></div>
    <div class="card tintc row"><div class="grow"><h2>${t("Got food on the table?")}</h2><p class="small mute" style="margin:6px 0 14px">The photo AI finds what you can cook.</p><button class="btn small" data-go="snap">${t("Take a photo")}</button></div><span class="brand" style="font-size:44px">${ic("cam")}</span></div>
    <div class="card" id="today"><div class="row bt"><h2>${t("Prices today")}</h2><a class="btn small line" href="#market">${t("Market")}</a></div><div class="chips" style="margin-top:10px"><span class="chip">…</span></div></div>
    <div class="card"><div class="row bt"><h2>${t("My plan")}</h2><a class="small b" href="#plan">${t("See all")}</a></div><div class="days" style="margin:12px 0">${DAYS.map((x, n) => `<span class="${n === today ? "on" : ""}">${short(n)}<b>${any(pl?.days[n]) ? "•" : "–"}</b></span>`).join("")}</div>${any(plan) ? `<p class="small">${SLOTS.filter(k => plan[k]).map(k => `<b>${t(SLOT[k])}</b>: ${esc(plan[k].name)}`).join("<br>")}</p><p class="tiny mute" style="margin-top:6px">${t("To buy")} ${rwf(plan.to_buy)} · ${t("Daily budget")} ${rwf(plan.budget)}</p>` : `<button class="btn small" data-go="plan">${t("Plan my week")}</button>`}${pl ? `<div class="bar" style="margin-top:10px"><i style="width:${Math.min(100, 100 * pl.to_buy / pl.budget)}%"></i></div><p class="tiny mute" style="margin-top:6px">${t("To buy")} ${rwf(pl.to_buy)} of ${rwf(pl.budget)} this week</p>` : ""}</div>
    <h2>${t("More for you")}</h2><div class="car">${rest.map(r => `<button class="card p0" data-go="recipe/${r.id}">${pic(r, "ci")}<span style="display:block;padding:14px"><b>${esc(r.name)}</b><br><span class="tiny mute">${[r.origin, cost(r.cost)].join(" · ")}</span></span></button>`).join("")}</div>
    ${d.use_soon.length ? `<button class="item" data-go="pantry"><span class="grow"><b class="brand">${t("Use soon")}</b><br><span class="small">${d.use_soon.map(x => esc(food(x.food))).join(", ")}</span></span></button>` : ""}`);
    $$("[data-m]").forEach(b => b.onclick = run(() => { mood = b.dataset.m; return SCREENS.home(); })); $$("[data-say]").forEach(b => b.onclick = () => { SCREENS.ask = b.dataset.say; go("chat"); });
    api("/market/today").then(x => { const c = $("#today .chips"); if (c) c.innerHTML = x.items.map(i => `<button class="chip" data-go="price/${i.food}">${esc(food(i.food))} <b>${rwf(i.best.rwf)}</b></button>`).join("") || `<span class="small mute">No seller prices yet.</span>`; }).catch(() => $("#today")?.remove());
  },
  /* ---- Explore ---- */
  explore() {
    const o = [...new Set(C.recipes.map(r => r.origin))], u = route().query;
    if (u.size) filters = {q: u.get("q") ?? "", origin: u.get("origin") ?? "", fast: u.has("fast"), photo: u.has("photo")}; // a refresh or a link keeps the search
    set(`<h1>${t("Explore")}</h1><div class="row"><input class="field grow" id="q" placeholder="Search dish or food" aria-label="Search" value="${esc(filters.q)}"><button class="ic" id="fi" aria-label="Filters">${ic("filter")}</button></div><div class="chips">${chips([["", "All"], ...o.map(x => [x, x])], k => k === filters.origin, "data-o")}</div><div id="ls"></div><h2>Cooks to know</h2><p class="tiny mute">${esc(C.cooks.notice)}</p><div>${C.cooks.cooks.map(k => `<button class="item" data-go="cook/${k.id}"><span class="ic brand b">${k.name.slice(0, 2)}</span><span class="grow"><b>${esc(k.name)}</b><br><span class="tiny mute">${esc(k.role)}</span></span></button>`).join("")}</div><h2>Cookbook</h2><button class="item" data-go="book"><span class="th nopic">Uruhimbi</span><span class="grow"><b>${esc(C.cooks.book.title)}</b><br><span class="tiny mute">Free book, FAO and Rwanda Arts Initiative</span></span></button>`);
    const list = () => { const q = filters.q.toLowerCase(), r = C.recipes.filter(r => safe(r) && (!filters.origin || r.origin === filters.origin) && (!filters.photo || r.photo) && (!filters.fast || r.minutes && r.minutes <= 30) && (r.name.toLowerCase().includes(q) || r.foods.some(f => { const x = C.foods.find(y => y.id === f); return x && [...x.en, ...x.rw, ...x.fr].some(w => w.includes(q)); }))); $("#ls").innerHTML = r.slice(0, 60).map(x => item(x)).join("") || "<p>Nothing found. Try another word or fewer filters.</p>";
      note(new URLSearchParams({...filters.q && {q: filters.q}, ...filters.origin && {origin: filters.origin}, ...filters.fast && {fast: 1}, ...filters.photo && {photo: 1}})); };
    $("#q").oninput = e => { filters.q = e.target.value; list(); }; $$("[data-o]").forEach(b => b.onclick = () => { filters.origin = b.dataset.o; $$("[data-o]").forEach(x => x.setAttribute("aria-pressed", x === b)); list(); });
    $("#fi").onclick = () => { sheet(`<h2>Filters</h2>${[["fast", "30 minutes or less (known times only)"], ["photo", "With a picture"]].map(([k, n]) => `<div class="row bt"><b>${n}</b><button class="sw" role="switch" aria-checked="${filters[k]}" aria-label="${n}" data-f="${k}"></button></div>`).join("")}<button class="btn wide" data-close>Show recipes</button><button class="btn wide grey" id="rs">Reset</button>`); $$("[data-f]").forEach(b => b.onclick = () => { filters[b.dataset.f] = !filters[b.dataset.f]; b.setAttribute("aria-checked", filters[b.dataset.f]); list(); }); $("#rs").onclick = () => { filters = {q: "", origin: "", fast: false, photo: false}; note(""); close_(); SCREENS.explore(); }; };
    list();
    $("#ls").insertAdjacentHTML("afterend", `<div id="po"></div>`);
    api("/posts").then(p => { if ($("#po") && p.length) $("#po").innerHTML = `<h2>From Yumodi cooks</h2><div>${p.slice(0, 8).map(x => `<button class="item" data-go="post/${x.id}"><span class="ic brand">${ic("pen")}</span><span class="grow"><b>${esc(x.title)}</b>${x.demo ? ' <span class="pill">Demo</span>' : ""}<br><span class="tiny mute">${esc(x.cook)}${x.minutes ? " · " + x.minutes + " min" : ""}${x.stars ? ` · ★ ${x.stars} (${x.reviews})` : ""}</span></span></button>`).join("")}</div>`; }).catch(() => {});
  },
  async cook(id) {
    const k = C.cooks.cooks.find(x => x.id === id); if (!k) return swap("explore"); const on = !!(await api("/marks")).follow[id];
    set(`${top_("")}<div class="center s"><span class="ic brand" style="width:110px;height:110px;margin:auto;font-size:34px;font-weight:800">${k.name.slice(0, 2)}</span><h1>${esc(k.name)}</h1><p class="brand b">${esc(k.role)}</p><button class="btn ${on ? "grey" : ""}" id="fo">${on ? "Following" : "Follow"}</button></div><div class="card"><p>${esc(k.about)}</p></div>${k.dishes.length ? `<h2>Dishes</h2><div class="chips wrap">${k.dishes.map(x => `<span class="pill">${esc(x)}</span>`).join("")}</div>` : ""}<p class="small">Source: <a href="${esc(k.source)}" target="_blank" rel="noopener">${esc(k.source_name)}</a></p><p class="tiny mute">${esc(C.cooks.notice)}</p>`);
    $("#fo").onclick = run(async () => { await redraw(mark("follow", id, on ? 0 : 1), () => SCREENS.cook(id)); });
  },
  book() { const b = C.cooks.book; set(`${top_("Cookbook")}<div class="nopic" style="width:200px;height:270px;margin:auto;border-radius:8px 22px 22px 8px;font-size:30px">Uruhimbi</div><div class="center"><h1>${esc(b.title)}</h1></div><p>${esc(b.about)}</p><a class="btn wide" href="${esc(b.url)}" target="_blank" rel="noopener">Get the free book (FAO)</a><a class="btn wide grey" href="${esc(b.source)}" target="_blank" rel="noopener">Read about it</a><h2>Its chefs</h2><div>${C.cooks.cooks.slice(0, 4).map(k => `<button class="item" data-go="cook/${k.id}"><b>${esc(k.name)}</b></button>`).join("")}</div>`); },
  /* ---- Photo ---- */
  snap() {
    set(`${top_(t("Take a photo"))}<div class="vf" id="vf"><span>${ic("cam")} Photo AI</span><div class="br"><i></i><i></i><i></i><i></i></div></div><p class="small mute center">Show one food, close and clear. Your photo is not saved.</p><div class="row" style="justify-content:space-around"><label class="center tiny b" style="cursor:pointer"><span class="ic" style="margin:auto">${ic("book")}</span>Gallery<input id="file" type="file" accept="image/*" hidden></label><input id="shot" type="file" accept="image/*" capture="environment" hidden aria-label="Camera"><button class="shut" id="sh" aria-label="Open camera">${ic("cam")}</button><button class="center tiny b" data-go="pantry"><span class="ic" style="margin:auto">${ic("chat")}</span>Type it</button></div><div id="out" class="s"></div>`);
    const look = run(async blob => {
      stop(); const u = URL.createObjectURL(blob); $("#vf").innerHTML = `<img src="${u}" alt="Your photo"><div class="br"><i></i><i></i><i></i><i></i></div><span class="glass" style="position:relative" role="status">Making it smaller…</span>`;
      const small = await shrink(blob); if ($("#vf .glass")) $("#vf .glass").textContent = `Sending ${Math.max(1, Math.round(small.size / 1024))} KB, then looking…`;
      const fd = new FormData(); fd.append("photo", small, "p.jpg"); const t0 = performance.now(); let r;
      try { r = await api("/snap", {method: "POST", body: fd}); } finally { $("#vf .glass")?.remove(); }
      const ms = Math.round(performance.now() - t0), pick = new Set(r.foods.filter(x => x.sure >= .6).map(x => x.food));
      $("#sh").onclick = () => SCREENS.snap();
      $("#out").innerHTML = r.foods.length ? `${r.foods.every(x => x.sure < .6) ? `<div class="card tintc small">The AI is not sure about this photo. Choose the right food below, take a closer and brighter photo, or type it.</div>` : ""}<h2>Is it one of these?</h2><p class="tiny mute">The AI answered in ${ms} ms. Choose the right one.</p><div class="chips wrap">${chips(r.foods.map(x => [x.food, `${food(x.food)} ${Math.round(x.sure * 100)}%`]), k => pick.has(k), "data-v")}</div><button class="btn wide" id="sv">${t("Add")}</button>` : `<div class="card">Yumodi does not know this food yet.<br><br><button class="btn small" data-go="pantry">Type it instead</button></div>`;
      $$("#out [data-v]").forEach(b => b.onclick = () => { const v = b.dataset.v; pick.delete(v) || pick.add(v); b.setAttribute("aria-pressed", pick.has(v)); });
      if ($("#sv")) $("#sv").onclick = run(async () => { if (!pick.size) return toast("Choose at least one food."); await api("/pantry", {json: {foods: [...pick]}}); go("pantry"); });
      $("#out").scrollIntoView({behavior: "smooth", block: "nearest"});
    });
    $("#file").onchange = $("#shot").onchange = e => e.target.files[0] && look(e.target.files[0]);
    $("#sh").onclick = async () => {
      if (cam) { const v = $("#vf video"), c = document.createElement("canvas"); c.width = v.videoWidth; c.height = v.videoHeight; c.getContext("2d").drawImage(v, 0, 0); return c.toBlob(b => b && look(b), "image/jpeg", .9); }
      try { const s = await navigator.mediaDevices.getUserMedia({video: {facingMode: "environment"}}); if (!$("#vf")) return s.getTracks().forEach(x => x.stop()); cam = s; const v = document.createElement("video"); v.autoplay = v.playsInline = v.muted = true; v.srcObject = s; $("#vf").prepend(v); $("#sh").setAttribute("aria-label", "Take photo"); toast("Tap the button again to take the photo."); }
      catch { $("#shot").click(); } // the phone's own camera app, or a file chooser where there is no camera
    };
  },
  /* ---- Pantry ---- */
  async pantry() {
    const p = await api("/pantry");
    set(`${top_(t("Food at home"))}<form class="row" id="f"><input class="field grow" id="af" list="fl" placeholder="beans, ibirayi, oeufs…" aria-label="${t("Add")}" autocomplete="off"><datalist id="fl">${C.foods.map(f => `<option value="${esc(food(f.id))}">`).join("")}</datalist><button class="btn small">${t("Add")}</button></form>${p.some(x => x.days <= 3) ? `<div class="card tintc"><b class="brand">${t("Use soon")}</b><p class="small">${p.filter(x => x.days <= 3).map(x => esc(food(x.food))).join(", ")}</p></div>` : ""}<div>${p.map(x => `<div class="item"><span class="grow"><b>${esc(food(x.food))}</b><br><span class="tiny ${x.days <= 3 ? "brand b" : "mute"}">${x.days > 0 ? `best within ${x.days} days` : "use today"}</span><br><span class="tiny mute">${x.grams != null ? `${t("At home")}: ${amount(x.grams)}` : "Amount not given: plans count it as enough"}</span></span><button class="btn small line" data-amt="${x.food}">${t("Amount")}</button><button class="ic" data-d="${x.food}" aria-label="Remove ${esc(food(x.food))}" style="background:var(--raise)">✕</button></div>`).join("") || '<p class="mute">Nothing yet. Add food or take a photo.</p>'}</div>${p.length ? `<button class="btn wide" data-go="results">${t("What can I cook?")}</button>` : ""}<button class="btn wide grey" data-go="snap">${ic("cam")} ${t("Take a photo")}</button>`);
    $("#f").onsubmit = run(async e => { e.preventDefault(); const v = $("#af").value.trim().toLowerCase(), f = C.foods.find(f => [...f.en, ...f.rw, ...f.fr].includes(v)); if (!f) return toast("We do not know this food. Try another word."); await redraw(api("/pantry", {json: {foods: [f.id]}}), async () => { await SCREENS.pantry(); $("#af").focus(); }); });
    $$("[data-d]").forEach(b => b.onclick = run(async () => { await redraw(api("/pantry/" + b.dataset.d, {method: "DELETE"}), SCREENS.pantry); }));
    // "500", "500 g" or "1.5 kg"; empty means "some, amount not given".
    $$("[data-amt]").forEach(b => b.onclick = () => ask(`${t("Amount")}: ${food(b.dataset.amt)}`, "How much is at home? For example 500 g or 1.5 kg. Leave empty if you do not know.", async v => { const m = /^([\d.,]+)\s*(kg|g)?$/i.exec(v.trim()), g = v.trim() ? m ? Math.round(parseFloat(m[1].replace(",", ".")) * (/kg/i.test(m[2] ?? "") ? 1000 : 1)) : NaN : null; if (Number.isNaN(g)) return toast("Please write a weight, like 500 g or 1.5 kg."); await api("/pantry/" + b.dataset.amt, {method: "PATCH", json: {grams: g}}); close_(); await SCREENS.pantry(); }));
  },
  async results() {
    const r = (await api("/match", {json: {}})).filter(x => x.have.length);
    set(`${top_(t("What can I cook?"))}<p class="small mute">Sorted by how much of your food each meal uses.</p><div>${r.map(x => item(x) + `<p class="tiny ${x.missing.length ? "mute" : "green b"}" style="margin:6px 12px 14px">${x.missing.length ? "Missing: " + x.missing.slice(0, 5).map(food).map(esc).join(", ") : "You have everything"}</p>${x.missing.length ? `<button class="btn small line" data-buy="${x.id}" style="margin:0 12px 14px">${t("Buy missing ingredients")}</button>` : ""}`).join("") || "<p>No match yet. Add more food.</p>"}</div>`);
    $$("[data-buy]").forEach(b => b.onclick = () => { const x = r.find(y => y.id === b.dataset.buy); fillBasket(x.missing, x.name); });
  },
  /* ---- Chat ---- */
  async chat() {
    set(`${top_(t("Ask Yumodi"))}<div class="msg">Muraho${me.name ? " " + esc(me.name.split(" ")[0]) : ""}! Tell me what food you have, your budget, or ask a price. Write in Kinyarwanda, English or French.</div>${chatLog.map(m => m.me ? `<div class="msg me">${esc(m.me)}</div>` : m.html).join("")}${chatLog.length ? "" : `<div class="chips wrap">${["I have eggs and tomatoes", "Mfite ibishyimbo n'ibirayi", "Combien coûtent les haricots ?", "Cheap meal under 3000 rwf"].map(x => `<button class="chip" data-say="${esc(x)}">${esc(x)}</button>`).join("")}</div>`}<form class="row" id="f" style="position:sticky;bottom:-52px;background:var(--bg);padding:10px 0 40px"><input class="field grow" id="ct" maxlength="300" autocomplete="off" placeholder="Kinyarwanda, English, Français" aria-label="Message"><button class="btn small">${t("Send")}</button></form>`);
    view.scrollTop = 1e6; $("#f").onsubmit = e => { e.preventDefault(); say($("#ct").value); }; $$("[data-say]").forEach(b => b.onclick = () => say(b.dataset.say));
    if (SCREENS.ask) { const q = SCREENS.ask; SCREENS.ask = null; await say(q); } else $("#ct").focus();
  },
  /* ---- Week plan: breakfast, lunch and dinner every day ---- */
  async plan() {
    const p = await api("/plan/" + WEEK), n = Math.min(6, Math.max(0, parseInt(route().query.get("d") ?? today, 10) || 0));
    const make = run(async s => { await redraw(api("/plan/" + WEEK, {json: {shuffle: s}}), SCREENS.plan); });
    const makeDay = run(async (k = n) => { await redraw(api(`/plan/${WEEK}/day/${k}`, {json: {shuffle: SCREENS.n = (SCREENS.n ?? 0) + 1}}), SCREENS.plan); });
    const perDay = me.prefs.day_budget ?? Math.round(me.prefs.budget / 7);
    if (!p) { set(`<h1>${t("My plan")}</h1><div class="card tintc s"><p>${t("Breakfast")}, ${t("Lunch").toLowerCase()} and ${t("Dinner").toLowerCase()} for ${me.prefs.people} ${t("people")}, about ${rwf(perDay)} a day, using food you already have first. Each meal shows its cost and where the prices come from.</p><button class="btn wide" id="mk">${t("Plan my week")}</button><button class="btn wide grey" id="mt">${t("Plan today only")}</button></div>`); $("#mk").onclick = () => make(0); $("#mt").onclick = () => makeDay(today); return; }
    const d = p.days[n], over = x => x < 0;
    const card = (m, k) => `<div class="s"><div class="row bt"><span class="pill">${t(SLOT[k])}</span><button class="small b brand" data-sw="${k}" style="min-height:44px;padding:0 8px">${t("Swap")}</button></div>${m ? `<button class="item" data-go="meal/${n}/${k}">${pic(m, "th")}<span class="grow"><b>${esc(m.name)}</b><br><span class="tiny mute">${[m.origin, shortTime(m), `${m.people} ${t("people")}`].filter(Boolean).join(" · ")}</span><br><span class="tiny ${m.cost.complete ? "mute" : "warn"}">${t("Worth")} ${rwf(m.cost.value)} · ${t("To buy")} ${rwf(m.cost.to_buy)} · ${rwf(m.cost.per_serving)} ${t("per person")}${m.cost.complete ? "" : ` · ${m.cost.of - m.cost.priced} ${t("No price yet").toLowerCase()}`}</span></span></button>` : '<p class="small mute">Nothing planned.</p>'}</div>`;
    set(`<h1>${t("My plan")}</h1><div class="card"><div class="row bt"><span><span class="small mute">${t("To buy")} · ${t("Week")}</span><div class="big" style="font-size:28px">${rwf(p.to_buy)}</div></span><span class="pill ${over(p.left) ? "" : "g"}">${over(p.left) ? `${rwf(-p.left)} ${t("over budget")}` : `${rwf(p.left)} ${t("left")}`}</span></div><div class="bar" style="margin:12px 0"><i style="width:${Math.min(100, 100 * p.to_buy / p.budget)}%"></i></div><p class="tiny mute">Week budget ${rwf(p.budget)}. The meals are worth ${rwf(p.value)} with the food you have at home.${p.complete ? "" : " Some ingredients have no price yet, so the real cost is higher."}</p></div>
      <div class="chips">${DAYS.map((x, k) => `<button class="chip" data-day="${k}" aria-pressed="${k === n}">${short(k)}${k === today ? " •" : ""}</button>`).join("")}</div>
      <div class="card s"><div class="row bt"><h2>${t(DAYS[n])}</h2><span class="pill ${over(d.left) ? "" : "g"}">${over(d.left) ? `${rwf(-d.left)} ${t("over budget")}` : `${rwf(d.left)} ${t("left")}`}</span></div><p class="small">${SLOTS.map(k => `${t(SLOT[k])} ${rwf(d[k]?.cost.to_buy ?? 0)}`).join(" + ")} = <b>${rwf(d.to_buy)}</b> ${t("To buy").toLowerCase()}</p><p class="tiny mute">${t("Daily budget")} ${rwf(d.budget)} · worth ${rwf(d.value)}${d.complete ? "" : " · some prices are missing"}</p></div>
      ${SLOTS.map(k => card(d[k], k)).join("")}
      <div class="row"><button class="btn grey grow" id="rd">${t("New plan for this day")}</button><button class="btn grow" data-go="shop?d=${n}">${t("Shopping list for this day")}</button></div>
      <div class="row"><button class="btn grey grow" id="re">${t("New plan")}</button><button class="btn grow" data-go="shop">${t("Shopping list")}</button></div>
      <p class="tiny mute">Prices come from sellers, from checks at markets, from published reports and, where nothing newer exists, from the World Food Programme's past surveys. Tap a meal to see each price's source and date.</p>`);
    $$("[data-day]").forEach(b => b.onclick = () => { note("d=" + b.dataset.day); SCREENS.plan(); });
    $("#re").onclick = () => make(SCREENS.n = (SCREENS.n ?? 0) + 1);
    $("#rd").onclick = () => makeDay();
    $$("[data-sw]").forEach(b2 => b2.onclick = run(async () => { const k = b2.dataset.sw, r = await api(`/plan/${WEEK}/swap/${n}?meal=${k}`); sheet(`<h2>${t("Swap")}: ${t(SLOT[k])}, ${t(DAYS[n])}</h2><div>${r.map(x => `<button class="item" data-c="${x.id}">${pic(x, "th")}<span class="grow"><b>${esc(x.name)}</b><br><span class="tiny mute">${[shortTime(x), `${t("To buy")} ${rwf(x.plan_cost.to_buy)}`].filter(Boolean).join(" · ")}${x.plan_cost.complete ? "" : " · " + t("No price yet").toLowerCase()}</span></span></button>`).join("") || '<p class="mute">No other dish fits.</p>'}</div><button class="btn wide grey" data-close>${t("Back")}</button>`); $$("[data-c]").forEach(c => c.onclick = run(async () => { await redraw(api("/plan/" + WEEK, {method: "PUT", json: {day: n, meal: k, recipe: c.dataset.c}}).then(close_), SCREENS.plan); })); }));
  },
  /* ---- One planned meal: every ingredient with its amount, what is at home, its price and where that price comes from ---- */
  async meal(n, k) {
    const p = await api("/plan/" + WEEK), m = SLOTS.includes(k) ? p?.days[+n]?.[k] : null;
    if (!m) return swap("plan");
    const c = m.cost, buy = c.lines.filter(l => l.food && l.buy !== 0).map(l => l.food);
    set(`${top_(`${t(SLOT[k])} · ${t(DAYS[+n])}`)}<div class="card p0">${pic(m, "ci")}<div style="padding:16px" class="s"><span class="pill">${t(SLOT[k])}</span><h2>${esc(m.name)}</h2><p class="small mute">${[m.origin, time(m), `${m.people} ${t("people")}`].filter(Boolean).join(" · ")}</p></div></div>
      <div class="quick" style="grid-template-columns:repeat(3,1fr)">${[[t("Worth"), c.value], [t("To buy"), c.to_buy], [t("per person"), c.per_serving]].map(([a, v]) => `<div class="card center" style="padding:12px 4px"><span class="tiny mute">${esc(a)}</span><div class="b">${rwf(v)}</div></div>`).join("")}</div>
      ${c.complete ? "" : `<div class="card tintc small"><b>The estimate is incomplete.</b> ${c.of - c.priced} of ${c.of} ingredients have no price or no amount, so they are not added: ${c.missing.map(esc).join("; ")}.</div>`}
      <h2>${t("Ingredients")}</h2><div>${c.lines.map(l => `<div class="item" style="flex-wrap:wrap"><span class="grow"><b>${esc(l.text)}</b><br><span class="tiny mute">${l.grams != null ? amount(l.grams) : "Amount not given"}${l.buy === 0 ? ` · ${t("At home")}` : l.have ? ` · ${t("At home")}: ${amount(l.have)} · ${t("To buy")}: ${amount(l.buy)}` : ""}</span><br><span class="tiny ${l.price ? l.price.stale ? "warn" : "mute" : "warn b"}">${l.price ? src(l.price) : esc(t(l.missing || "No price yet"))}</span></span><b class="small">${l.rwf != null ? rwf(l.rwf) : "–"}</b></div>`).join("")}</div>
      <p class="tiny mute">Salt, water and pepper are taken to be at home. Nutrition facts are not shown: Yumodi has no checked nutrition data for these recipes.</p>
      ${m.swaps.length ? `<h2>${t("Substitutions")}</h2>${m.swaps.map(x => `<p class="small">${esc(x)}</p>`).join("")}` : ""}
      <button class="btn wide" data-go="recipe/${m.id}">${t("Steps")}</button>${buy.length ? `<button class="btn wide grey" id="bm">${ic("basket")} ${t("Buy missing ingredients")}</button>` : ""}<button class="btn wide line" data-go="shop?d=${+n}">${t("Shopping list for this day")}</button>`);
    if ($("#bm")) $("#bm").onclick = () => fillBasket(buy, m.name);
  },
  async shop() {
    const q = route().query.get("d"), day = q === null || q === "" ? null : Math.min(6, Math.max(0, parseInt(q, 10) || 0));
    const s = await api(`/plan/${WEEK}/shopping${day === null ? "" : "?day=" + day}`), done = new Set(JSON.parse(keep("yc") || "[]"));
    const head = `${top_(t("Shopping list"))}<div class="chips">${chips([["", t("Week")], ...DAYS.map((x, k) => [String(k), short(k)])], k => k === (day === null ? "" : String(day)), "data-sd")}</div>`;
    const wire = () => $$("[data-sd]").forEach(b => b.onclick = () => { note(b.dataset.sd === "" ? "" : "d=" + b.dataset.sd); SCREENS.shop(); });
    if (!s.items.length) { set(`${head}<p>${s.at_home.length ? "Everything is at home." : "Nothing to buy. Plan your meals first."}</p>${s.at_home.length ? `<p class="small mute">${t("At home")}: ${s.at_home.map(i => esc(food(i.food))).join(", ")}</p>` : ""}<button class="btn wide" data-go="plan">${t("My plan")}</button>`); return wire(); }
    const text = "Yumodi:\n" + s.items.map(i => `- ${food(i.food)} ${amount(i.grams)}`).join("\n");
    set(`${head}<div class="card"><span class="small mute">${t("Estimated shopping cost")}</span><div class="big">${rwf(s.total)}</div><span class="tiny mute">${s.priced} of ${s.items.length} items have a price${s.complete ? "" : "; the others are not in the total"}. Food at home is already taken off.</span></div>
      <div>${s.items.map(i => `<label class="item" style="flex-wrap:wrap"><input type="checkbox" data-f="${i.food}" ${done.has(i.food) ? "checked" : ""}><span class="grow"><b>${esc(food(i.food))}</b><br><span class="tiny mute">${i.known ? amount(i.grams) : "Amount not given"} · ${i.meals.map(m => `${t(SLOT[m.slot])} ${short(m.day)}`).filter((v, x, a) => a.indexOf(v) === x).join(", ")}</span><br><span class="tiny ${i.price ? i.price.stale ? "warn" : "mute" : "warn b"}">${src(i.price)}</span>${i.sellers ? `<br><a class="tiny b brand" href="#price/${i.food}" style="display:inline-flex;min-height:32px;align-items:center">${i.sellers} ${i.sellers === 1 ? "seller" : "sellers"} · from ${per(i.cheapest)}</a>` : ""}</span><span class="small ${i.rwf != null ? "b" : "mute"}">${i.rwf != null ? rwf(i.rwf) : t("No price yet")}</span></label>`).join("")}</div>
      ${s.at_home.length ? `<p class="small mute">${t("At home")}: ${s.at_home.map(i => esc(food(i.food))).join(", ")}</p>` : ""}
      <button class="btn wide" id="bs">${ic("basket")} ${t("Buy from sellers")}</button><button class="btn wide grey" data-go="markets">${ic("map")} Where to buy</button><button class="btn wide grey" id="wa">Share on WhatsApp</button>
      <p class="tiny mute">Nothing is ordered or paid from this list. ${t("Buy from sellers")} fills your basket; you choose sellers and order there.</p>`);
    wire();
    $("#bs").onclick = () => fillBasket(s.items.filter(i => !done.has(i.food)).map(i => i.food), t("My plan"));
    $$("[data-f]").forEach(c => c.onchange = () => { c.checked ? done.add(c.dataset.f) : done.delete(c.dataset.f); keep("yc", JSON.stringify([...done])); });
    $("#wa").onclick = () => sheet(`<h2>Your message</h2><div style="background:#1f7a4d;color:#fff;border-radius:20px;padding:16px;white-space:pre-wrap" class="small">${esc(text)}</div><a class="btn wide" target="_blank" rel="noopener" href="https://wa.me/?text=${encodeURIComponent(text)}">Open WhatsApp</a><button class="btn wide grey" data-close>${t("Back")}</button>`);
  },
  async markets() {
    const s = await api(`/plan/${WEEK}/shopping`), p = await api("/prices"), M = p.markets, lo = M.map(m => m.lon), la = M.map(m => m.lat), X = v => 24 + 300 * (v - Math.min(...lo)) / (Math.max(...lo) - Math.min(...lo)), Y = v => 226 - 200 * (v - Math.min(...la)) / (Math.max(...la) - Math.min(...la)), best = s.markets[0];
    set(`${top_("Where to buy")}<div class="card p0"><svg viewBox="0 0 350 250" style="width:100%;display:block" role="img" aria-label="Surveyed markets">${M.map(m => `<circle cx="${X(m.lon)}" cy="${Y(m.lat)}" r="${best?.id === m.id ? 11 : 6}" fill="${best?.id === m.id ? "var(--brand)" : "var(--mute)"}"><title>${esc(m.name)}, ${esc(m.district)}</title></circle>`).join("")}</svg></div>${best ? `<div class="card tintc"><span class="pill g">Cheapest for this list</span><h2 style="margin-top:8px">${esc(best.name)}</h2><p class="small mute">${esc(best.district)}</p><div class="big">${rwf(best.rwf)}</div></div><div>${s.markets.slice(1, 8).map(m => `<div class="item"><span class="grow"><b>${esc(m.name)}</b><br><span class="tiny mute">${esc(m.district)}</span></span><b>${rwf(m.rwf)}</b></div>`).join("")}</div>` : "<p>No single market has a price for the whole list, so we do not compare them.</p>"}<p class="tiny mute">Priced items only. Survey: ${esc(s.surveyed)}, ${esc(s.source)}. The main Kigali markets are not in the current surveys.</p>`);
  },
  /* ---- Recipe ---- */
  async recipe(id, people) {
    const r = await api(`/recipes/${id}${people ? "?people=" + people : ""}`), ph = C.photos[r.photo];
    set(`<div class="card p0"><div class="hero" style="height:280px">${pic(r)}<div class="tl"><button class="ic" data-back aria-label="${t("Back")}">${ic("back")}</button></div><div class="tr"><button class="ic ${r.saved ? "brand" : ""}" id="sv" aria-label="${r.saved ? t("Saved") : t("Save recipe")}">${ic("heart")}</button></div>${ph ? '<span class="aimark">AI picture</span>' : ""}</div></div>${ph ? '<p class="tiny mute" style="margin-top:4px">Made by AI. Your dish may look different.</p>' : ""}<div><h1>${esc(r.name)}</h1><p class="small mute" style="margin-top:6px">${[r.origin, time(r)].filter(Boolean).join(" · ")}</p></div>
    ${r.warning ? '<div class="card warn b">This recipe has food you asked to avoid.</div>' : ""}<p class="small">${esc(r.about)}</p>
    <div class="card"><div class="row bt"><b>${t("People at home")}</b><div class="row"><button class="ic" id="mn" aria-label="Fewer people" style="background:var(--raise)">−</button><b>${r.people}</b><button class="ic" id="pl" aria-label="More people" style="background:var(--raise)">+</button></div></div><p class="small" style="margin-top:8px">${cost(r.cost)} <span class="mute">(${r.cost.priced} of ${r.cost.of} items priced)</span></p></div>
    <h2>${t("Ingredients")}</h2><p class="tiny mute">As the writer wrote them${r.serves ? ", for " + r.serves + " people" : ""}.</p><div>${r.ingredients.map(i => `<div class="item small"><span class="grow">${esc(i.text)}</span>${i.have ? `<span class="pill g">${t("at home")}</span>` : ""}</div>`).join("")}</div>${r.ingredients.some(i => !i.have) ? `<button class="btn wide line" id="buy">${ic("basket")} ${t("Buy missing ingredients")}</button>` : ""}
    <h2>${t("Steps")}</h2>${r.steps.map((s, n) => `<div class="card"><span class="pill">${n + 1}</span><p style="margin-top:8px">${esc(s)}</p></div>`).join("")}
    ${r.open ? `${r.tips.length ? `<div class="card tintc"><b class="brand">Tips</b>${r.tips.map(x => `<p class="small" style="margin-top:6px">${esc(x)}</p>`).join("")}</div>` : ""}<button class="btn wide" data-go="cooking/${id}/0">${t("Start cooking")}</button>` : `<div class="card tintc center s"><span class="brand" style="font-size:30px">${ic("lock")}</span><p><b>${r.step_count - 1} more steps with guided cooking</b></p><button class="btn wide" id="un">${t("Unlock")}: 5 ${t("credits")}</button></div>`}
    <p class="tiny mute">By ${r.credit.writers.map(esc).join(", ")} and other writers on <a href="${esc(r.credit.url)}" target="_blank" rel="noopener">Wikibooks</a>, ${r.credit.license}.</p>`);
    $("#mn").onclick = () => r.people > 1 && run(SCREENS.recipe)(id, r.people - 1); $("#pl").onclick = () => r.people < 20 && run(SCREENS.recipe)(id, r.people + 1);
    $("#sv").onclick = run(async () => { await redraw(mark("save", id, r.saved ? 0 : 1), () => SCREENS.recipe(id, people)); });
    if ($("#buy")) $("#buy").onclick = () => fillBasket(r.ingredients.filter(i => !i.have).map(i => i.food), r.name);
    if ($("#un")) $("#un").onclick = () => { const ok = me.pass || me.credits >= 5; sheet(`<div class="center s"><span class="brand" style="font-size:44px">${ic("lock")}</span><h2>Open guided cooking</h2><p>${esc(r.name)}</p></div><div class="card"><div class="row bt"><span>You have</span><b>${me.pass ? "Weekly pass" : me.credits + " " + t("credits")}</b></div><div class="row bt"><span>This recipe</span><b>${me.pass ? "Free" : "−5"}</b></div></div><p class="tiny mute">The recipe text is open on Wikibooks. Credits pay for guided cooking in the app.</p>${ok ? `<button class="btn wide" id="yes">${t("Unlock")}</button>` : `<button class="btn wide" data-go="wallet?for=recipe/${id}">Get credits</button>`}<button class="btn wide grey" data-close>${t("Back")}</button>`); if (ok) $("#yes").onclick = run(async () => { await redraw(api("/unlock/" + id, {method: "POST"}).then(x => { me = x; close_(); toast("Unlocked"); }), () => SCREENS.recipe(id, people)); }); };
  },
  async cooking(id, n) {
    n = +n || 0; const r = await api("/recipes/" + id); if (!r.open) return swap("recipe/" + id); n = Math.min(Math.max(n, 0), r.steps.length - 1);
    const m = r.steps[n].match(/(\d+)(?:\s*[–-]\s*\d+)?\s*(min|hour)/i), all = m ? +m[1] * (m[2][0].toLowerCase() === "h" ? 3600 : 60) : 0; let left = all, on = false;
    const clk = () => `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}`;
    set(`<div class="top"><button class="ic" data-back aria-label="Close">✕</button><h1>${esc(r.name)}</h1></div><div class="bar"><i style="width:${100 * (n + 1) / r.steps.length}%"></i></div><div class="row bt"><span class="pill">Step ${n + 1} of ${r.steps.length}</span><button class="btn small grey" id="rd">${t("Read aloud")}</button></div><p style="font-size:23px;line-height:1.45;font-weight:600">${esc(r.steps[n])}</p>${all ? `<div class="card s"><div class="ring" id="rg" style="--p:100"><span class="big" id="tm">${clk()}</span></div><div class="row"><button class="btn grow" id="st">Start timer</button><button class="btn grey" id="ad">+1 min</button></div></div>` : ""}<div class="row">${n ? `<button class="btn grey" id="pv">${t("Back")}</button>` : ""}<button class="btn grow" id="nx">${n + 1 < r.steps.length ? t("Next step") : t("Finish")}</button></div>`);
    const show = () => { if (!$("#tm")) return clearInterval(clock); $("#tm").textContent = clk(); $("#rg").style.setProperty("--p", Math.min(100, 100 * left / all)); };
    if (all) { $("#st").onclick = () => { on = !on; $("#st").textContent = on ? "Pause" : "Start timer"; clearInterval(clock); if (on) clock = setInterval(() => { if (left <= 0) { clearInterval(clock); on = false; $("#st").textContent = "Start timer"; return toast("Time is up."); } left--; show(); }, 1000); }; $("#ad").onclick = () => { left += 60; show(); }; }
    $("#rd").onclick = () => { if (!window.speechSynthesis) return toast("This browser cannot read aloud."); speechSynthesis.cancel(); const u = new SpeechSynthesisUtterance(r.steps[n]); u.lang = "en"; speechSynthesis.speak(u); };
    if ($("#pv")) $("#pv").onclick = () => swap(`cooking/${id}/${n - 1}`);
    $("#nx").onclick = () => n + 1 < r.steps.length ? swap(`cooking/${id}/${n + 1}`) : rate(r);
  },
  /* ---- Library, wallet, news, me ---- */
  async library() {
    const m = await api("/marks"), sec = (h, o) => `<h2>${h}</h2><div>${Object.keys(o).map(byId).filter(Boolean).map(x => item(x)).join("") || '<p class="small mute">Nothing here yet.</p>'}</div>`;
    set(`<h1>${t("Library")}</h1>${sec("Opened recipes", m.unlock)}${sec(t("Saved"), m.save)}${sec("Rated by you", m.stars)}<h2>Cookbook</h2><button class="item" data-go="book"><span class="th nopic">Uruhimbi</span><b>${esc(C.cooks.book.title)}</b></button>`);
  },
  async wallet() {
    const pay = await api("/payments"), B = [["starter", "10 credits", 1000], ["family", "30 credits", 2500], ["week", "Weekly pass: 7 days, every recipe", 2500]]; let k = "family";
    set(`${top_(t("Wallet"))}<div class="card wal"><span>My balance</span><div class="big">${me.credits} ${t("credits")}</div><span class="small">${me.pass ? "Weekly pass until " + new Date(me.pass_until).toLocaleDateString() : "No weekly pass"}</span></div><h2>Get more</h2><div>${B.map(([a, n, p]) => `<button class="opt" data-v="${a}" aria-pressed="${a === k}"><span class="o"></span><b class="grow">${n}</b><b>${rwf(p)}</b></button>`).join("")}</div><div class="card tintc small">Test mode: no money is taken. Mobile Money is not connected yet.</div><button class="btn wide" id="go">${t("Continue")}</button>${pay.length ? `<h2>History</h2><div>${pay.slice(0, 6).map(p => `<div class="item small"><span class="grow">${B.find(b => b[0] === p.bundle)?.[1] ?? p.bundle} <span class="mute">(test)</span></span><b>${p.status === "paid" ? "Done" : "Waiting"}</b></div>`).join("")}</div>` : ""}`);
    $$("[data-v]").forEach(b => b.onclick = () => { k = b.dataset.v; $$("[data-v]").forEach(x => x.setAttribute("aria-pressed", x === b)); });
    $("#go").onclick = run(async () => {
      const p = await api("/payments", {json: {bundle: k}});
      sheet(`<div class="center s"><div class="ring" style="--p:30;width:120px;height:120px"><span class="brand" style="font-size:34px">${ic("coin")}</span></div><h2>Waiting for approval</h2><div class="big">${rwf(p.rwf)}</div><p class="small mute">Test mode: no money is taken. On a real phone you would type your Mobile Money PIN.</p></div><button class="btn wide" id="ap">Approve (test)</button><button class="btn wide grey" data-close>${t("Back")}</button>`);
      $("#ap").onclick = run(async () => {
        const x = await api(`/payments/${p.id}/confirm`, {method: "POST"}); me = x.me; await SCREENS.wallet();
        const r = forRecipe(route().query); // came here from a recipe to unlock it: offer the way back to it
        sheet(`<div class="center s"><span class="green" style="font-size:64px">${ic("check")}</span><h2>Approved (test)</h2><p>You have <b>${me.credits} ${t("credits")}</b>${me.pass ? " and a weekly pass" : ""}.</p></div>${r ? `<button class="btn wide" data-back>Back to the recipe</button><button class="btn wide grey" data-close>Stay in ${t("Wallet")}</button>` : `<button class="btn wide" data-close>Done</button><button class="btn wide grey" data-go="home">${t("Home")}</button>`}`);
      });
    });
  },
  async news() {
    const n = await api("/news"), L = {cook_today: x => ["cal", "Today's dinner", byId(x.recipe)?.name, "recipe/" + x.recipe], make_plan: () => ["cal", t("Plan my week"), "You have no dinner planned for today.", "plan"], use_soon: x => ["basket", t("Use soon"), `${food(x.food)}: ${x.days > 0 ? x.days + " days left" : "use today"}`, "results"], price_down: x => ["coin", "Price may go down", `${food(x.food)}: AI estimate ${x.percent}% lower next month (${rwf(x.now)} now)`, "chat"], price_up: x => ["coin", "Price may go up", `${food(x.food)}: AI estimate ${x.percent}% higher next month (${rwf(x.now)} now)`, "chat"], pass_ending: x => ["coin", "Weekly pass ends soon", `${x.days} days left`, "wallet"], following: x => ["user", "You follow", x.name, "cook/" + x.cook]};
    set(`${top_(t("News"))}<div>${n.filter(x => L[x.kind]).map(x => { const [i, h, d, g] = L[x.kind](x); return `<button class="item" data-go="${g}"><span class="ic brand">${ic(i)}</span><span class="grow"><b>${esc(h)}</b><br><span class="small mute">${esc(d)}</span></span></button>`; }).join("")}</div>`);
  },
  async activity() {
    const P = [["today", "Today"], ["7d", "7 days"], ["30d", "30 days"], ["month", "This month"], ["year", "This year"], ["all", "All time"], ["custom", "Choose dates"]];
    const ICON = {join: "user", login: "user", unlock: "lock", chat: "chat", pay_start: "coin", pay_done: "coin", pass_start: "coin", pass_renew: "coin", order: "basket", order_step: "basket", order_pay: "coin"};
    const SORT = [["new", "Newest first"], ["old", "Oldest first"], ["type", "By type"]], DAY = /^\d{4}-\d{2}-\d{2}$/, CLEAR = {period: "7d", from: "", to: "", kind: "", status: "", q: "", sort: "new"};
    const u = route().query; // the filters live in the address too: Back from a recipe, a refresh or a link keeps them
    if (u.size) act = {period: P.some(([k]) => k === u.get("period")) ? u.get("period") : "7d", from: DAY.test(u.get("from") ?? "") ? u.get("from") : "", to: DAY.test(u.get("to") ?? "") ? u.get("to") : "",
      kind: /^[a-z_]+$/.test(u.get("kind") ?? "") ? u.get("kind") : /^[a-z]+$/.test(u.get("group") ?? "") ? "g:" + u.get("group") : "", status: /^[a-z]+$/.test(u.get("status") ?? "") ? u.get("status") : "",
      q: (u.get("q") ?? "").slice(0, 40), sort: SORT.some(([k]) => k === u.get("sort")) ? u.get("sort") : "new"};
    const zone = {timeZone: "Africa/Kigali"}, loc = lang === "fr" ? "fr-FR" : "en-GB";
    const dayF = new Intl.DateTimeFormat(loc, {...zone, weekday: "long", day: "numeric", month: "long", year: "numeric"}), timeF = new Intl.DateTimeFormat(loc, {...zone, hour: "2-digit", minute: "2-digit"});
    const whenF = new Intl.DateTimeFormat(loc, {...zone, day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});
    const filtered = Object.keys(CLEAR).some(k => act[k] !== CLEAR[k]);
    set(`${top_(t("My activity"))}<p class="small mute">What you did on Yumodi. Only you can see this.</p><div class="chips">${chips(P.map(([k, n]) => [k, t(n)]), k => k === act.period, "data-p")}</div>${act.period === "custom" ? `<div class="row"><input class="field grow" type="date" id="fr" aria-label="From" value="${esc(act.from)}"><input class="field grow" type="date" id="tu" aria-label="To" value="${esc(act.to)}"><button class="btn small" id="ok">OK</button></div>` : ""}
      <div class="row"><select class="field grow" id="ki" aria-label="${t("Activity")}"><option value="">${t("All activity")}</option></select><select class="field grow" id="st" aria-label="${t("Status")}"><option value="">${t("Any status")}</option></select></div>
      <form class="row" id="sf" role="search"><input class="field grow" type="search" id="aq" maxlength="40" value="${esc(act.q)}" placeholder="${t("Search your activity")}" aria-label="${t("Search your activity")}"><button class="btn small">${t("Search")}</button></form>
      <div class="row"><select class="field grow" id="so" aria-label="${t("Sort order")}">${SORT.map(([k, n]) => `<option value="${k}" ${k === act.sort ? "selected" : ""}>${t(n)}</option>`).join("")}</select>${filtered ? `<button class="btn small grey" id="rs">${t("Reset filters")}</button>` : ""}</div>
      <p id="af" class="small" aria-live="polite"></p>
      <div class="card"><b>${t("Export filtered report")}</b><p class="tiny mute" style="margin:4px 0 10px">${t("The file holds every matching activity, not only this screen.")}</p><div class="row"><button class="btn small line grow" id="pdf">PDF</button><button class="btn small line grow" id="csv">CSV</button></div></div>
      <div id="al" aria-live="polite"><p class="mute center">Loading…</p></div>
      <details class="card" id="rh"><summary class="b" style="min-height:44px;display:flex;align-items:center;cursor:pointer">${t("Reports you made")}</summary><div id="rl" class="small"></div></details>`);
    const chosen = () => { const k = act.kind; return new URLSearchParams({period: act.period, ...(act.period === "custom" && {from: act.from, to: act.to}), ...(k && (k.startsWith("g:") ? {group: k.slice(2)} : {kind: k})), ...(act.status && {status: act.status}), ...(act.q && {q: act.q}), ...(act.sort !== "new" && {sort: act.sort})}); };
    const reports = () => api("/me/report-history").then(h => { if ($("#rl")) $("#rl").innerHTML = h.length ? h.map(x => `<p style="margin:8px 0">${esc(whenF.format(new Date(x.at)))} · <b>${esc(x.format.toUpperCase())}</b> · ${x.records.toLocaleString("en")} ${t("matching activities")}${x.status === "made" ? "" : ` · <span class="warn">${t("not made")}</span>`}<br><span class="tiny mute">${esc(x.ref)}</span></p>`).join("") : `<p class="mute">${t("No reports yet.")}</p>`; }).catch(() => {});
    // Made from the filters as they are now (the same ones the list below was read with), by the server, for this person only.
    const save = (id, path, label) => run(async () => { const b = $(id); b.disabled = true; b.textContent = t("Preparing…"); try { await download(path + "?" + chosen()); if ($("#rh")?.open) reports(); } finally { b.disabled = false; b.textContent = label; } });
    $("#pdf").onclick = save("#pdf", "/me/activity/report", "PDF"); $("#csv").onclick = save("#csv", "/me/activity.csv", "CSV");
    const pick = change => { Object.assign(act, change); note(chosen()); SCREENS.activity(); }; note(chosen());
    $$("[data-p]").forEach(b => b.onclick = () => pick({period: b.dataset.p}));
    if ($("#ok")) $("#ok").onclick = () => pick({from: $("#fr").value, to: $("#tu").value});
    $("#ki").onchange = e => pick({kind: e.target.value}); $("#st").onchange = e => pick({status: e.target.value}); $("#so").onchange = e => pick({sort: e.target.value});
    $("#sf").onsubmit = e => { e.preventDefault(); pick({q: $("#aq").value.trim()}); };
    if ($("#rs")) $("#rs").onclick = () => pick(CLEAR);
    $("#rh").ontoggle = () => { if ($("#rh").open) reports(); };
    const off = on => ["#pdf", "#csv"].forEach(id => { if ($(id)) $(id).disabled = on; }); // no export of filters that could not be read
    if (act.period === "custom" && !(act.from && act.to)) { off(true); return $("#al").innerHTML = '<p class="small mute center">Choose a start and an end date, then press OK.</p>'; }
    let page = 1, rows = [];
    const load = async () => {
      const q = chosen(); q.set("page", page);
      let d; try { d = await api("/me/activity?" + q); } catch (e) { if (e.stale) return; off(true); $("#af").textContent = ""; $("#al").innerHTML = `<div class="card center s"><p class="warn b">${esc(e.message)}</p><div class="row" style="justify-content:center;margin-top:10px"><button class="btn small" id="rt">Try again</button><button class="btn small grey" id="rz">${t("Reset filters")}</button></div></div>`; $("#rt").onclick = () => SCREENS.activity(); $("#rz").onclick = () => pick(CLEAR); return; }
      if (!$("#al")) return; // the person already moved to another screen
      if (page === 1) {
        $("#ki").innerHTML = `<option value="">${t("All activity")}</option><optgroup label="${t("Groups")}">${Object.entries(d.groups).map(([k, n]) => `<option value="g:${k}">${esc(t(n))}</option>`).join("")}</optgroup><optgroup label="${t("One kind")}">${Object.entries(d.kinds).map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join("")}</optgroup>`; $("#ki").value = act.kind;
        $("#st").innerHTML = `<option value="">${t("Any status")}</option>` + Object.entries(d.statuses).map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join(""); $("#st").value = act.status;
        // The filters in the server's own words: what it applied, so the count and an export now hold the same records.
        $("#af").innerHTML = `<b>${d.total.toLocaleString("en")} ${t("matching activities")}</b> · ${d.filters.filter(([k, v]) => k === "Period" || !["all types", "any", "newest first"].includes(v)).map(([k, v]) => esc(k === "Period" ? v : `${k}: ${v}`)).join(" · ")}`;
      }
      rows.push(...d.rows);
      const groups = new Map(), since = d.tracking_since && new Date(d.tracking_since);
      for (const r of rows) { const k = dayF.format(new Date(r.at)); groups.set(k, [...(groups.get(k) ?? []), r]); }
      const older = since && new Date(d.joined) < since ? `<p class="tiny mute center">Recording started on ${esc(dayF.format(since))}. What you did before that is not listed.</p>` : "";
      $("#al").innerHTML = (rows.length ? [...groups].map(([day, list]) => `<h2 class="small b mute" style="margin:18px 0 8px">${esc(day)}</h2>${list.map(r => { const a = r.kind === "unlock" && r.ref ? `data-go="recipe/${esc(r.ref)}"` : ""; return `<${a ? "button" : "div"} class="item" ${a}><span class="ic brand">${ic(ICON[r.kind] ?? "check")}</span><span class="grow"><b>${esc(r.type)}</b><br><span class="small">${esc(r.text)}</span><br><span class="tiny mute">${timeF.format(new Date(r.at))}</span>${r.status ? ` <span class="pill ${r.status === "paid" ? "g" : ""}">${esc(r.status)}</span>` : ""}</span></${a ? "button" : "div"}>`; }).join("")}`).join("") : `<div class="card center"><p><b>${filtered ? t("Nothing matches these filters.") : "Nothing here yet."}</b></p><p class="small mute" style="margin-top:6px">${filtered ? t("Try a longer time, another activity or Reset filters. An export now would hold no records.") : "Unlock a recipe, ask Yumodi or buy credits, and it will show here."}</p></div>`)
        + (d.page < d.pages ? `<button class="btn wide grey" id="mo" style="margin-top:14px">Show more</button>` : "") + `<div style="margin-top:14px">${older}</div>`;
      if ($("#mo")) $("#mo").onclick = run(async () => { page++; $("#mo").disabled = true; await load(); });
    };
    await load();
  },
  /* ---- Delete my account. The server checks both locks again: the word DELETE, and a code entered in the last 10 minutes
     (the existing phone-code login, done again here), so a phone left unlocked is not enough. ---- */
  delete() {
    const issued = () => { try { return JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).iat * 1000; } catch { return 0; } };
    const fresh = () => Date.now() - issued() < 9 * 60000; // a minute less than the server allows, for clocks that differ
    set(`${top_(t("Delete my account"))}<div class="card"><p class="b warn">${t("This cannot be undone.")}</p><ul class="small gone"><li>${t("Your name, phone number, choices, food at home, week plans, saved and unlocked recipes, ratings, payments and activity history are deleted for good.")}</li><li>${t("You lose access at once. Unused credits and any weekly pass are lost.")}</li><li>${t("Orders you placed stay with the sellers for their records, without your name, number, address or notes.")}</li><li>${t("You can join again with the same number, but as a new, empty account.")}</li></ul></div><div id="who" aria-live="polite"></div><form id="df"><label class="l" for="dx">${t("Type DELETE to confirm")}</label><input class="field" id="dx" autocomplete="off" autocapitalize="characters" spellcheck="false"><button class="btn wide danger" id="dd" style="margin-top:12px" disabled>${t("Permanently delete my account")}</button></form><button class="btn wide grey" data-back>${t("Cancel")}</button>`);
    const who = (force = false) => {
      if (!force && fresh()) return void ($("#who").innerHTML = "");
      $("#who").innerHTML = `<div class="card tintc"><b>${t("First, confirm it is you")}</b><p class="small" style="margin:6px 0 12px">${t("For your safety, we send a new code to")} ${esc(me.phone)}.</p><button class="btn wide line" id="sc">${t("Send me a code")}</button></div>`;
      $("#sc").onclick = send;
    };
    const send = run(async () => {
      const r = await api("/login/code", {json: {phone: me.phone}});
      $("#who").innerHTML = `<form class="card tintc" id="vf"><label class="l" for="oc">${t("Enter your code")}</label><p class="small" style="margin-bottom:8px">${r.test_code ? `${r.sms_failed ? "Test mode: the SMS could not be sent." : "Test mode: no SMS is sent."} Your code is <b id="tc">${esc(r.test_code)}</b>` : `${t("We sent a code by SMS to")} ${esc(me.phone)}.`} ${t(`The code works for ${r.minutes ?? 5} minutes.`)}</p><input class="field" id="oc" inputmode="numeric" autocomplete="one-time-code" maxlength="6"><button class="btn wide line" style="margin-top:12px">${t("Confirm")}</button></form>`;
      $("#oc").focus();
      $("#vf").onsubmit = run(async e => { e.preventDefault(); const r2 = await api("/login", {json: {phone: me.phone, code: $("#oc").value.trim()}}); token = r2.token; keep("yt", token); me = r2.me; $("#who").innerHTML = `<p class="card green b">${t("Confirmed. You can delete your account now.")}</p>`; $("#dx").focus(); });
    });
    const typed = () => $("#dx").value.trim() === "DELETE";
    $("#dx").oninput = () => { $("#dd").disabled = !typed(); };
    $("#df").onsubmit = run(async e => {
      e.preventDefault(); if (!typed()) return;
      if (!fresh()) { who(true); $("#sc").focus(); return toast(t("First, confirm it is you")); }
      const b = $("#dd"); b.disabled = true; b.textContent = t("Deleting…");
      try { await api("/me", {method: "DELETE", json: {confirm: "DELETE"}}); }
      catch (err) { b.disabled = false; b.textContent = t("Permanently delete my account"); if (err.status === 403) { who(true); $("#sc").focus(); } throw err; }
      keep("yc", null); later(null); login = {}; setup = {}; logout(); toast(t("Your account was deleted.")); // this phone keeps only the language and theme
    });
    who();
  },
  me() {
    const dark = document.documentElement.dataset.theme === "dark", sw = (id, n, on) => `<div class="row bt" style="min-height:52px"><b>${n}</b><button class="sw" role="switch" id="${id}" aria-checked="${on}" aria-label="${n}"></button></div>`;
    set(`${top_(t("Me"))}<div class="card tintc row"><span class="ic brand b" style="width:60px;height:60px;background:var(--raise);font-size:22px">${esc((me.name || "Y")[0].toUpperCase())}</span><div><h2>${esc(me.name || "Welcome")}</h2><p class="small mute">${esc(me.phone)}</p></div></div><div class="quick"><a href="#pantry">${ic("basket")}${t("Pantry")}</a><a href="#wallet">${ic("coin")}${t("Wallet")}</a><a href="#library">${ic("book")}${t("Library")}</a><a href="#news">${ic("bell")}${t("News")}</a></div><button class="item" data-go="activity"><span class="ic brand">${ic("cal")}</span><span class="grow"><b>${t("My activity")}</b><br><span class="small mute">Logins, unlocks, payments and questions</span></span></button><button class="item" data-go="goods"><span class="ic brand">${ic("basket")}</span><span class="grow"><b>${t("Shop")}</b><br><span class="small mute">${t("Shop food and kitchen goods")}</span></span></button><button class="item" data-go="market"><span class="ic brand">${ic("shop")}</span><span class="grow"><b>${t("Market")}</b><br><span class="small mute">${t("Prices today")}, ${t("My basket").toLowerCase()}</span></span></button><button class="item" data-go="orders"><span class="ic brand">${ic("basket")}</span><span class="grow"><b>${t("My orders")}</b></span></button>${me.role === "admin" ? "" : `<button class="item" data-go="seller"><span class="ic brand">${ic("shop")}</span><span class="grow"><b>${me.role === "seller" ? t("My stall") : t("Sell at the market")}</b><br><span class="small mute">${me.role === "seller" ? "Prices, orders, invoices" : "For market sellers"}</span></span></button><button class="item" data-go="kitchen"><span class="ic brand">${ic("pen")}</span><span class="grow"><b>${t("My kitchen")}</b><br><span class="small mute">${me.role === "cook" ? "Your recipes and reviews" : "For cooks who share recipes"}</span></span></button>`}<button class="item" data-go="feedback"><span class="ic brand">${ic("flag")}</span><span class="grow"><b>${t("Send feedback")}</b><br><span class="small mute">${t("Report a problem")}</span></span></button><div id="inst"></div><div class="card"><div><b>${t("Language")}</b><div class="chips wrap" style="margin:8px 0">${chips([["rw", "Ikinyarwanda"], ["en", "English"], ["fr", "Français"]], k => k === lang, "data-l")}</div></div>${sw("dk", t("Dark screen"), dark)}${sw("ez", t("Large text"), document.body.classList.contains("easy"))}<button class="row bt" style="width:100%;min-height:52px" id="ch"><b>${t("My choices")}</b><span class="small mute">${me.prefs.people} people · ${rwf(me.prefs.budget)}</span></button></div><button class="btn wide grey" id="lo">${t("Log out")}</button>${me.admin ? '<a class="btn wide line" href="/admin">Admin dashboard</a>' : ""}<a class="btn wide line" href="/">About Yumodi</a><button class="btn wide line danger" data-go="delete" style="margin-top:32px">${t("Delete my account")}</button>`);
    $$("[data-l]").forEach(b => b.onclick = run(async () => { lang = b.dataset.l; keep("yl", lang); me = await api("/me", {method: "PATCH", json: {lang}}); render(); }));
    $("#dk").onclick = () => { theme(dark ? "light" : "dark"); SCREENS.me(); }; $("#ez").onclick = () => { keep("ye", document.body.classList.toggle("easy") ? "1" : null); SCREENS.me(); };
    $("#ch").onclick = () => { setup = {step: 0, name: me.name, ...me.prefs, lang}; go("setup"); }; $("#lo").onclick = logout;
    installCard();
  }
};
function rate(r) {
  let n = r.stars; sheet(`<div class="center s"><h2>How was your meal?</h2><p class="mute">${esc(r.name)}</p><div class="stars">${[1, 2, 3, 4, 5].map(k => `<button data-k="${k}" aria-label="${k} stars" class="${k <= n ? "on" : ""}">★</button>`).join("")}</div></div><button class="btn wide" id="sd">${t("Send")}</button><button class="btn wide grey" id="sk">${t("Skip for now")}</button>`);
  $("#sk").onclick = () => swap("home"); // the finished cooking steps give way to Home, so Back returns to the recipe
  $$("#sheet [data-k]").forEach(b => b.onclick = () => { n = +b.dataset.k; $$("#sheet [data-k]").forEach(x => x.classList.toggle("on", +x.dataset.k <= n)); });
  $("#sd").onclick = run(async () => { if (!n) return toast("Choose the stars first."); await mark("stars", r.id, n); close_(); toast("Thank you."); swap("home"); });
}
const SAY = {en: {recipes: "Here is what you can cook:", none: "I found no recipe that fits. Try fewer limits.", unsure: "I am not sure what you mean. Tell me a food you have, a budget, or ask for a price.", hello: "Hello! What food do you have at home?", help: "I can find meals from your food, tell you market prices, and plan your week.", plan: "I can plan your week. Open My plan below.", no_price: "This food has no surveyed price yet.", now: "now", next: "next month about", cheap: "Cheapest:"},
  rw: {recipes: "Dore ibyo wateka:", none: "Nta funguro ribonetse. Gerageza guhindura ibyo usabye.", unsure: "Sinumvise neza. Mbwira ibiryo ufite, amafaranga ufite, cyangwa ubaze igiciro.", hello: "Muraho! Ufite ibiryo ki mu rugo?", help: "Nshobora kugushakira amafunguro, kukubwira ibiciro, no kugutegurira icyumweru.", plan: "Nshobora kugutegurira icyumweru. Fungura Gahunda hasi.", no_price: "Iki kiribwa nta giciro gifite.", now: "ubu", next: "ukwezi gutaha hafi", cheap: "Ahahendutse:"},
  fr: {recipes: "Voici ce que vous pouvez cuisiner :", none: "Aucune recette ne convient. Essayez moins de limites.", unsure: "Je ne suis pas sûr de comprendre. Dites-moi un aliment, un budget, ou demandez un prix.", hello: "Bonjour ! Quels aliments avez-vous ?", help: "Je peux trouver des repas, donner les prix du marché et planifier la semaine.", plan: "Je peux planifier votre semaine. Ouvrez Mon plan en bas.", no_price: "Cet aliment n'a pas encore de prix.", now: "maintenant", next: "le mois prochain environ", cheap: "Le moins cher :"}};
const say = run(async q => {
  q = q.trim(); if (!q) return; const r = await api("/chat", {json: {text: q}}), u = r.understood, S = SAY[u.lang], f = id => { const x = C.foods.find(y => y.id === id); return esc((x?.[u.lang] ?? [id])[0]); };
  const read = [{en: "English", rw: "Kinyarwanda", fr: "Français"}[u.lang], u.foods.map(f).join(" + "), u.budget && rwf(u.budget), u.minutes && u.minutes + " min"].filter(Boolean).join(", ");
  chatLog.push({me: q}, {html: `<div class="msg">${r.reply === "price" ? r.prices.map(p => `<b>${f(p.food)}</b>: ${rwf(p.now)} / ${p.unit.toLowerCase()} ${S.now}, ${S.next} ${rwf(p.next)}`).join("<br>") + (r.cheapest ? `<br>${S.cheap} ${esc(r.cheapest.market)} (${esc(r.cheapest.district)}), ${rwf(r.cheapest.price)}` : "") : S[r.reply]}<br><span class="tiny mute">AI read: ${read}</span></div>${r.recipes.length ? `<div>${r.recipes.map(x => item(x)).join("")}</div>` : ""}`});
  if (location.hash === "#chat") await SCREENS.chat();
});

/* A photo is made at most 1280 px wide before it is sent: much faster on a phone network, and the AI needs far less. */
const shrink = blob => new Promise(ok => {
  const img = new Image(), u = URL.createObjectURL(blob);
  img.onload = () => { const k = Math.min(1, 1280 / Math.max(img.width, img.height)), c = document.createElement("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k); c.getContext("2d").drawImage(img, 0, 0, c.width, c.height); URL.revokeObjectURL(u); c.toBlob(b => ok(b && b.size < blob.size ? b : blob), "image/jpeg", .85); };
  img.onerror = () => { URL.revokeObjectURL(u); ok(blob); }; // not a picture the browser can open: the server says so
  img.src = u;
});

/* ---- Installing the app (PWA) and updates ---- */
let installer = null;
const installed = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
addEventListener("beforeinstallprompt", e => { e.preventDefault(); installer = e; if (location.hash === "#me") installCard(); });
addEventListener("appinstalled", () => { installer = null; $("#inst")?.replaceChildren(); toast("Yumodi is installed."); });
function installCard() {
  const box = $("#inst"); if (!box || installed()) return;
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent) && !/crios|fxios/i.test(navigator.userAgent);
  if (installer) { box.innerHTML = `<button class="btn wide line" id="ins">${ic("plus")} ${t("Install the app")}</button>`; $("#ins").onclick = async () => { installer.prompt(); await installer.userChoice; installer = null; box.innerHTML = ""; }; }
  else if (ios) box.innerHTML = `<div class="card tintc small"><b>${t("Install the app")}</b><br>In Safari, tap Share, then <b>Add to Home Screen</b>.</div>`;
}
if ("serviceWorker" in navigator && (location.protocol === "https:" || ["127.0.0.1", "localhost"].includes(location.hostname))) {
  navigator.serviceWorker.register("/sw.js").then(reg => {
    const offer = w => { $("#upd")?.remove(); document.body.insertAdjacentHTML("beforeend", `<div id="upd" role="status" style="position:fixed;left:16px;right:16px;bottom:16px;z-index:20;max-width:420px;margin:auto" class="card row bt"><b class="small">A new version of Yumodi is ready.</b><button class="btn small" id="updb">Update</button></div>`); $("#updb").onclick = () => w.postMessage("update"); };
    if (reg.waiting && navigator.serviceWorker.controller) offer(reg.waiting);
    reg.addEventListener("updatefound", () => { const w = reg.installing; w?.addEventListener("statechange", () => { if (w.state === "installed" && navigator.serviceWorker.controller) offer(w); }); });
  }).catch(() => { /* the app works without it */ });
  let reloaded = false; navigator.serviceWorker.addEventListener("controllerchange", () => { if (!reloaded && $("#upd")) { reloaded = true; location.reload(); } });
}

/* ---- Moving between screens ---- */
const TABS = [["home", "home", "Home"], ["explore", "search", "Explore"], ["snap", "cam", ""], ["plan", "cal", "My plan"], ["library", "book", "Library"]];
const HIDE = new Set(["setup", "building", "cooking", ...OPEN]);
function theme(x) { document.documentElement.dataset.theme = x; keep("yd", x); }
async function render() {
  stop(); close_(); scrolls[at] = view.scrollTop; // remember where the screen being left was scrolled
  const seen = history.state?.at != null; // Back, Forward or a refresh: a screen already in the history
  if (seen) at = history.state.at; else { if (started && !swapping) at++; history.replaceState({at}, ""); delete scrolls[at]; }
  started = true; swapping = false;
  const {name, args, query} = route(), hash = location.hash.slice(1);
  /* Wrong or not-allowed addresses are replaced, so the address always names the screen shown and Back never lands on a redirect. */
  if (typeof SCREENS[name] !== "function" || name === "key") return swap(token ? "home" : "splash");
  if (name === "login" && /^\/admin(\?|$)/.test(query.get("next") ?? "")) later(query.get("next")); // the admin page sent the person to log in
  if (!token && !OPEN.has(name)) { later(hash); return swap("welcome"); }
  if (token && OPEN.has(name)) return later() ? arrive() : swap("home");
  document.documentElement.lang = lang;
  const tab = SECTION[name] ?? name;
  $("#tabs").innerHTML = HIDE.has(name) ? "" : TABS.map(([k, i, n]) => `<a href="#${k}" class="${k === "snap" ? "fab" : ""}" ${k === name ? 'aria-current="page"' : k === tab ? 'aria-current="true"' : ""} ${n ? "" : `aria-label="${t("Take a photo")}"`}>${ic(i)}${n ? t(n) : ""}</a>`).join("");
  try { await SCREENS[name](...args); }
  catch (e) {
    if (e.stale || !token) return; // the person moved on, or was logged out and sent to log in
    set(`${top_("")}<div class="card center s"><p class="warn b">${esc(e.message)}</p><button class="btn" id="rt">Try again</button></div>`); $("#rt").onclick = render;
  }
  if (route().name !== name) return;
  if (seen && scrolls[at]) view.scrollTop = scrolls[at];
  document.title = (name === "home" ? t("Home") : [...view.querySelectorAll("h1")].map(h => h.textContent.trim()).find(Boolean) ?? "Yumodi") + " · Yumodi";
  if (!view.contains(document.activeElement)) view.focus({preventScroll: true}); // keyboard and screen readers start on the new screen
}
addEventListener("keydown", e => SCREENS.key?.(e));
addEventListener("hashchange", render);
(async () => {
  theme(keep("yd") || "dark"); document.body.classList.toggle("easy", keep("ye") === "1");
  try { C = await api("/catalog"); if (token) { try { own(await api("/me")); } catch { token = null; } } await render(); } catch (e) { set(`<p class="warn">${esc(e.message)}</p><button class="btn wide" onclick="location.reload()">Try again</button>`); }
})();
