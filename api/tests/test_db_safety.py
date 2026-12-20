"""The tests may only ever write to a fresh SQLite file or a PostgreSQL database named for tests (see safe_db.py)."""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from safe_db import UnsafeDatabase, choose_test_database

API = Path(__file__).resolve().parent.parent
DEMO = f"sqlite:///{API / 'yumodi.db'}"
GOOD = "postgresql+psycopg://tester:pw-not-real@127.0.0.1:5433/yumodi_test"


def test_without_a_choice_each_run_gets_a_new_empty_sqlite_file():
    a, b = choose_test_database({}), choose_test_database({"DATABASE_URL": DEMO})
    assert a.startswith("sqlite:///") and a != b and "yumodi.db" not in a + b
    assert not Path(a.removeprefix("sqlite:///")).exists()


def test_the_running_tests_use_a_temporary_database():
    from yumodi.config import DATABASE_URL
    assert DATABASE_URL != DEMO and "yumodi.db" not in DATABASE_URL


@pytest.mark.parametrize("url", [DEMO, "sqlite:///api/yumodi.db", "sqlite:///C:/temp/anything.db", "sqlite://"])
def test_sqlite_can_never_be_named_on_purpose(url):
    with pytest.raises(UnsafeDatabase, match="only for PostgreSQL"):
        choose_test_database({"YUMODI_TEST_DATABASE_URL": url})


@pytest.mark.parametrize("name", ["yumodi", "postgres", "contest", "latest", "testing", ""])
def test_postgresql_needs_a_database_named_for_tests(name):
    with pytest.raises(UnsafeDatabase, match="'test' in its name"):
        choose_test_database({"YUMODI_TEST_DATABASE_URL": f"postgresql+psycopg://u:pw-not-real@127.0.0.1:5433/{name}"})


@pytest.mark.parametrize("app", [GOOD, "postgresql://other:pw2@localhost:5433/yumodi_test",
                                 "postgresql+psycopg://tester@[::1]:5433/yumodi_test"])
def test_the_apps_own_database_is_refused_however_it_is_written(app):
    with pytest.raises(UnsafeDatabase, match="app's own DATABASE_URL"):
        choose_test_database({"YUMODI_TEST_DATABASE_URL": GOOD, "DATABASE_URL": app})


@pytest.mark.parametrize("name", ["yumodi_test", "test_yumodi", "yumodi-test-2", "test"])
def test_a_postgresql_test_database_is_accepted(name):
    url = f"postgresql+psycopg://u:pw-not-real@127.0.0.1:5433/{name}"
    assert choose_test_database({"YUMODI_TEST_DATABASE_URL": url, "DATABASE_URL": DEMO}) == url


def test_messages_never_show_the_password():
    for env in ({"YUMODI_TEST_DATABASE_URL": "postgresql://u:hunter2-secret@h/prod"},
                {"YUMODI_TEST_DATABASE_URL": "postgresql://u:hunter2-secret@h/yumodi_test",
                 "DATABASE_URL": "postgresql://u:hunter2-secret@h/yumodi_test"}):
        with pytest.raises(UnsafeDatabase) as e:
            choose_test_database(env)
        assert "hunter2" not in str(e.value)


def test_an_unsafe_choice_stops_the_whole_run_instead_of_falling_back(tmp_path):
    # A throwaway file, never the demo database itself: if the guard were broken, nothing real could be touched.
    env = {**os.environ, "YUMODI_TEST_DATABASE_URL": f"sqlite:///{tmp_path / 'not-allowed.db'}"}
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_db_safety.py::test_the_running_tests_use_a_temporary_database"],
                       cwd=API, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode != 0 and "Tests not started" in r.stdout + r.stderr and " passed" not in r.stdout
