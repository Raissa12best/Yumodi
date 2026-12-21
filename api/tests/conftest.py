"""Shared by every test file: a fresh database, the test client, and a logged-in person."""
import os

import pytest

from safe_db import UnsafeDatabase, choose_test_database  # tests/ is on the import path

# A fresh SQLite file, or an empty PostgreSQL test database named on purpose. Never DATABASE_URL itself, so a shell
# set up for the demo server cannot point the tests at real data. An unsafe choice stops the run (see safe_db.py).
try:
    os.environ["DATABASE_URL"] = choose_test_database(os.environ)
except UnsafeDatabase as e:
    raise pytest.UsageError(f"Tests not started: {e}") from None
os.environ["YUMODI_ENV"] = "dev"

from fastapi.testclient import TestClient  # noqa: E402

from yumodi import main  # noqa: E402

main.LIMITS.clear()  # request limits are checked on their own in test_api.py
_n = iter(range(1, 9999))


def new_code(api, phone: str) -> dict:
    """Asks for another login code for a number as if its last one was long ago. The per-phone waits and limits are
    tested on their own (test_otp.py); other tests only need a second code."""
    from yumodi.account import clean_phone, phone_key
    from yumodi.db import OtpSend, SessionLocal
    with SessionLocal() as s:
        s.query(OtpSend).filter(OtpSend.phone == phone_key(clean_phone(phone))).delete()
        s.commit()
    return api.post("/login/code", json={"phone": phone}).json()


@pytest.fixture(scope="session")
def api():
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def user(api):
    phone = f"078{next(_n):07d}"
    code = api.post("/login/code", json={"phone": phone}).json()["test_code"]
    r = api.post("/login", json={"phone": phone, "code": code}).json()
    api_headers = {"Authorization": f"Bearer {r['token']}"}

    class U:
        me = r["me"]
        token = r["token"]

        def __getattr__(self, verb):
            return lambda url, **k: getattr(api, verb)(url, headers=api_headers, **k)
    return U()
