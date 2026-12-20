"""Which database the tests may write to. The tests create, change and delete accounts, so they must never reach the
demo database (api/yumodi.db) or any database the app itself uses.

- Normally: a new, empty SQLite file in a new temporary folder, every run.
- To test PostgreSQL: set YUMODI_TEST_DATABASE_URL to an empty PostgreSQL database whose name says it is for tests
  (yumodi_test). Anything else stops the run with a message; there is no quiet fallback to another database.
"""
import re
import tempfile
from pathlib import Path

from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


class UnsafeDatabase(Exception):
    pass


def choose_test_database(env: dict) -> str:
    """The database address for this test run, given the environment. Raises UnsafeDatabase when it is not safe."""
    asked = (env.get("YUMODI_TEST_DATABASE_URL") or "").strip()
    if not asked:
        return f"sqlite:///{Path(tempfile.mkdtemp(prefix='yumodi-test-')) / 'test.db'}"
    try:
        url = make_url(asked)
    except ArgumentError:
        raise UnsafeDatabase("YUMODI_TEST_DATABASE_URL is not a database address.") from None
    if not url.drivername.startswith("postgresql"):
        raise UnsafeDatabase("YUMODI_TEST_DATABASE_URL is only for PostgreSQL. Leave it unset to test on a fresh SQLite file.")
    if not re.search(r"(^|[_-])test([_-]|$)", (url.database or "").lower()):
        raise UnsafeDatabase("The PostgreSQL test database must have 'test' in its name, like yumodi_test.")
    app = (env.get("DATABASE_URL") or "").strip()
    if app and same_database(app, url):
        raise UnsafeDatabase("YUMODI_TEST_DATABASE_URL names the app's own DATABASE_URL. Use a separate, empty database.")
    return asked


def same_database(a: str, b: URL) -> bool:
    """True when two addresses reach the same database, whatever driver, password or spelling of this computer."""
    try:
        a_url = make_url(a)
    except ArgumentError:
        return False
    key = lambda u: (u.get_backend_name(), "localhost" if u.host in (None, "", "127.0.0.1", "::1") else u.host,  # noqa: E731
                     u.port or 5432, u.database)
    return key(a_url) == key(b)
