"""Login codes: on-screen codes for development and demos, SMS through a company for production, per-phone limits,
expiry, single use, and the lock that keeps demo numbers from ever getting a real SMS. No test sends a real SMS:
companies are replaced by fakes, and InTouchSMS's web call is replaced before it can leave the computer."""
import io
import json
import urllib.error
import urllib.request
from datetime import timedelta
from itertools import count

import pytest

from conftest import new_code
from test_market import admin_of
from yumodi import account, config, sms
from yumodi.db import Code, OtpSend, SessionLocal, now

_n = count(1)


def phone() -> str:
    return f"0723{next(_n):06d}"


def ask(api, p):
    return api.post("/login/code", json={"phone": p})


def login(api, p, code):
    return api.post("/login", json={"phone": p, "code": code})


def earlier(p, **ago):
    """Moves this number's code requests back in time, as if they were asked for earlier."""
    with SessionLocal() as s:
        for x in s.query(OtpSend).filter(OtpSend.phone == account.phone_key(account.clean_phone(p))):
            x.at -= timedelta(**ago)
        s.commit()


def asked_before(p, *minutes_ago):
    """Adds earlier code requests for this number, so the 15-minute and daily limits can be reached quickly."""
    with SessionLocal() as s:
        s.add_all([OtpSend(phone=account.phone_key(account.clean_phone(p)), mode="screen", at=now() - timedelta(minutes=m))
                   for m in minutes_ago])
        s.commit()


class Fake:
    """A stand-in SMS company: remembers what it was asked to send, or fails like a real one can."""
    name, shows_code = "fake", False

    def __init__(self, fail=None):
        self.fail, self.sent = fail, []

    def send(self, phone, text):
        if self.fail:
            raise self.fail
        self.sent.append((phone, text))


# ---- On-screen codes (development and demos) ----------------------------------------------------------------------
def test_an_on_screen_code_logs_in_once_and_says_how_long_it_works(api):
    p = phone()
    r = ask(api, p).json()
    assert (r["minutes"], r["resend_seconds"], len(r["test_code"])) == (5, 60, 6)
    assert login(api, p, r["test_code"]).status_code == 200
    assert login(api, p, r["test_code"]).status_code == 401  # used: a second login with it is refused


def test_a_wrong_code_is_refused(api):
    p = phone()
    code = ask(api, p).json()["test_code"]
    r = login(api, p, "000000" if code != "000000" else "111111")
    assert r.status_code == 401 and "not right" in r.json()["detail"]


def test_a_code_stops_working_after_five_minutes(api):
    p = phone()
    code = ask(api, p).json()["test_code"]
    with SessionLocal() as s:
        row = s.get(Code, account.clean_phone(p))
        assert timedelta(minutes=4, seconds=50) < row.expires - row.sent <= timedelta(minutes=5)
        row.expires = now() - timedelta(seconds=1)
        s.commit()
    r = login(api, p, code)
    assert r.status_code == 401 and "too old" in r.json()["detail"]


def test_five_wrong_tries_end_the_code_even_for_the_right_one(api):
    p = phone()
    code = ask(api, p).json()["test_code"]
    wrong = "000000" if code != "000000" else "111111"
    assert [login(api, p, wrong).status_code for _ in range(5)] == [401] * 5
    r = login(api, p, code)
    assert r.status_code == 401 and "Too many wrong tries" in r.json()["detail"]


def test_codes_are_kept_only_as_hashes(api):
    p = phone()
    code = ask(api, p).json()["test_code"]
    with SessionLocal() as s:
        assert code not in s.get(Code, account.clean_phone(p)).hash
        rows = s.query(OtpSend).filter(OtpSend.phone == account.phone_key(account.clean_phone(p))).all()
        assert len(rows) == 1 and account.clean_phone(p) not in rows[0].phone and len(rows[0].phone) == 64


# ---- Per-phone limits ---------------------------------------------------------------------------------------------
def test_a_new_code_waits_sixty_seconds_and_replaces_the_old_one(api):
    p = phone()
    first = ask(api, p).json()["test_code"]
    r = ask(api, p)
    assert r.status_code == 429 and "seconds before asking for a new code" in r.json()["detail"]
    earlier(p, seconds=61)
    second = ask(api, p).json()["test_code"]
    if first != second:  # one in a million, the same six digits come out twice
        assert login(api, p, first).status_code == 401
    assert login(api, p, second).status_code == 200


def test_at_most_three_codes_per_number_in_fifteen_minutes(api):
    p = phone()
    asked_before(p, 10, 5)
    assert ask(api, p).status_code == 200  # the third
    earlier(p, seconds=61)
    r = ask(api, p)
    assert r.status_code == 429 and "15 minutes" in r.json()["detail"]
    earlier(p, minutes=6)  # the two oldest are now past 15 minutes
    assert ask(api, p).status_code == 200


