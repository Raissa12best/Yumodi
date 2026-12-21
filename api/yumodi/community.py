"""Cooks who post their own recipes, reviews from the people who cooked them, and feedback to the Yumodi team."""
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import activity, ai
from .account import current, me_out
from .db import Feedback, Order, Post, Review, User, session

router = APIRouter(tags=["community"])
PRIVATE = {"Cache-Control": "no-store"}


# ---- Becoming a cook --------------------------------------------------------------------------------------------
@router.post("/me/cook")
def become_cook(u: User = Depends(current), s: Session = Depends(session)):
    """Anyone with a normal account can start posting recipes. Admins can remove a recipe that breaks the rules."""
    if u.role not in ("user", "cook"):
        raise HTTPException(422, "Seller and admin accounts cannot post recipes. Please use another number.")
    u.role = "cook"
    s.commit()
    return me_out(u)


def cook(u: User = Depends(current)) -> User:
    if u.role != "cook":
        raise HTTPException(403, "Only cooks can open this. Choose \"I cook and share recipes\" in Me first.")
    return u


# ---- A cook's own recipes ---------------------------------------------------------------------------------------
class PostIn(BaseModel):
    title: str = Field(min_length=3, max_length=80)
    about: str = Field("", max_length=400)
    foods: list[str] = Field([], max_length=30)
    ingredients: list[str] = Field(min_length=1, max_length=40)
    steps: list[str] = Field(min_length=1, max_length=30)
    minutes: int = Field(0, ge=0, le=1440)
    serves: int = Field(4, ge=1, le=50)
    lang: str = Field("en", pattern="^(en|rw|fr)$")
    publish: bool = False


def clean_lines(lines: list[str], most: int) -> list[str]:
    out = [ln.strip()[:most] for ln in lines if ln.strip()]
    if not out:
        raise HTTPException(422, "Please write at least one ingredient and one step.")
    return out


def stars_of(s: Session, ids) -> dict[int, tuple[float, int]]:
    q = select(Review.post_id, func.avg(Review.stars), func.count()).where(Review.post_id.in_(ids)).group_by(Review.post_id)
    return {pid: (round(float(a), 1), n) for pid, a, n in s.execute(q)} if ids else {}


def post_out(p: Post, rate: tuple[float, int] | None, author: User | None = None, full: bool = False) -> dict:
    d = {"id": p.id, "title": p.title, "about": p.about, "foods": p.foods, "minutes": p.minutes, "serves": p.serves,
         "lang": p.lang, "status": p.status, "views": p.views, "demo": p.demo, "at": activity.stamp(p.at),
         "stars": rate[0] if rate else None, "reviews": rate[1] if rate else 0,
         "cook": (author.name or "Yumodi cook") if author else None}
    if full:
        d.update(ingredients=p.ingredients, steps=p.steps)
    return d


def apply(p: Post, body: PostIn) -> None:
    if set(body.foods) - set(ai.FOODS):
        raise HTTPException(422, "Unknown food.")
    p.title, p.about, p.foods = body.title.strip(), body.about.strip(), list(dict.fromkeys(body.foods))
    p.ingredients, p.steps = clean_lines(body.ingredients, 160), clean_lines(body.steps, 600)
    p.minutes, p.serves, p.lang = body.minutes, body.serves, body.lang
    if p.status != "removed":
        p.status = "published" if body.publish else "draft"


def mine(pid: int, u: User, s: Session) -> Post:
    p = s.get(Post, pid)
    if not p or p.user_id != u.id:
        raise HTTPException(404, "Recipe not found.")
    return p


@router.get("/cook/posts")
def my_posts(u: User = Depends(cook), s: Session = Depends(session)):
    posts = s.scalars(select(Post).where(Post.user_id == u.id).order_by(Post.at.desc())).all()
    rate = stars_of(s, [p.id for p in posts])
    return [post_out(p, rate.get(p.id), full=True) for p in posts]


@router.post("/cook/posts")
def new_post(body: PostIn, u: User = Depends(cook), s: Session = Depends(session)):
    p = Post(user_id=u.id, title="", status="draft")
    apply(p, body)
    s.add(p)
    s.commit()
    activity.record(s, u.id, "post", ref=f"post {p.id}", status=p.status)
    return post_out(p, None, full=True)


@router.put("/cook/posts/{pid}")
def edit_post(pid: int, body: PostIn, u: User = Depends(cook), s: Session = Depends(session)):
    p = mine(pid, u, s)
    apply(p, body)
    s.commit()
    return post_out(p, stars_of(s, [p.id]).get(p.id), full=True)


@router.delete("/cook/posts/{pid}")
def drop_post(pid: int, u: User = Depends(cook), s: Session = Depends(session)):
    s.delete(mine(pid, u, s))
    s.commit()
    return {"ok": True}


