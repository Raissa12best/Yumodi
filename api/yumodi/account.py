"""Login by phone code, profile, pantry, saved things and credits."""
import hashlib
import hmac
import re
import secrets
import uuid
from datetime import timedelta

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import activity, ai
from .config import BUNDLES, DEV, SECRET, UNLOCK_COST, WELCOME_CREDITS
from .db import Code, Mark, PantryItem, Payment, User, now, session

router = APIRouter(tags=["account"])
# How long each food usually keeps at home, in days. Used for "use soon" reminders.
KEEPS = {"spinach": 3, "greens": 3, "cassava_leaves": 3, "coriander": 4, "mushroom": 4, "fish": 2, "beef": 3, "goat": 3,
         "chicken": 3, "pork": 3, "milk": 4, "tomato": 6, "banana": 5, "avocado": 4, "bread": 4, "egg": 21, "cabbage": 14,
         "onion": 30, "potato": 30, "sweet_potato": 30, "garlic": 60, "rice": 180, "beans": 180, "maize_flour": 120}


# ---- Login ------------------------------------------------------------------------------------
class PhoneIn(BaseModel):
    phone: str = Field(max_length=20)


class CodeIn(PhoneIn):
    code: str = Field(pattern=r"^\d{6}$")


def clean_phone(p: str) -> str:
    d = re.sub(r"\D", "", p)
    d = "250" + d[1:] if len(d) == 10 and d.startswith("07") else "250" + d if len(d) == 9 and d.startswith("7") else d
    if not re.fullmatch(r"2507[2389]\d{7}", d):
        raise HTTPException(422, "Please enter a Rwandan mobile number, like 078 123 4567.")
    return "+" + d


def code_hash(phone: str, code: str) -> str:
    return hmac.new(SECRET.encode(), f"{phone}:{code}".encode(), hashlib.sha256).hexdigest()