def test_at_most_ten_codes_per_number_a_day(api):
    p = phone()
    asked_before(p, *[60 * h for h in range(1, 10)])  # nine, an hour apart, none in the last 15 minutes
    assert ask(api, p).status_code == 200
    earlier(p, minutes=16)
    r = ask(api, p)
    assert r.status_code == 429 and "today" in r.json()["detail"]


def test_a_refused_request_does_not_count_and_other_numbers_are_free(api):
    p = phone()
    ask(api, p)
    for _ in range(3):
        assert ask(api, p).status_code == 429
    with SessionLocal() as s:
        assert s.query(OtpSend).filter(OtpSend.phone == account.phone_key(account.clean_phone(p))).count() == 1
    assert ask(api, phone()).status_code == 200  # the limit is per number, not for everyone


def test_requests_older_than_a_day_are_removed(api):
    p = phone()
    asked_before(p, 25 * 60)
    ask(api, phone())
    with SessionLocal() as s:
        assert s.query(OtpSend).filter(OtpSend.phone == account.phone_key(account.clean_phone(p))).count() == 0


# ---- SMS companies --------------------------------------------------------------------------------------------------
def test_a_code_sent_by_sms_is_never_in_the_answer_and_must_still_be_typed(api, monkeypatch):
    fake = Fake()
    monkeypatch.setattr(sms, "sender", lambda: fake)
    p = phone()
    r = ask(api, p).json()
    assert r == {"phone": account.clean_phone(p), "minutes": 5, "resend_seconds": 60, "sent": True}  # no code, no token
    (to, text), = fake.sent
    code = next(w for w in text.replace(".", " ").split() if w.isdigit() and len(w) == 6)
    assert to == account.clean_phone(p) and "5 minutes" in text
    assert login(api, p, code).status_code == 200


def test_in_production_a_failed_sms_withdraws_the_code_and_a_new_try_is_allowed_at_once(api, monkeypatch):
    monkeypatch.setattr(account, "DEV", False)
    monkeypatch.setattr(sms, "sender", lambda: Fake(fail=sms.SmsError("timeout")))
    p = phone()
    r = ask(api, p)
    assert r.status_code == 503 and "could not send" in r.json()["detail"] and "test_code" not in r.text
    with SessionLocal() as s:
        assert s.get(Code, account.clean_phone(p)) is None
        assert [x.ok for x in s.query(OtpSend).filter(OtpSend.phone == account.phone_key(account.clean_phone(p)))] == [False]
    fake = Fake()
    monkeypatch.setattr(sms, "sender", lambda: fake)
    r = ask(api, p)  # no 60-second wait after a send that failed
    assert r.status_code == 200 and "test_code" not in r.json() and len(fake.sent) == 1


def test_in_development_a_failed_sms_leaves_the_code_on_screen(api, monkeypatch):
    monkeypatch.setattr(sms, "sender", lambda: Fake(fail=sms.SmsError("timeout")))
    p = phone()
    r = ask(api, p).json()
    assert r["sms_failed"] is True and "could not be sent" in r["note"] and len(r["test_code"]) == 6
    with SessionLocal() as s:
        assert [x.ok for x in s.query(OtpSend).filter(OtpSend.phone == account.phone_key(account.clean_phone(p)))] == [False]
    assert login(api, p, r["test_code"]).status_code == 200


def test_failed_sms_still_count_towards_the_fifteen_minute_limit(api, monkeypatch):
    monkeypatch.setattr(account, "DEV", False)
    monkeypatch.setattr(sms, "sender", lambda: Fake(fail=sms.SmsError("refused")))
    p = phone()
    assert [ask(api, p).status_code for _ in range(3)] == [503, 503, 503]
    r = ask(api, p)
    assert r.status_code == 429 and "15 minutes" in r.json()["detail"]


def test_a_delivered_sms_still_starts_the_sixty_second_wait(api, monkeypatch):
    monkeypatch.setattr(account, "DEV", False)
    monkeypatch.setattr(sms, "sender", lambda: Fake())
    p = phone()
    assert ask(api, p).status_code == 200
    assert ask(api, p).status_code == 429


def test_without_an_sms_company_production_refuses_and_development_shows_the_code(api, monkeypatch):
    monkeypatch.setattr(sms, "sender", lambda: None)
    monkeypatch.setattr(account, "DEV", False)
    r = ask(api, phone())
    assert r.status_code == 503 and "not connected" in r.json()["detail"]
    monkeypatch.setattr(account, "DEV", True)
    r = ask(api, phone()).json()
    assert r["sms_failed"] is True and len(r["test_code"]) == 6


def test_the_screen_sender_never_shows_a_code_outside_development(api, monkeypatch):
    monkeypatch.setattr(account, "DEV", False)  # cannot happen (config refuses it), checked anyway
    assert "test_code" not in ask(api, phone()).json()


