"""Yumodi API. Start with: uvicorn yumodi.main:app"""
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import account, community, exports, food, manage, market, reports, shop
from .config import BASE, ENV, ORIGINS
from .db import create_tables


@asynccontextmanager
async def start(_: FastAPI):
    create_tables()
    yield


app = FastAPI(title="Yumodi API", version="1.0", lifespan=start)
# Limits per phone/computer, per minute, for the routes that cost the most or could be abused.
# They are kept in this process's memory: with several servers, set the same limits in the load balancer.
LIMITS = {"/login/code": 5, "/login": 20, "/snap": 30, "/chat": 60, "/try/match": 120, "/orders": 20, "/feedback": 10,
          "/market/quote": 60, "/cook/posts": 30, "/seller": 10,
          "/orders/{ref}/status": 60, "/orders/{ref}/pay": 20, "/orders/{ref}/payment": 30,
          "/orders/{ref}/simulate": 20, "/seller/products": 30, "/shop/quote": 60}
_hits: dict[tuple, deque] = defaultdict(deque)


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    # Every order's steps share one counter per person, so trying many order references does not get round it.
    path_key = re.sub(r"^/orders/[^/]+/(status|pay|payment|simulate)$", r"/orders/{ref}/\1", path)
    limit = LIMITS.get(path_key)
    if limit and request.method == "POST" and ENV != "test":
        t = time.monotonic()
        if len(_hits) > 50_000:
            _hits.clear()
        q = _hits[(request.client.host if request.client else "", path_key)]
        while q and q[0] < t - 60:
            q.popleft()
        if len(q) >= limit:
            return JSONResponse({"detail": "Too many tries. Please wait a minute."}, 429)
        q.append(t)
    started = time.perf_counter()
    response = await call_next(request)
    response.headers["Server-Timing"] = f"app;dur={(time.perf_counter() - started) * 1000:.1f}"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"  # no other site may show these pages in a frame (clickjacking)
    if path.startswith("/photos/"):
        response.headers["Cache-Control"] = "public, max-age=604800"
    return response


app.add_middleware(GZipMiddleware, minimum_size=800)
app.add_middleware(CORSMiddleware, allow_origins=ORIGINS, allow_methods=["*"], allow_headers=["*"])
app.include_router(account.router)
app.include_router(food.router)
app.include_router(reports.router)
app.include_router(market.router)
app.include_router(shop.router)
app.include_router(community.router)
app.include_router(manage.router)
app.include_router(exports.router)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.mount("/photos", StaticFiles(directory=BASE / "static" / "photos"), name="photos")


def page(name: str) -> FileResponse:
    return FileResponse(BASE / "static" / name, headers={"Cache-Control": "no-cache"})


@app.get("/", include_in_schema=False)
async def landing():
    return page("landing.html")


@app.get("/app", include_in_schema=False)
async def phone_app():
    return page("app.html")


@app.get("/admin", include_in_schema=False)
async def admin_page():
    """Only the page: its data comes from /admin/* routes, which check the admin role themselves."""
    return page("admin.html")


@app.get("/sw.js", include_in_schema=False)
async def service_worker():
    """At the site's root so it may look after every page. Never cached, so a new version is found at once."""
    return FileResponse(BASE / "static" / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest", include_in_schema=False)
async def manifest():
    return FileResponse(BASE / "static" / "manifest.webmanifest", media_type="application/manifest+json",
                        headers={"Cache-Control": "no-cache"})


@app.get("/health")
async def health():
    return {"ok": True}
