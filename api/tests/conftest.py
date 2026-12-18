"""Shared by every test file: a fresh database, the test client, and a logged-in person."""
import os
import tempfile
from pathlib import Path

import pytest

os.environ["DATABASE_URL"] = f"sqlite:///{Path(tempfile.mkdtemp()) / 'test.db'}"
os.environ["YUMODI_ENV"] = "dev"

from fastapi.testclient import TestClient  # noqa: E402

from yumodi import main  # noqa: E402

main.LIMITS.clear()  # request limits are checked on their own in test_api.py
_n = iter(range(1, 9999))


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

        def __getattr__(self, verb):
            return lambda url, **k: getattr(api, verb)(url, headers=api_headers, **k)
    return U()
