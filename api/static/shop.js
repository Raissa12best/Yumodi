"use strict";
/* The shop: food and kitchen products with variants and stock, sellers' storefronts, the test-mode payment screen and
   the seller's products. Loaded after market.js (it uses its basket, words and helpers) and adds its screens to
   SCREENS. The product basket lives on this phone ("yp": {variant id: quantity}) and is priced by the server. */

/* REVIEW TRANSLATION: every Kinyarwanda string here still needs a native speaker's check. */
Object.assign(WORDS.rw, {Shop:"Iduka", Products:"Ibicuruzwa", Foods:"Ibiribwa", "Shop food and kitchen goods":"Gura ibiribwa n'ibikoresho byo mu gikoni", "Sellers and shops":"Abacuruzi n'amaduka", "All categories":"Ibyiciro byose", "Search products":"Shaka igicuruzwa", "Any seller":"Umucuruzi uwo ari we wese", "Lowest price":"Igiciro gito", "Highest price":"Igiciro kinini", Filter:"Shungura", "In stock":"Birahari", "Out of stock":"Byashize", "Only a few left":"Hasigaye bike", "Choose a size":"Hitamo ingano", "Other sellers":"Abandi bacuruzi", Details:"Ibisobanuro", "Visit the shop":"Sura iduka", "Verified seller":"Umucuruzi wemejwe", "Opening hours":"Amasaha y'akazi", Location:"Aho biherereye", "Delivers":"Arabizana", "Pickup only":"Kubifata gusa", "Pay now (simulated)":"Ishyura nonaha (bigeragezwa)", "Simulate a successful payment":"Igerageza ry'ubwishyu bwakunze", "Simulate a failed payment":"Igerageza ry'ubwishyu bwanze", "Payment confirmed (simulated)":"Ubwishyu bwemejwe (bigeragezwa)", "Rider assigned":"Umumotari yahawe", "Picked up by the rider":"Umumotari yabitwaye", "Assign a rider":"Shyiraho umumotari", Tracking:"Gukurikirana", Name:"Izina", "Phone number":"Nimero ya telefoni", District:"Akarere", "Add a product":"Ongeraho igicuruzwa", Stock:"Ibihari", "Low stock":"Ibisigaye ni bike", "Demonstration mode":"Uburyo bw'igerageza", "Paid (simulated)":"Byishyuwe (bigeragezwa)", "Failed (simulated)":"Byanze (bigeragezwa)", "Refunded (simulated)":"Byasubijwe (bigeragezwa)", "Payment received":"Ubwishyu bwakiriwe", "Payment failed":"Ubwishyu bwanze"});
Object.assign(WORDS.fr, {Shop:"Boutique", Products:"Produits", Foods:"Aliments", "Shop food and kitchen goods":"Acheter aliments et articles de cuisine", "Sellers and shops":"Vendeurs et boutiques", "All categories":"Toutes les catégories", "Search products":"Chercher un produit", "Any seller":"Tous les vendeurs", "Lowest price":"Prix le plus bas", "Highest price":"Prix le plus haut", Filter:"Filtrer", "In stock":"En stock", "Out of stock":"Épuisé", "Only a few left":"Plus que quelques-uns", "Choose a size":"Choisir une taille", "Other sellers":"Autres vendeurs", Details:"Détails", "Visit the shop":"Voir la boutique", "Verified seller":"Vendeur vérifié", "Opening hours":"Horaires", Location:"Adresse", "Delivers":"Livre", "Pickup only":"Retrait seulement", "Pay now (simulated)":"Payer maintenant (simulation)", "Simulate a successful payment":"Simuler un paiement réussi", "Simulate a failed payment":"Simuler un paiement échoué", "Payment confirmed (simulated)":"Paiement confirmé (simulation)", "Rider assigned":"Livreur désigné", "Picked up by the rider":"Récupérée par le livreur", "Assign a rider":"Désigner un livreur", Tracking:"Suivi", Name:"Nom", "Phone number":"Numéro de téléphone", District:"District", "Add a product":"Ajouter un produit", Stock:"Stock", "Low stock":"Stock faible", "Demonstration mode":"Mode démonstration", "Paid (simulated)":"Payée (simulation)", "Failed (simulated)":"Échouée (simulation)", "Refunded (simulated)":"Remboursée (simulation)", "Payment received":"Paiement reçu", "Payment failed":"Paiement échoué"});

