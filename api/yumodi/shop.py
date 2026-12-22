"""The product catalogue: food and kitchen goods (pots, knives, appliances, packs of rice) with sizes or colours,
each with its own price and stock, sold by verified sellers, plus each seller's storefront.

The 66 AI foods keep their own price lists (market.py), so recipes can still price their ingredients. Products are
ordered through the same checkout (one order per seller); their stock is taken when the seller confirms the order
and given back if it is cancelled (market.take_stock, market.give_back).
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import activity
from .account import current
from .config import DEMO_DB, DEV
from .db import Market, Product, Seller, StockMove, User, Variant, now, session
from .market import DISTRICTS, LOW_STOCK, PRIVATE, SELLABLE, ratings, seller_out, stall

router = APIRouter(tags=["shop"])
# key: (English, Kinyarwanda, French, food or kitchen). REVIEW TRANSLATION: the Kinyarwanda needs a native speaker.
CATEGORIES = {
    "produce": ("Vegetables and fruits", "Imboga n'imbuto", "Légumes et fruits", "food"),
    "grains": ("Cereals and grains", "Ibinyampeke", "Céréales et grains", "food"),
    "meat": ("Meat, fish and poultry", "Inyama, amafi n'inkoko", "Viande, poisson et volaille", "food"),
    "dairy": ("Dairy and eggs", "Amata n'amagi", "Produits laitiers et œufs", "food"),
    "oils": ("Cooking oils and spices", "Amavuta n'ibirungo", "Huiles et épices", "food"),
    "utensils": ("Kitchen utensils", "Ibikoresho byo mu gikoni", "Ustensiles de cuisine", "kitchen"),
    "pots": ("Pots and pans", "Inkono n'amasafuriya", "Casseroles et poêles", "kitchen"),
    "knives": ("Knives and cutting tools", "Ibyuma byo gukata", "Couteaux et découpe", "kitchen"),
    "tableware": ("Plates, cups and serving", "Amasahani n'ibikombe", "Assiettes, tasses et service", "kitchen"),
    "storage": ("Food storage containers", "Ibibika ibiribwa", "Boîtes de conservation", "kitchen"),
    "appliances": ("Kitchen appliances", "Imashini zo mu gikoni", "Électroménager de cuisine", "kitchen"),
    "cleaning": ("Cleaning and hygiene", "Isuku yo mu gikoni", "Nettoyage et hygiène", "kitchen"),
}
UNITS = ["piece", "set", "pack", "kg", "g", "litre", "bag", "tray", "bottle", "dozen", "bunch"]


def category_out(k: str, count: int = 0) -> dict:
    en, rw, fr, kind = CATEGORIES[k]
    return {"key": k, "en": en, "rw": rw, "fr": fr, "kind": kind, "count": count}


def product_out(p: Product, variants: list[Variant], x: Seller | None = None, m: Market | None = None,
                rate: tuple[float, int] | None = None, private: bool = False) -> dict:
    vs = sorted(variants, key=lambda v: v.rwf)
    d = {"id": p.id, "name": p.name, "about": p.about, "category": p.category, "sub": p.sub, "kind": CATEGORIES[p.category][3],
         "unit": p.unit, "min_qty": p.min_qty, "specs": p.specs or {}, "food": p.food, "demo": p.demo,
         "from": vs[0].rwf if vs else 0, "to": vs[-1].rwf if vs else 0, "stock": sum(v.stock for v in vs),
         "variants": [{"id": v.id, "label": v.label, "rwf": v.rwf, "stock": v.stock, "low": v.stock <= LOW_STOCK} for v in vs],
         "updated": activity.stamp(p.updated)}
    if x:
        d["seller"] = seller_out(x, m, rate)
    if private:
        d["status"] = p.status
    return d


def on_sale(s: Session, *where) -> list[tuple[Product, Seller, Market]]:
    """Active products of stalls buyers may see: verified, and the owner's account not suspended (as market.offers)."""
    q = (select(Product, Seller, Market).join(Seller, Seller.id == Product.seller_id).join(Market, Market.id == Seller.market_id)
         .join(User, User.id == Seller.user_id).where(Product.status == "active", Seller.status == "verified", User.status == "active", *where))
    return s.execute(q).all()