@router.post("/login/code")
def send_code(body: PhoneIn, s: Session = Depends(session)):
    phone = clean_phone(body.phone)
    if not DEV:
        raise HTTPException(503, "Text messages are not connected yet.")  # plug the SMS company in here
    old = s.get(Code, phone)
    if old and (now() - old.sent).total_seconds() < 5:
        raise HTTPException(429, "Please wait a few seconds before asking for a new code.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    s.merge(Code(phone=phone, hash=code_hash(phone, code), expires=now() + timedelta(minutes=10), sent=now(), tries=0))
    s.commit()
    return {"phone": phone, "test_code": code, "note": "Test mode: the code is shown here instead of sent by SMS."}


@router.post("/login")
def login(body: CodeIn, s: Session = Depends(session)):
    phone = clean_phone(body.phone)
    # The try is counted in the database first, so guessing in parallel cannot beat the limit.
    counted = s.execute(update(Code).where(Code.phone == phone, Code.tries < 5, Code.expires > now())
                        .values(tries=Code.tries + 1)).rowcount
    s.commit()
    if not counted:
        old = s.get(Code, phone)
        if old and old.tries >= 5 and old.expires > now():
            raise HTTPException(401, "Too many wrong tries. Please ask for a new code.")
        raise HTTPException(401, "This code is too old. Please ask for a new one.")
    if not hmac.compare_digest(s.get(Code, phone).hash, code_hash(phone, body.code)):
        raise HTTPException(401, "That code is not right. Please check it and try again.")
    s.execute(delete(Code).where(Code.phone == phone))
    user = s.scalar(select(User).where(User.phone == phone))
    new = user is None
    if new:
        user = User(phone=phone, credits=WELCOME_CREDITS, prefs={})
        s.add(user)
    s.commit()
    if new:
        activity.record(s, user.id, "join", key=f"join:{user.id}")
    activity.record(s, user.id, "login")
    token = jwt.encode({"sub": str(user.id), "exp": now() + timedelta(days=30)}, SECRET, "HS256")
    return {"token": token, "new": new, "me": me_out(user)}


def current(authorization: str = Header(""), s: Session = Depends(session)) -> User:
    try:
        uid = int(jwt.decode(authorization.removeprefix("Bearer "), SECRET, ["HS256"])["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise HTTPException(401, "Please log in.")
    user = s.get(User, uid)
    if not user:
        raise HTTPException(401, "Please log in.")
    return user


# ---- Profile ----------------------------------------------------------------------------------
class Prefs(BaseModel):
    name: str | None = Field(None, max_length=60)
    lang: str | None = Field(None, pattern="^(en|rw|fr)$")
    moods: list[str] | None = Field(None, max_length=7)
    people: int | None = Field(None, ge=1, le=20)
    budget: int | None = Field(None, ge=1000, le=1_000_000)
    avoid: list[str] | None = Field(None, max_length=8)


def has_pass(u: User) -> bool:
    return bool(u.pass_until and u.pass_until > now())


def me_out(u: User) -> dict:
    return {"id": u.id, "phone": u.phone, "name": u.name, "credits": u.credits, "pass": has_pass(u), "admin": u.role == "admin",
            "pass_until": u.pass_until.isoformat() if u.pass_until else None,
            "prefs": {"lang": "en", "moods": [], "people": 4, "budget": 30000, "avoid": [], **(u.prefs or {})}}


@router.get("/me")
def me(u: User = Depends(current)):
    return me_out(u)


@router.patch("/me")
def edit_me(body: Prefs, u: User = Depends(current), s: Session = Depends(session)):
    d = body.model_dump(exclude_none=True)
    if "name" in d:
        u.name = d.pop("name").strip()
    if set(d.get("moods", [])) - set(ai.MOODS) or set(d.get("avoid", [])) - set(ai.AVOID):
        raise HTTPException(422, "Unknown choice.")
    u.prefs = {**(u.prefs or {}), **d}
    s.commit()
    return me_out(u)


@router.delete("/me")
def delete_me(u: User = Depends(current), s: Session = Depends(session)):
    """Deletes the person and everything linked to them."""
    s.execute(delete(User).where(User.id == u.id))
    s.commit()
    return {"ok": True}


# ---- Pantry -----------------------------------------------------------------------------------
class PantryIn(BaseModel):
    foods: list[str] = Field(max_length=40)


def pantry_of(u: User, s: Session) -> list[PantryItem]:
    return list(s.scalars(select(PantryItem).where(PantryItem.user_id == u.id).order_by(PantryItem.use_by)))


def pantry_out(items: list[PantryItem]) -> list[dict]:
    return [{"food": i.food, "days": (i.use_by.date() - now().date()).days} for i in items]


@router.get("/pantry")
def pantry(u: User = Depends(current), s: Session = Depends(session)):
    return pantry_out(pantry_of(u, s))


@router.post("/pantry")
def add_pantry(body: PantryIn, u: User = Depends(current), s: Session = Depends(session)):
    old = {i.food: i for i in pantry_of(u, s)}
    for f in dict.fromkeys(body.foods):
        if f not in ai.FOODS:
            raise HTTPException(422, f"Unknown food: {f}")
        use_by = now() + timedelta(days=KEEPS.get(f, 10))
        if f in old:
            old[f].use_by = use_by
        else:
            s.add(PantryItem(user_id=u.id, food=f, use_by=use_by))
    s.commit()
    return pantry_out(pantry_of(u, s))


@router.delete("/pantry/{food}")
def drop_pantry(food: str, u: User = Depends(current), s: Session = Depends(session)):
    s.execute(delete(PantryItem).where(PantryItem.user_id == u.id, PantryItem.food == food))
    s.commit()
    return pantry_out(pantry_of(u, s))


# ---- Saved, followed, stars, unlocked -----------------------------------------------------------
class MarkIn(BaseModel):
    kind: str = Field(pattern="^(save|follow|stars)$")
    item: str = Field(max_length=60)
    value: int = Field(1, ge=0, le=5)


def marks_of(u: User, s: Session) -> dict[str, dict[str, int]]:
    out: dict[str, dict[str, int]] = {"save": {}, "follow": {}, "stars": {}, "unlock": {}}
    for m in s.scalars(select(Mark).where(Mark.user_id == u.id)):
        out[m.kind][m.item] = m.value
    return out


@router.get("/marks")
def marks(u: User = Depends(current), s: Session = Depends(session)):
    return marks_of(u, s)


@router.post("/marks")
def set_mark(body: MarkIn, u: User = Depends(current), s: Session = Depends(session)):
    known = {c["id"] for c in ai.COOKS["cooks"]} if body.kind == "follow" else ai.RECIPES
    if body.item not in known:
        raise HTTPException(404, "Not found.")
    s.execute(delete(Mark).where(Mark.user_id == u.id, Mark.kind == body.kind, Mark.item == body.item))
    if body.value:
        s.add(Mark(user_id=u.id, kind=body.kind, item=body.item, value=body.value))
    s.commit()
    return marks_of(u, s)


# ---- Credits ----------------------------------------------------------------------------------
@router.post("/unlock/{rid}")
def unlock(rid: str, u: User = Depends(current), s: Session = Depends(session)):
    if rid not in ai.RECIPES:
        raise HTTPException(404, "Recipe not found.")
    if s.scalar(select(Mark.id).where(Mark.user_id == u.id, Mark.kind == "unlock", Mark.item == rid)):
        return me_out(u)
    free = has_pass(u)
    if not free:
        # Checked and taken in one database step: two taps can never spend the same credits twice.
        paid = s.execute(update(User).where(User.id == u.id, User.credits >= UNLOCK_COST)
                         .values(credits=User.credits - UNLOCK_COST)).rowcount
        if not paid:
            raise HTTPException(402, "Not enough credits.")
    s.add(Mark(user_id=u.id, kind="unlock", item=rid))
    try:
        s.commit()
    except IntegrityError:  # the other tap won; its payment stands and this one is undone
        s.rollback()
    else:
        activity.record(s, u.id, "unlock", ref=rid, credits=0 if free else UNLOCK_COST, key=f"unlock:{u.id}:{rid}")
    s.refresh(u)
    return me_out(u)


class BuyIn(BaseModel):
    bundle: str


@router.get("/bundles")
def bundles():
    return {"bundles": BUNDLES, "unlock_cost": UNLOCK_COST, "test_mode": DEV}


@router.post("/payments")
def pay(body: BuyIn, u: User = Depends(current), s: Session = Depends(session)):
    b = BUNDLES.get(body.bundle)
    if not b:
        raise HTTPException(404, "Unknown bundle.")
    if not DEV:
        raise HTTPException(503, "Mobile Money is not connected yet.")  # plug MTN MoMo / Airtel Money in here
    p = Payment(id=str(uuid.uuid4()), user_id=u.id, bundle=body.bundle, rwf=b["rwf"], at=now(), status="waiting", test=DEV)
    s.add(p)
    s.commit()
    activity.record(s, u.id, "pay_start", ref=p.id, tag=p.bundle, status="waiting", key=f"pay:{p.id}:start")
    return pay_out(p)


def pay_out(p: Payment) -> dict:
    return {"id": p.id, "bundle": p.bundle, "rwf": p.rwf, "status": p.status, "at": p.at.isoformat(), "test": DEV}


@router.post("/payments/{pid}/confirm")
def confirm(pid: str, u: User = Depends(current), s: Session = Depends(session)):
    """Test mode only: stands in for the Mobile Money company's answer. No real money moves."""
    if not DEV:
        raise HTTPException(404, "Not found.")
    p = s.get(Payment, pid)
    if not p or p.user_id != u.id:
        raise HTTPException(404, "Payment not found.")
    first = s.execute(update(Payment).where(Payment.id == pid, Payment.status == "waiting").values(status="paid")).rowcount
    b, renew = BUNDLES[p.bundle], has_pass(u)
    if first:
        s.execute(update(User).where(User.id == u.id).values(credits=User.credits + b["credits"]))
        if b["days"]:
            u.pass_until = max(u.pass_until or now(), now()) + timedelta(days=b["days"])
    s.commit()
    if first:  # a second confirmation changes nothing, so it records nothing
        activity.record(s, u.id, "pay_done", ref=pid, tag=p.bundle, status="paid", key=f"pay:{pid}:paid")
        if b["days"]:
            activity.record(s, u.id, "pass_renew" if renew else "pass_start", ref=pid, tag=p.bundle, key=f"pass:{pid}")
    s.refresh(u)
    s.refresh(p)
    return {"payment": pay_out(p), "me": me_out(u)}


@router.get("/payments")
def payments(u: User = Depends(current), s: Session = Depends(session)):
    q = select(Payment).where(Payment.user_id == u.id).order_by(Payment.at.desc()).limit(30)
    return [pay_out(p) for p in s.scalars(q)]