def test_sms_status_names_missing_settings_but_never_their_values(monkeypatch):
    monkeypatch.setattr(sms, "OTP_MODE", "sms")
    monkeypatch.setattr(sms, "SMS_PROVIDER", "intouch")
    for k in sms.IntouchSms.NEEDS:
        monkeypatch.delenv(k, raising=False)
    st = sms.status()
    assert (st["connected"], st["missing"], sms.sender()) == (False, list(sms.IntouchSms.NEEDS), None)
    monkeypatch.setenv("YUMODI_INTOUCH_USERNAME", "yumodi")
    monkeypatch.setenv("YUMODI_INTOUCH_PASSWORD", "secret-value-123")
    monkeypatch.setenv("YUMODI_INTOUCH_SENDER", "Yumodi")
    st = sms.status()
    assert st["connected"] and isinstance(sms.sender(), sms.IntouchSms) and "secret-value-123" not in json.dumps(st)
    monkeypatch.setattr(sms, "SMS_PROVIDER", "nobody")
    assert (sms.status()["known"], sms.sender()) == (False, None)


class Answer(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def intouch(monkeypatch, reply):
    """InTouchSMS with its web call replaced: records the request and gives back `reply` (bytes or an error)."""
    seen = {}

    def fake_urlopen(req, timeout):
        seen.update(url=req.full_url, headers=dict(req.header_items()), body=req.data.decode(), timeout=timeout)
        if isinstance(reply, Exception):
            raise reply
        return Answer(reply)
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    return sms.IntouchSms({"YUMODI_INTOUCH_USERNAME": "yumodi", "YUMODI_INTOUCH_PASSWORD": "pw", "YUMODI_INTOUCH_SENDER": "Yumodi"}), seen


def test_intouch_sends_the_documented_request(monkeypatch):
    ok = json.dumps({"success": True, "details": [{"status": "P"}], "summary": {"cost": 18.0}}).encode()
    company, seen = intouch(monkeypatch, ok)
    company.send("+250723000001", "Your Yumodi code is 123456.")
    assert seen["url"] == "https://www.intouchsms.co.rw/api/sendsms/.json" and seen["timeout"] == sms.TIMEOUT
    assert seen["headers"]["Authorization"] == "Basic eXVtb2RpOnB3"  # yumodi:pw
    assert "recipients=%2B250723000001" in seen["body"] and "sender=Yumodi" in seen["body"] and "message=" in seen["body"]


@pytest.mark.parametrize("reply", [
    json.dumps({"success": False}).encode(),
    json.dumps({"success": True, "details": [{"status": "E"}]}).encode(),
    b"not json",
    urllib.error.HTTPError("https://www.intouchsms.co.rw", 400, "Bad Request", {}, io.BytesIO(b"{}")),
    TimeoutError("timed out"),
    urllib.error.URLError("no network"),
])
def test_intouch_refusals_timeouts_and_garbage_are_errors(monkeypatch, reply):
    company, _ = intouch(monkeypatch, reply)
    with pytest.raises(sms.SmsError):
        company.send("+250723000001", "Your Yumodi code is 123456.")


# ---- Settings: screen codes only in development, never for the demo database by SMS ---------------------------------
DB, DEMO = "sqlite:///C:/tmp/yumodi.db", "sqlite:///C:/tmp/demo-market.db"


@pytest.mark.parametrize("env, dev, url, mode", [({}, True, DB, "screen"), ({}, False, DB, "sms"),
                                                 ({"YUMODI_OTP": "sms"}, True, DB, "sms"), ({}, True, DEMO, "screen")])
def test_code_delivery_follows_the_settings(env, dev, url, mode):
    assert config.otp_mode(env, dev, url) == mode


@pytest.mark.parametrize("env, dev, url", [({"YUMODI_OTP": "screen"}, False, DB),  # codes on screen in production
                                           ({"YUMODI_OTP": "sms"}, True, DEMO),  # a real SMS to a demo number
                                           ({}, False, DEMO),  # the demo database in production
                                           ({"YUMODI_OTP": "email"}, True, DB)])
def test_unsafe_code_settings_stop_the_server(env, dev, url):
    with pytest.raises(RuntimeError):
        config.otp_mode(env, dev, url)


# ---- Admin -----------------------------------------------------------------------------------------------------------
def test_admin_sees_how_codes_are_delivered_without_numbers_or_keys(api, user):
    boss = admin_of(api)
    assert user.get("/admin/otp").status_code == 403
    new_code(api, user.me["phone"])
    d = boss.get("/admin/otp").json()
    assert (d["mode"], d["connected"], d["real_sms"]) == ("screen", True, False) and d["sent_24h"] >= 1
    assert user.me["phone"] not in json.dumps(d) and user.me["phone"][4:] not in json.dumps(d)