def variants_of(s: Session, ids) -> dict[int, list[Variant]]:
    out: dict[int, list[Variant]] = {i: [] for i in ids}
    for v in s.scalars(select(Variant).where(Variant.product_id.in_(list(ids)))) if ids else []:
        out[v.product_id].append(v)
    return out


def cards(s: Session, rows) -> list[dict]:
    vs, rate = variants_of(s, {p.id for p, _, _ in rows}), ratings(s, {x.id for _, x, _ in rows})
    return [product_out(p, vs[p.id], x, m, rate.get(x.id)) for p, x, m in rows]


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-zà-ÿ]+", text.lower()) if len(w) > 3}


# ---- Browsing --------------------------------------------------------------------------------------------------
@router.get("/shop/info")
def info(s: Session = Depends(session)):
    """The catalogue's categories with how many products are on sale in each, and whether this is a demo server."""
    count: dict[str, int] = {}
    for p, _, _ in on_sale(s):
        count[p.category] = count.get(p.category, 0) + 1
    return {"demo": DEMO_DB, "test": DEV, "categories": [category_out(k, count.get(k, 0)) for k in CATEGORIES],
            "districts": DISTRICTS, "units": UNITS}


@router.get("/shop/products")
def products(q: str = Query("", max_length=60), category: str = Query("", max_length=20), kind: str = Query("", pattern="^(|food|kitchen)$"),
             seller: int | None = Query(None, ge=1), low: int | None = Query(None, ge=0), high: int | None = Query(None, ge=0),
             sort: str = Query("price", pattern="^(price|name|new)$"), s: Session = Depends(session)):
    """Search and filter what is on sale. A price filter keeps a product when any of its variants fits."""
    if category and category not in CATEGORIES:
        raise HTTPException(404, "Unknown category.")
    where = [Product.category == category] if category else []
    if seller:
        where.append(Product.seller_id == seller)
    out = cards(s, on_sale(s, *where))
    if kind:
        out = [p for p in out if p["kind"] == kind]
    if q.strip():
        want = q.strip().lower()
        out = [p for p in out if want in " ".join([p["name"], p["about"], p["sub"], p["seller"]["business"], *CATEGORIES[p["category"]][:3]]).lower()]
    out = [p for p in out if (low is None or p["to"] >= low) and (high is None or p["from"] <= high)]
    key = {"price": lambda p: p["from"], "name": lambda p: p["name"].lower(), "new": lambda p: p["updated"]}[sort]
    return sorted(out, key=key, reverse=sort == "new")[:200]


@router.get("/shop/products/{pid}")
def product(pid: int, s: Session = Depends(session)):
    """One product with its variants and seller, and the same kind of product at other sellers, cheapest first."""
    rows = on_sale(s, Product.id == pid)
    if not rows:
        raise HTTPException(404, "This product is not on sale.")
    me = cards(s, rows)[0]
    mine = words(me["name"])
    others = [r for r in on_sale(s, Product.category == me["category"], Product.id != pid, Product.seller_id != rows[0][1].id)
              if (me["food"] and r[0].food == me["food"]) or mine & words(r[0].name)]
    return {**me, "similar": sorted(cards(s, others), key=lambda p: p["from"])[:6]}


@router.get("/shop/sellers")
def stores(s: Session = Depends(session)):
    """Every storefront buyers may visit, with how many products each has on sale."""
    count: dict[int, int] = {}
    for p, _, _ in on_sale(s):
        count[p.seller_id] = count.get(p.seller_id, 0) + 1
    q = (select(Seller, Market).join(Market, Market.id == Seller.market_id).join(User, User.id == Seller.user_id)
         .where(Seller.status == "verified", User.status == "active").order_by(Seller.business))
    rows = s.execute(q).all()
    rate = ratings(s, {x.id for x, _ in rows})
    return [{**seller_out(x, m, rate.get(x.id)), "products": count.get(x.id, 0)} for x, m in rows]


