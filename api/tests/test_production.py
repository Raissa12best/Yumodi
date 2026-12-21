"""Production mode: no test login codes, no free test payments, no public signing secret.

Settings are read once when the server starts, so each check starts a separate Python process with its own settings.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

API = Path(__file__).resolve().parent.parent
SECRET = "a-long-random-secret-only-for-this-test-0123456789"

# Runs in the separate process: makes one account directly in the database, signs its token with the real secret,
# then tries everything that only test mode allows.
PROBE = """
import json, jwt
from datetime import timedelta
from fastapi.testclient import TestClient
from yumodi import main
from yumodi.account import stamp
from yumodi.config import SECRET
from yumodi.db import Payment, SessionLocal, User, now

with TestClient(main.app) as c:
    with SessionLocal() as s:
        u = User(phone="+250781234567", credits=10, prefs={})
        s.add(u)
        s.commit()
        s.add(Payment(id="p1", user_id=u.id, bundle="starter", rwf=1000, status="waiting", test=False))
        s.commit()
        uid = u.id
    sign = lambda key: {"Authorization": "Bearer " + jwt.encode({"sub": str(uid), "iat": stamp(now()), "exp": now() + timedelta(days=1)}, key, "HS256")}
    me = sign(SECRET)
    out = {
        "code": c.post("/login/code", json={"phone": "0781234567"}).status_code,
        "code_body": c.post("/login/code", json={"phone": "0781234567"}).text,
        "pay": c.post("/payments", json={"bundle": "starter"}, headers=me).status_code,
        "confirm": c.post("/payments/p1/confirm", headers=me).status_code,
        "credits": c.get("/me", headers=me).json()["credits"],
        "test_mode": c.get("/bundles").json()["test_mode"],
        "dev_secret": c.get("/me", headers=sign("dev-only-secret-change-me-in-production")).status_code,
        "cors": c.options("/me", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
                 .headers.get("access-control-allow-origin"),
    }
print("RESULT" + json.dumps(out))
"""


def start(tmp_path, **env) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("YUMODI_")}
    clean |= {"DATABASE_URL": f"sqlite:///{tmp_path / 'prod.db'}", **env}
    return subprocess.run([sys.executable, "-c", PROBE], cwd=API, env=clean, capture_output=True, text=True, timeout=120)


@pytest.mark.parametrize("env", [{"YUMODI_ENV": "production"},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": SECRET},
                                 {"YUMODI_ENV": "production", "YUMODI_ORIGINS": "https://yumodi.rw"},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": "too-short", "YUMODI_ORIGINS": "https://yumodi.rw"},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": SECRET, "YUMODI_ORIGINS": "https://yumodi.rw,*"},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": SECRET, "YUMODI_ORIGINS": " * "},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": SECRET, "YUMODI_ORIGINS": " , "},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": SECRET, "YUMODI_ORIGINS": "https://*.example.com"},
                                 {"YUMODI_ENV": "production", "YUMODI_SECRET": SECRET,
                                  "YUMODI_ORIGINS": "https://yumodi.rw,https://*.example.com"}])
def test_production_refuses_to_start_with_demo_settings(tmp_path, env):
    r = start(tmp_path, **env)
    assert r.returncode != 0 and "Set YUMODI_SECRET and YUMODI_ORIGINS" in r.stderr


def test_production_turns_every_test_shortcut_off(tmp_path):
    r = start(tmp_path, YUMODI_ENV="production", YUMODI_SECRET=SECRET, YUMODI_ORIGINS="https://yumodi.rw")
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout.split("RESULT", 1)[1])
    assert out["code"] == 503 and "test_code" not in out["code_body"]  # no code is ever shown on screen
    assert out["pay"] == 503  # Mobile Money is not connected, so nothing can be bought
    assert out["confirm"] == 404 and out["credits"] == 10  # the test Approve button does not exist
    assert out["test_mode"] is False
    assert out["dev_secret"] == 401  # a token signed with the public demo secret is refused
    assert out["cors"] is None  # only the named site may call the API from a browser


def test_production_refuses_on_screen_codes(tmp_path):
    r = start(tmp_path, YUMODI_ENV="production", YUMODI_SECRET=SECRET, YUMODI_ORIGINS="https://yumodi.rw", YUMODI_OTP="screen")
    assert r.returncode != 0 and "only works with YUMODI_ENV=dev" in r.stderr


def test_the_demo_database_never_sends_real_sms(tmp_path):
    demo = {"DATABASE_URL": f"sqlite:///{tmp_path / 'demo-market.db'}"}
    r = start(tmp_path, YUMODI_ENV="dev", YUMODI_OTP="sms", **demo)
    assert r.returncode != 0 and "demo database only works with codes on screen" in r.stderr
    r = start(tmp_path, YUMODI_ENV="production", YUMODI_SECRET=SECRET, YUMODI_ORIGINS="https://yumodi.rw", **demo)
    assert r.returncode != 0 and "demo database" in r.stderr