// "shop" is the weekly shopping list in app.js; the product catalogue is "goods".
Object.assign(UP, {goods: "market", product: "goods", store: "stores", stores: "market", pay: "orders", item: "seller"});
Object.assign(SECTION, {goods: "home", product: "home", store: "home", stores: "home", pay: "home"});
Object.assign(STATUS, {assigned: "Rider assigned", picked: "Picked up by the rider", paid: "Payment received", failed: "Payment failed"});
/* One drawing per category, shown in place of a product photo (sellers have not added photos; none are invented). */
const CAT_ICON = {produce: "M12 21c-5 0-8-4-8-8 0-3 2-5 4-5 2 0 3 1 4 1s2-1 4-1c2 0 4 2 4 5 0 4-3 8-8 8zM12 9c0-3 1-5 3-6", grains: "M12 21V9M12 9c-2-1-3-3-3-5 2 0 3 2 3 5zm0 0c2-1 3-3 3-5-2 0-3 2-3 5zM12 14c-2-1-4-2-4-5 2 0 4 2 4 5zm0 0c2-1 4-2 4-5-2 0-4 2-4 5z", meat: "M15 4c3 0 5 2 5 5 0 4-4 7-8 7l-3 3-2-2 3-3c0-4 2-10 5-10zM5 19l-1 1", dairy: "M9 3h6v3l2 3v12H7V9l2-3zM7 12h10", oils: "M10 3h4v3l2 3v12H8V9l2-3zM10 14h4", utensils: "M7 3v8M5 3v5a2 2 0 0 0 4 0V3M7 11v10M16 3c-2 0-3 3-3 6s1 4 3 4v8", pots: "M4 9h16v3a7 7 0 0 1-7 7h-2a7 7 0 0 1-7-7zM2 9h20M9 5h6", knives: "M4 20 16 8l2-4-4 2L4 16zM14 10l3 3", tableware: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zm0 4a4 4 0 1 0 0 8 4 4 0 0 0 0-8z", storage: "M4 8h16v12H4zM3 4h18v4H3zM10 12h4", appliances: "M6 3h12v18H6zM6 8h12M9 5.5h1M12 14a2 2 0 1 0 0 .1", cleaning: "M9 3h6v4H9zM8 7h8l1 14H7zM10 12h4"};
const pimg = (cat, big = false) => `<div class="pimg${big ? " big" : ""}" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="${CAT_ICON[cat] ?? CAT_ICON.storage}"/></svg></div>`;
const catName = k => { const c = SHOPINFO?.categories.find(x => x.key === k); return c ? c[lang] ?? c.en : k; };
const stockP = (n, min = 1) => n < min || !n ? `<span class="pill">${t("Out of stock")}</span>` : n <= 5 ? `<span class="pill">${t("Only a few left")}: ${n}</span>` : `<span class="pill g">${t("In stock")}</span>`;
const price = p => p.from === p.to ? rwf(p.from) : `${rwf(p.from)} – ${rwf(p.to)}`;
const place = x => [x.sector, x.district, x.city].filter(Boolean).filter((v, i, a) => a.indexOf(v) === i).join(", ");
const goodsCard = p => `<button class="pcard" data-go="product/${p.id}">${pimg(p.category)}<span class="b small" style="display:block;margin-top:8px">${esc(p.name)}</span><span class="tiny mute">${esc(p.seller.business)}${p.seller.city ? " · " + esc(p.seller.city) : ""}</span><br><b class="small">${price(p)}</b><br>${stockP(p.stock)}${demo(p)}</button>`;
let SHOPINFO = null;

/* The demonstration notice, on every screen while this server uses the demo database. */
api("/shop/info").then(i => {
  SHOPINFO = i;
  if (i.demo && !$("#demo-banner")) $("#phone").insertAdjacentHTML("afterbegin", `<p id="demo-banner" role="note"><b>${t("Demonstration mode")}</b>: sample sellers, products and orders. Payments and deliveries are simulated; no money moves.</p>`);
}).catch(() => { /* the shop still works; the notice and category names wait for the next start */ });

/* Asks for the rider when a seller (or, on a demo server, an admin) hands a delivery over. */
window.assignRider = (ref, test, done) => {
  sheet(`<h2>${t("Assign a rider")}</h2><form id="arf" class="s"><div><label class="l" for="arp">Delivery company or rider group</label><input class="field" id="arp" maxlength="60" value="${test ? "Demo Moto Express (simulated)" : ""}" placeholder="My own rider"></div><div><label class="l" for="arr">Rider's name</label><input class="field" id="arr" maxlength="60" required value="${test ? "Demo rider Eric" : ""}"></div><div><label class="l" for="arm">Expected time (minutes)</label><input class="field" id="arm" inputmode="numeric" maxlength="3" value="45"></div>${test ? '<p class="tiny mute">Test mode: the company and rider are made up. No courier company is connected to Yumodi.</p>' : ""}<button class="btn wide">${t("Confirm")}</button></form><button class="btn wide grey" data-close>${t("Back")}</button>`);
  $("#arf").onsubmit = run(async e => { e.preventDefault(); await api(`/orders/${encodeURIComponent(ref)}/status`, {json: {status: "assigned", partner: $("#arp").value.trim(), rider: $("#arr").value.trim(), minutes: Math.min(600, Math.max(5, parseInt($("#arm").value, 10) || 45))}}); close_(); toast(t("Rider assigned")); await done(); });
};

/* The seller's products: stock at a glance, quick stock changes, low-stock marks. Drawn inside the seller screen. */
window.sellerProducts = async x => {
  const d = await api("/seller/products"), low = d.products.flatMap(p => p.variants.filter(v => v.low).map(v => ({p, v})));
  $("#tb").innerHTML = `<p class="small mute">Food prices for recipes stay in ${t("Prices today")}. Here are your other products: pots, packs, appliances… with a price and stock per size or colour.</p>
    ${low.length ? `<div class="card tintc small"><b>${t("Low stock")}</b>: ${low.map(({p, v}) => `${esc(p.name)} (${esc(v.label)}): ${v.stock}`).join(", ")}</div>` : ""}
    <button class="btn wide" data-go="item/new">${ic("plus")} ${t("Add a product")}</button>
    <div>${d.products.map(p => `<div class="item" style="flex-wrap:wrap">${pimg(p.category)}<span class="grow"><b>${esc(p.name)}</b>${demo(p)}${p.status === "hidden" ? ' <span class="pill">Hidden</span>' : ""}<br><span class="tiny mute">${esc(catName(p.category))} · ${price(p)}</span></span><button class="btn small line" data-go="item/${p.id}">Edit</button>
      <div style="width:100%">${p.variants.map(v => `<div class="row bt small" style="min-height:48px"><span class="grow">${esc(v.label)} · ${rwf(v.rwf)}${v.low ? ` <b class="warn">${v.stock ? t("Low stock") : t("Out of stock")}</b>` : ""}</span><input class="field" style="width:90px;min-height:44px;padding:0 12px" inputmode="numeric" maxlength="6" data-stock="${v.id}" value="${v.stock}" aria-label="${t("Stock")}: ${esc(p.name)} ${esc(v.label)}"><button class="btn small grey" data-save="${v.id}">Save</button></div>`).join("")}</div></div>`).join("") || `<p class="mute">No products yet.</p>`}</div>
    <p class="tiny mute">Stock goes down when you confirm an order and comes back if it is cancelled. ${x.status === "verified" ? "" : "Buyers see your products once your stall is checked."}</p>`;
  $$("[data-save]").forEach(b => b.onclick = run(async () => { const n = parseInt($(`[data-stock="${b.dataset.save}"]`).value, 10); if (!(n >= 0)) return toast("Please type a number."); await api(`/seller/variants/${b.dataset.save}/stock`, {json: {stock: n}}); toast("Stock saved"); await sellerProducts(x); }));
};

Object.assign(SCREENS, {
  /* ---- The catalogue: categories, search and filters ---- */
  async goods() {
    const q = route().query, f = {q: q.get("q") ?? "", category: q.get("c") ?? "", seller: q.get("s") ?? "", low: q.get("lo") ?? "", high: q.get("hi") ?? "", sort: q.get("sort") ?? "price"};
    const params = new URLSearchParams(Object.entries(f).filter(([, v]) => v)), [list, stores] = await Promise.all([api("/shop/products?" + params), api("/shop/sellers")]);
    SHOPINFO ??= await api("/shop/info");
    const n = Object.keys(basket()).length + Object.keys(goods()).length;
    set(`${top_(t("Shop"), `<button class="ic" data-go="basket" aria-label="${t("My basket")}">${ic("basket")}${n ? '<span class="dot"></span>' : ""}</button>`)}
      <form class="row" id="pf"><input class="field grow" id="pq" type="search" value="${esc(f.q)}" placeholder="pot, rice, blender…" aria-label="${t("Search products")}" autocomplete="off"><button class="btn small">${ic("search")}<span class="sr">${t("Search products")}</span></button></form>
      <div class="chips">${chips([["", t("All categories")], ...SHOPINFO.categories.filter(c => c.count).map(c => [c.key, c[lang] ?? c.en])], k => k === f.category, "data-cat")}</div>
      <details class="card"${f.seller || f.low || f.high || f.sort !== "price" ? " open" : ""}><summary class="b" style="min-height:44px;display:flex;align-items:center;cursor:pointer">${t("Filter")}</summary><div class="s" style="margin-top:10px">
        <div><label class="l" for="fs">${t("Sellers")}</label><select class="field" id="fs"><option value="">${t("Any seller")}</option>${stores.filter(x => x.products).map(x => `<option value="${x.id}" ${String(x.id) === f.seller ? "selected" : ""}>${esc(x.business)}</option>`).join("")}</select></div>
        <div class="row"><div class="grow"><label class="l" for="flo">Min RWF</label><input class="field" id="flo" inputmode="numeric" maxlength="7" value="${esc(f.low)}"></div><div class="grow"><label class="l" for="fhi">Max RWF</label><input class="field" id="fhi" inputmode="numeric" maxlength="7" value="${esc(f.high)}"></div></div>
        <div><label class="l" for="fo">Sort</label><select class="field" id="fo">${[["price", t("Lowest price")], ["name", "A–Z"], ["new", "Newest"]].map(([k, v]) => `<option value="${k}" ${k === f.sort ? "selected" : ""}>${v}</option>`).join("")}</select></div>
        <div class="row"><button class="btn grow" id="fa">${t("Filter")}</button><button class="btn grey grow" id="fr" type="button">Reset</button></div></div></details>
      <p class="small mute">${list.length} ${list.length === 1 ? "product" : "products"}${f.category ? " · " + esc(catName(f.category)) : ""}</p>
      <div class="pgrid">${list.map(goodsCard).join("") || `<p class="mute">No product matches. Try another word or fewer filters.</p>`}</div>
      <button class="btn wide grey" data-go="stores">${ic("shop")} ${t("Sellers and shops")}</button>
      <p class="tiny mute">Prices and stock are set by each seller. ${SHOPINFO.demo ? "Products marked Demo are sample data with sample prices, not real offers." : ""}</p>`);
    const apply = (extra = {}) => { const v = {q: $("#pq").value.trim(), c: f.category, s: $("#fs").value, lo: $("#flo").value.replace(/\D/g, ""), hi: $("#fhi").value.replace(/\D/g, ""), sort: $("#fo").value, ...extra}; note(new URLSearchParams(Object.entries(v).filter(([k, x]) => x && !(k === "sort" && x === "price")))); return SCREENS.goods(); };
    $("#pf").onsubmit = run(e => { e.preventDefault(); return apply(); });
    $("#fa").onclick = run(e => { e.preventDefault(); return apply(); });
    $("#fr").onclick = run(() => { note(""); return SCREENS.goods(); });
    $$("[data-cat]").forEach(b => b.onclick = run(() => apply({c: b.dataset.cat})));
  },
  /* ---- One product: variants, stock, seller, the same product at other sellers ---- */
  async product(id) {
    let p; try { p = await api("/shop/products/" + encodeURIComponent(id)); } catch (e) { if (e.status !== 404) throw e; return set(`${top_(t("Shop"))}<div class="card center s"><p><b>This product is not on sale any more.</b></p><button class="btn" data-go="goods">${t("Shop")}</button></div>`); }
    const g = goods(); let v = p.variants.find(x => g[x.id]) ?? p.variants.find(x => x.stock >= p.min_qty) ?? p.variants[0], qty = Math.max(p.min_qty, g[v.id] ?? p.min_qty);
    set(`${top_(esc(p.name))}${pimg(p.category, true)}
      <div><span class="pill">${esc(catName(p.category))}${p.sub ? " · " + esc(p.sub) : ""}</span>${demo(p)}<h1 style="margin-top:8px">${esc(p.name)}</h1>${p.about ? `<p class="mute" style="margin-top:6px">${esc(p.about)}</p>` : ""}</div>
      <div class="card s"><b>${p.variants.length > 1 ? t("Choose a size") : esc(p.variants[0].label)}</b><div id="vs"></div>
        <div class="row bt"><span class="big" style="font-size:30px" id="vp"></span><span id="vk"></span></div>
        <div class="row bt"><b>${t("Add to basket")}</b><div class="row"><button class="ic" id="qd" aria-label="Less" style="background:var(--raise)">−</button><b style="min-width:28px;text-align:center" id="qn"></b><button class="ic" id="qu" aria-label="More" style="background:var(--raise)">+</button></div></div>
        ${p.min_qty > 1 ? `<p class="tiny mute">The smallest order is ${p.min_qty}.</p>` : ""}<button class="btn wide" id="add">${ic("basket")} ${t("Add to basket")}</button></div>
      <button class="item" data-go="store/${p.seller.id}"><span class="ic brand">${ic("shop")}</span><span class="grow"><b>${esc(p.seller.business)}</b>${demo(p.seller)}<br><span class="tiny mute">${esc(place(p.seller) || p.seller.market)} · ${p.seller.delivers ? t("Delivers") : t("Pickup only")}${p.seller.stars ? ` · ★ ${p.seller.stars}` : ""}</span></span><span class="small b brand">${t("Visit the shop")}</span></button>
      ${Object.keys(p.specs).length ? `<h2>${t("Details")}</h2><div class="card">${Object.entries(p.specs).map(([k, x]) => `<div class="row bt small" style="min-height:32px"><span class="mute">${esc(k)}</span><b>${esc(x)}</b></div>`).join("")}<div class="row bt small" style="min-height:32px"><span class="mute">Unit</span><b>${esc(t(p.unit))}</b></div></div>` : ""}
      ${p.similar.length ? `<h2>${t("Other sellers")}</h2><p class="tiny mute">The same kind of product at other sellers, cheapest first. Check sizes before comparing prices.</p><div>${p.similar.map(o => `<button class="item" data-go="product/${o.id}">${pimg(o.category)}<span class="grow"><b>${esc(o.name)}</b>${demo(o)}<br><span class="tiny mute">${esc(o.seller.business)} · ${esc(o.seller.city || o.seller.market)}</span></span><b class="small">${price(o)}</b></button>`).join("")}</div>` : ""}`);
    const draw = () => {
      $("#vs").innerHTML = p.variants.length > 1 ? p.variants.map(x => `<button class="opt" data-v="${x.id}" aria-pressed="${x.id === v.id}" type="button"><span class="o"></span><span class="grow"><b>${esc(x.label)}</b><br><span class="small mute">${x.stock ? `${x.stock} ${t("In stock").toLowerCase()}` : t("Out of stock")}</span></span><b>${rwf(x.rwf)}</b></button>`).join("") : "";
      $("#vp").textContent = rwf(v.rwf); $("#vk").innerHTML = stockP(v.stock, p.min_qty); $("#qn").textContent = qty;
      $("#add").disabled = v.stock < p.min_qty;
      $$("#vs [data-v]").forEach(b => b.onclick = () => { v = p.variants.find(x => x.id === +b.dataset.v); qty = Math.max(p.min_qty, Math.min(qty, v.stock || p.min_qty)); draw(); });
    };
    draw();
    $("#qd").onclick = () => { qty = Math.max(p.min_qty, qty - 1); draw(); };
    $("#qu").onclick = () => { if (qty >= Math.min(100, v.stock)) return toast(v.stock ? `Only ${v.stock} left.` : t("Out of stock")); qty++; draw(); };
    $("#add").onclick = () => { const x = goods(); x[v.id] = qty; keepGoods(x); toast(`${p.name} (${v.label}): ${qty}`); };
  },
  /* ---- Storefronts ---- */
  async stores() {
    const list = await api("/shop/sellers");
    set(`${top_(t("Sellers and shops"))}<p class="small mute">Every seller here was checked by a Yumodi admin.</p><div>${list.map(x => `<button class="item" data-go="store/${x.id}"><span class="logo-tile" aria-hidden="true">${esc(x.business.replace(/^Demo /, "").split(/\s+/).slice(0, 2).map(w => w[0]).join(""))}</span><span class="grow"><b>${esc(x.business)}</b>${demo(x)}<br><span class="tiny mute">${esc(place(x) || x.market)} · ${x.products} ${x.products === 1 ? "product" : "products"} · ${x.delivers ? t("Delivers") : t("Pickup only")}</span></span></button>`).join("") || `<p class="mute">No sellers yet.</p>`}</div>`);
  },
  async store(id) {
    let x; try { x = await api("/shop/sellers/" + encodeURIComponent(id)); } catch (e) { if (e.status !== 404) throw e; return swap("stores"); }
    set(`${top_(esc(x.business))}<div class="card s"><div class="row"><span class="logo-tile big" aria-hidden="true">${esc(x.business.replace(/^Demo /, "").split(/\s+/).slice(0, 2).map(w => w[0]).join(""))}</span><span class="grow"><h1 style="font-size:22px">${esc(x.business)}</h1><span class="pill g">${ic("check")} ${t("Verified seller")}</span>${demo(x)}</span></div>
        ${x.about ? `<p>${esc(x.about)}</p>` : ""}
        <div class="small"><div class="row bt" style="min-height:30px"><span class="mute">${t("Location")}</span><b style="text-align:right">${esc([x.stall, place(x)].filter(Boolean).join(", ") || x.market)}</b></div><div class="row bt" style="min-height:30px"><span class="mute">${t("Market")}</span><b>${esc(x.market)}</b></div><div class="row bt" style="min-height:30px"><span class="mute">${t("Opening hours")}</span><b style="text-align:right">${esc(x.hours || "Not given")}</b></div><div class="row bt" style="min-height:30px"><span class="mute">${t("Delivery")}</span><b style="text-align:right">${x.delivers ? `${rwf(x.fee)}${x.areas ? " · " + esc(x.areas) : ""}` : "No"}</b></div><div class="row bt" style="min-height:30px"><span class="mute">${t("Pickup")}</span><b>${x.pickup ? "Yes" : "No"}</b></div>${x.stars ? `<div class="row bt" style="min-height:30px"><span class="mute">Rating</span><b>★ ${x.stars} (${x.ratings})</b></div>` : ""}</div>
        ${x.whatsapp ? `<a class="btn wide line" href="${esc(wa(x.whatsapp, `${t("Hello")} ${x.business}`))}" target="_blank" rel="noopener">${ic("chat")} WhatsApp</a>` : `<p class="tiny mute">This seller does not show a WhatsApp number. Order in Yumodi and they see it there.</p>`}</div>
      ${x.categories.map(c => `<h2>${esc(c[lang] ?? c.en)}</h2><div class="pgrid">${x.products.filter(p => p.category === c.key).map(goodsCard).join("")}</div>`).join("") || `<p class="mute">This seller has no products listed yet.</p>`}`);
  },
  /* ---- The test-mode payment screen. No money moves, no PIN is asked, nothing is sent to MTN or Airtel. ---- */
  async pay(ref) {
    const o = await api("/orders/" + encodeURIComponent(ref)), open = ["unpaid", "pending", "failed"].includes(o.pay_status) && !["cancelled", "declined"].includes(o.status);
    if (o.as !== "buyer" || !["mtn", "airtel"].includes(o.pay_mode)) return swap("order/" + ref);
    set(`${top_(t("Payment"))}<div class="card tintc small" role="note"><b>Simulated payment.</b> This screen pretends to be ${t(PAYS[o.pay_mode])} for the demonstration. No money moves, no PIN is asked and nothing is sent to MTN or Airtel.</div>
      <div class="card center s"><span class="small mute">${t("Order")} ${esc(o.ref)} · ${esc(o.seller.business)}</span><div class="big">${rwf(o.total)}</div><span class="pill">${t(PAYS[o.pay_mode])}</span>
        <p class="small">${o.pay_status === "paid" ? `<b class="green">${t(o.pay_source === "simulated" ? "Payment confirmed (simulated)" : "Paid (seller confirmed)")}</b>${o.pay_ref ? ` · ref ${esc(o.pay_ref)}` : ""}` : o.pay_status === "failed" ? `<b class="warn">${t("Failed")}</b>: the pretend company refused it. You can try again.` : o.pay_status === "refunded" ? t("Refunded") : `${t(PAID[o.pay_status])}`}</p></div>
      ${open && o.test ? `<ol class="small" style="padding-left:20px"><li>Check the amount and the order number.</li><li>Choose what the pretend Mobile Money company answers.</li><li>The order shows the result at once; a receipt is made for a successful payment.</li></ol><button class="btn wide" data-sim="paid">${t("Simulate a successful payment")}</button><button class="btn wide grey" data-sim="failed">${t("Simulate a failed payment")}</button>` : ""}
      ${open && !o.test ? `<p class="small mute">Mobile Money is not connected. Pay the seller directly and give the transaction reference on the order; the seller confirms it.</p>` : ""}
      <button class="btn wide line" data-go="order/${esc(o.ref)}">${t("See order")}</button>`);
    $$("[data-sim]").forEach(b => b.onclick = run(async () => { b.disabled = true; try { await api(`/orders/${encodeURIComponent(ref)}/simulate`, {json: {result: b.dataset.sim}}); } finally { b.disabled = false; } toast(b.dataset.sim === "paid" ? t("Payment confirmed (simulated)") : t("Failed")); await SCREENS.pay(ref); }));
  },
  /* ---- The seller's product editor: name, category, details, and a price and stock per variant ---- */
  async item(id) {
    const d = await api("/seller/products"), p = id === "new" ? {name: "", about: "", category: "pots", sub: "", unit: "piece", min_qty: 1, specs: {}, food: "", status: "active", variants: [{label: "", rwf: "", stock: 0}]} : d.products.find(x => String(x.id) === id);
    if (!p) return swap("seller/products");
    let rows = p.variants.map(v => ({...v}));
    set(`${top_(id === "new" ? t("Add a product") : esc(p.name))}<form class="s" id="pe">
      <div><label class="l" for="pn">Name</label><input class="field" id="pn" maxlength="80" required value="${esc(p.name)}"></div>
      <div><label class="l" for="pc">Category</label><select class="field" id="pc">${d.categories.map(c => `<option value="${c.key}" ${c.key === p.category ? "selected" : ""}>${esc(c[lang] ?? c.en)}</option>`).join("")}</select></div>
      <div class="row"><div class="grow"><label class="l" for="ps">Subcategory</label><input class="field" id="ps" maxlength="40" value="${esc(p.sub)}"></div><div style="width:120px"><label class="l" for="pu">Unit</label><select class="field" id="pu">${d.units.map(u => `<option value="${u}" ${u === p.unit ? "selected" : ""}>${esc(t(u))}</option>`).join("")}</select></div></div>
      <div><label class="l" for="pa">Description</label><textarea class="field" id="pa" rows="3" maxlength="500" style="border-radius:20px;padding:14px 20px">${esc(p.about)}</textarea></div>
      <div><label class="l" for="pd">Details: one per line, like <i>Material: Aluminium</i></label><textarea class="field" id="pd" rows="3" style="border-radius:20px;padding:14px 20px">${esc(Object.entries(p.specs).map(([k, v]) => `${k}: ${v}`).join("\n"))}</textarea></div>
      <div class="row"><div class="grow"><label class="l" for="pm">Smallest order</label><input class="field" id="pm" inputmode="numeric" maxlength="3" value="${p.min_qty}"></div><div class="grow"><label class="l" for="pf2">It is this food (optional)</label><select class="field" id="pf2"><option value="">–</option>${sellable().map(f => `<option value="${f.id}" ${f.id === p.food ? "selected" : ""}>${esc(food(f.id))}</option>`).join("")}</select></div></div>
      <h2>Sizes, colours or packs</h2><div id="pv"></div><button class="btn wide grey" type="button" id="pva">${ic("plus")} Add a variant</button>
      ${sw("pst", "On sale (buyers can see it)", p.status === "active")}
      <button class="btn wide">Save</button></form>`);
    const drawRows = () => { $("#pv").innerHTML = rows.map((v, i) => `<div class="card s"><div><label class="l" for="vl${i}">Size, colour or pack</label><input class="field" id="vl${i}" maxlength="40" value="${esc(v.label)}" placeholder="5 litres"></div><div class="row"><div class="grow"><label class="l" for="vr${i}">Price (RWF)</label><input class="field" id="vr${i}" inputmode="numeric" maxlength="7" value="${esc(v.rwf)}"></div><div class="grow"><label class="l" for="vk${i}">${t("Stock")}</label><input class="field" id="vk${i}" inputmode="numeric" maxlength="6" value="${esc(v.stock)}"></div></div>${rows.length > 1 ? `<button class="btn small line danger" type="button" data-vr="${i}">Remove</button>` : ""}</div>`).join(""); $$("[data-vr]").forEach(b => b.onclick = () => { read(); rows.splice(+b.dataset.vr, 1); drawRows(); }); };
    const read = () => { rows = rows.map((v, i) => ({...v, label: $("#vl" + i).value.trim(), rwf: parseInt($("#vr" + i).value, 10) || 0, stock: parseInt($("#vk" + i).value, 10) || 0})); };
    drawRows();
    $("#pva").onclick = () => { read(); rows.push({label: "", rwf: "", stock: 0}); drawRows(); };
    $("#pst").onclick = () => flip("pst");
    $("#pe").onsubmit = run(async e => {
      e.preventDefault(); read();
      const specs = Object.fromEntries($("#pd").value.split("\n").map(l => l.split(":")).filter(x => x.length > 1 && x[0].trim()).map(([k, ...v]) => [k.trim(), v.join(":").trim()]));
      const body = {name: $("#pn").value.trim(), category: $("#pc").value, sub: $("#ps").value.trim(), unit: $("#pu").value, about: $("#pa").value.trim(), specs, min_qty: parseInt($("#pm").value, 10) || 1, food: $("#pf2").value, status: on("pst") ? "active" : "hidden", variants: rows.map(v => ({...(v.id ? {id: v.id} : {}), label: v.label, rwf: v.rwf, stock: v.stock}))};
      await api(id === "new" ? "/seller/products" : "/seller/products/" + id, {method: id === "new" ? "POST" : "PUT", json: body});
      toast("Saved"); swap("seller/products");
    });
  },
});