@router.get("/shop/sellers/{sid}")
def store(sid: int, s: Session = Depends(session)):
    """A seller's storefront: who they are, where, hours, delivery or pickup, and everything they have on sale."""
    row = s.execute(select(Seller, Market, User).join(Market, Market.id == Seller.market_id).join(User, User.id == Seller.user_id)
                    .where(Seller.id == sid, Seller.status == "verified", User.status == "active")).first()
    if not row:
        raise HTTPException(404, "This seller is not available.")
    x, m, _ = row
    goods = sorted(cards(s, on_sale(s, Product.seller_id == sid)), key=lambda p: (p["category"], p["name"]))
    return {**seller_out(x, m, ratings(s, {x.id}).get(x.id)), "products": goods,
            "categories": [category_out(k, sum(p["category"] == k for p in goods)) for k in CATEGORIES if any(p["category"] == k for p in goods)]}


class Pick(BaseModel):
    variant_id: int
    qty: int = Field(1, ge=1, le=100)


class PicksIn(BaseModel):
    items: list[Pick] = Field(min_length=1, max_length=30)


@router.post("/shop/quote")
def quote(body: PicksIn, _: User = Depends(current), s: Session = Depends(session)):
    """Prices the products in a basket from the sellers' lists now, and says what cannot be bought as it is (gone,
    out of stock, fewer left, below the smallest order). The checkout checks all of it again."""
    want = {i.variant_id: i.qty for i in body.items}
    rows = {v.id: (v, p, x, m) for v, p, x, m in s.execute(
        select(Variant, Product, Seller, Market).join(Product, Product.id == Variant.product_id).join(Seller, Seller.id == Product.seller_id)
        .join(Market, Market.id == Seller.market_id).join(User, User.id == Seller.user_id)
        .where(Variant.id.in_(list(want)), Product.status == "active", Seller.status == "verified", User.status == "active"))}
    out = []
    for vid, qty in want.items():
        if vid not in rows:
            out.append({"variant_id": vid, "qty": qty, "problem": "No longer on sale."})
            continue
        v, p, x, m = rows[vid]
        problem = ("Out of stock." if not v.stock else f"Only {v.stock} left." if qty > v.stock
                   else f"The smallest order is {p.min_qty}." if qty < p.min_qty else "")
        out.append({"variant_id": vid, "qty": qty, "product": p.id, "name": p.name, "label": v.label, "unit": p.unit,
                    "category": p.category, "rwf": v.rwf, "stock": v.stock, "min_qty": p.min_qty, "demo": p.demo,
                    "seller": seller_out(x, m), "problem": problem})
    return {"items": out}


# ---- The seller's own products ----------------------------------------------------------------------------------
class VariantIn(BaseModel):
    id: int | None = None
    label: str = Field(min_length=1, max_length=40)
    rwf: int = Field(ge=10, le=5_000_000)
    stock: int = Field(0, ge=0, le=100_000)


class ProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    about: str = Field("", max_length=500)
    category: str = Field(max_length=20)
    sub: str = Field("", max_length=40)
    unit: str = Field("piece", max_length=10)
    min_qty: int = Field(1, ge=1, le=100)
    specs: dict[str, str] = Field(default_factory=dict, max_length=12)
    food: str = Field("", max_length=30)
    status: str = Field("active", pattern="^(active|hidden)$")
    variants: list[VariantIn] = Field(min_length=1, max_length=12)

    @field_validator("specs")
    @classmethod
    def short(cls, v: dict[str, str]) -> dict[str, str]:
        if any(len(k) > 30 or len(x) > 80 for k, x in v.items()):
            raise ValueError("Each detail is at most 30 characters, its value 80.")
        return {k.strip(): x.strip() for k, x in v.items() if k.strip() and x.strip()}