@router.get("/cook/dashboard")
def cook_dashboard(response: Response, u: User = Depends(cook), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    posts = s.scalars(select(Post).where(Post.user_id == u.id)).all()
    ids = [p.id for p in posts]
    reviews = s.execute(select(Review, Post.title, User.name).join(Post, Post.id == Review.post_id).join(User, User.id == Review.user_id)
                        .where(Review.post_id.in_(ids)).order_by(Review.at.desc()).limit(100)).all() if ids else []
    stars = [r.stars for r, *_ in reviews]
    return {"posts": len(posts), "published": sum(p.status == "published" for p in posts), "views": sum(p.views for p in posts),
            "average": round(sum(stars) / len(stars), 1) if stars else None, "review_count": len(stars),
            "reviews": [review_out(r, who, title) for r, title, who in reviews]}


def review_out(r: Review, who: str | None, title: str | None = None) -> dict:
    return {"id": r.id, "post": r.post_id, "title": title, "stars": r.stars, "text": r.text, "reply": r.reply,
            "by": (who or "Yumodi user").split(" ")[0], "at": activity.stamp(r.at), "demo": r.demo}


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.post("/cook/reviews/{rid}/reply")
def reply(rid: int, body: ReplyIn, u: User = Depends(cook), s: Session = Depends(session)):
    r = s.get(Review, rid)
    if not r or s.get(Post, r.post_id).user_id != u.id:
        raise HTTPException(404, "Review not found.")
    r.reply = body.text.strip()
    s.commit()
    return review_out(r, None)


# ---- Everyone: reading and reviewing cooks' recipes ----------------------------------------------------------------
@router.get("/posts")
def posts(s: Session = Depends(session), _: User = Depends(current)):
    rows = s.execute(select(Post, User).join(User, User.id == Post.user_id).where(Post.status == "published")
                     .order_by(Post.at.desc()).limit(100)).all()
    rate = stars_of(s, [p.id for p, _ in rows])
    return [post_out(p, rate.get(p.id), a) for p, a in rows]


@router.get("/posts/{pid}")
def one_post(pid: int, u: User = Depends(current), s: Session = Depends(session)):
    p = s.get(Post, pid)
    if not p or p.status != "published" and p.user_id != u.id:
        raise HTTPException(404, "Recipe not found.")
    if p.user_id != u.id:
        s.execute(update(Post).where(Post.id == pid).values(views=Post.views + 1))
        s.commit()
        s.refresh(p)
    revs = s.execute(select(Review, User.name).join(User, User.id == Review.user_id).where(Review.post_id == pid)
                     .order_by(Review.at.desc()).limit(50)).all()
    out = post_out(p, stars_of(s, [pid]).get(pid), s.get(User, p.user_id), full=True)
    out["review_list"] = [review_out(r, who) for r, who in revs]
    out["mine"] = next((r.stars for r, _ in revs if r.user_id == u.id), 0)
    return out


class ReviewIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    text: str = Field("", max_length=500)


@router.post("/posts/{pid}/review")
def review(pid: int, body: ReviewIn, u: User = Depends(current), s: Session = Depends(session)):
    """One review per person per recipe; sending again changes it. A cook cannot review their own recipe."""
    p = s.get(Post, pid)
    if not p or p.status != "published":
        raise HTTPException(404, "Recipe not found.")
    if p.user_id == u.id:
        raise HTTPException(422, "You cannot review your own recipe.")
    r = s.scalar(select(Review).where(Review.user_id == u.id, Review.post_id == pid))
    if r:
        r.stars, r.text = body.stars, body.text.strip()
    else:
        s.add(Review(user_id=u.id, post_id=pid, stars=body.stars, text=body.text.strip()))
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
    activity.record(s, u.id, "review", ref=f"post {pid}", status=str(body.stars))
    return one_post(pid, u, s)


# ---- Feedback and complaints ----------------------------------------------------------------------------------------
CATEGORIES = {"problem": "a problem in the app", "order": "an order", "seller": "a seller", "price": "a wrong price",
              "recipe": "a recipe", "idea": "an idea", "other": "something else"}


class FeedbackIn(BaseModel):
    category: str = Field(pattern="^(" + "|".join(CATEGORIES) + ")$")
    message: str = Field(min_length=5, max_length=1000)
    order_ref: str = Field("", max_length=16)


@router.post("/feedback")
def send_feedback(body: FeedbackIn, u: User = Depends(current), s: Session = Depends(session)):
    ref = body.order_ref.strip().upper()
    if ref and not s.scalar(select(Order.id).where(Order.ref == ref, Order.user_id == u.id)):
        raise HTTPException(404, "Order not found.")
    f = Feedback(user_id=u.id, role=u.role, category=body.category, message=body.message.strip(), order_ref=ref,
                 priority="high" if body.category in ("order", "seller") else "normal")
    s.add(f)
    s.commit()
    activity.record(s, u.id, "feedback", ref=ref or None, tag=body.category)
    return feedback_out(f)


def feedback_out(f: Feedback) -> dict:
    """What the sender sees: never the team's internal notes."""
    return {"id": f.id, "category": f.category, "message": f.message, "order_ref": f.order_ref, "status": f.status,
            "at": activity.stamp(f.at)}


@router.get("/feedback")
def my_feedback(response: Response, u: User = Depends(current), s: Session = Depends(session)):
    response.headers.update(PRIVATE)
    return [feedback_out(f) for f in s.scalars(select(Feedback).where(Feedback.user_id == u.id).order_by(Feedback.at.desc()).limit(50))]