def check(body: ProductIn) -> None:
    if body.category not in CATEGORIES:
        raise HTTPException(422, "Please choose a category from the list.")
    if body.unit not in UNITS:
        raise HTTPException(422, "Please choose a unit from the list.")
    if body.food and body.food not in SELLABLE:
        raise HTTPException(422, "Unknown food.")
    if len({v.label.strip().lower() for v in body.variants}) < len(body.variants):
        raise HTTPException(422, "Two variants have the same name.")


def mine(s: Session, x: Seller) -> list[dict]:
    ps = s.scalars(select(Product).where(Product.seller_id == x.id).order_by(Product.category, Product.name)).all()
    vs = variants_of(s, {p.id for p in ps})
    return [product_out(p, vs[p.id], private=True) for p in ps]


@router.get("/seller/products")
def my_products(response: Response, x: Seller = Depends(stall), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    return {"products": mine(s, x), "low_stock": LOW_STOCK, "categories": [category_out(k) for k in CATEGORIES], "units": UNITS}


def save_variants(s: Session, x: Seller, p: Product, given: list[VariantIn]) -> None:
    """Writes the variants as given: changed, added, and removed when left out. Every stock change is logged."""
    old = {v.id: v for v in s.scalars(select(Variant).where(Variant.product_id == p.id))}
    t = now()
    for g in given:
        v = old.pop(g.id, None) if g.id else None
        if g.id and not v:
            raise HTTPException(404, "Variant not found.")
        if not v:
            v = Variant(user_id=x.user_id, product_id=p.id, label=g.label.strip(), rwf=g.rwf, stock=0)
            s.add(v)
            s.flush()
        if g.stock != v.stock:
            s.add(StockMove(user_id=x.user_id, variant_id=v.id, change=g.stock - v.stock, why="seller", at=t))
        v.label, v.rwf, v.stock, v.updated = g.label.strip(), g.rwf, g.stock, t
    for v in old.values():
        s.delete(v)


@router.post("/seller/products")
def add_product(body: ProductIn, x: Seller = Depends(stall), s: Session = Depends(session)):
    """A new product. Buyers see it once the stall is verified (like the stall's food prices)."""
    check(body)
    p = Product(user_id=x.user_id, seller_id=x.id, **body.model_dump(exclude={"variants"}), demo=DEMO_DB)
    s.add(p)
    s.flush()
    save_variants(s, x, p, body.variants)
    s.commit()
    return {"id": p.id, "products": mine(s, x)}


def own_product(pid: int, x: Seller, s: Session) -> Product:
    p = s.get(Product, pid)
    if not p or p.seller_id != x.id:
        raise HTTPException(404, "Product not found.")
    return p


@router.put("/seller/products/{pid}")
def edit_product(pid: int, body: ProductIn, x: Seller = Depends(stall), s: Session = Depends(session)):
    check(body)
    p = own_product(pid, x, s)
    for k, v in body.model_dump(exclude={"variants"}).items():
        setattr(p, k, v)
    p.updated = now()
    save_variants(s, x, p, body.variants)
    s.commit()
    return {"id": p.id, "products": mine(s, x)}


class StockIn(BaseModel):
    stock: int = Field(ge=0, le=100_000)


@router.post("/seller/variants/{vid}/stock")
def set_stock(vid: int, body: StockIn, x: Seller = Depends(stall), s: Session = Depends(session)):
    """The quick stock update from the product list: the new count, logged as a stock move."""
    v = s.get(Variant, vid)
    if not v or own_product(v.product_id, x, s) is None:
        raise HTTPException(404, "Variant not found.")
    if body.stock != v.stock:
        s.add(StockMove(user_id=x.user_id, variant_id=v.id, change=body.stock - v.stock, why="seller"))
        v.stock, v.updated = body.stock, now()
    s.commit()
    return {"id": v.id, "stock": v.stock, "low": v.stock <= LOW_STOCK}
