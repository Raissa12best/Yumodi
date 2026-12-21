"""How a login code reaches a person. No SMS company is switched on by default, and none is paid for.

- "screen": development and demos only (config.otp_mode makes sure). Nothing is sent; the app shows the code.
- "sms": the company named in YUMODI_SMS_PROVIDER sends it. Each company is a class in COMPANIES, written from its
  own API documentation. Its account details come from its own environment variables and are never written in code.
  Every message sent costs money, paid by the Yumodi account, never by the person logging in.

Sending a code never logs anyone in: the person still has to type it, and account.login checks it.
"""
import base64
import json
import os
import urllib.parse
import urllib.request
from collections.abc import Mapping
from typing import Protocol

from .config import OTP_MODE, SMS_PROVIDER

TIMEOUT = 10  # seconds a company may take to accept a message before we give up


class SmsError(Exception):
    """The company did not accept the message (refused, timed out, not reachable)."""


class Sender(Protocol):
    name: str
    shows_code: bool  # True only for the screen sender: the code goes back in the answer instead of by SMS

    def send(self, phone: str, text: str) -> None: ...  # raises SmsError; must give up after TIMEOUT seconds


class Screen:
    """Development and demos: no message leaves the laptop and nothing is paid."""
    name, shows_code = "screen", True

    def send(self, phone: str, text: str) -> None:
        return None


class IntouchSms:
    """InTouchSMS (Kigali), from its HTTP API page (intouchsms.co.rw/http-api, read 2026-12-21): POST form fields
    recipients, message and sender to /api/sendsms/.json with HTTP Basic auth (the account's username and password);
    HTTP 200 with "success": true means accepted, 400 means refused. No sandbox is published, so every accepted
    message is a real, paid SMS. Not used unless YUMODI_OTP=sms and YUMODI_SMS_PROVIDER=intouch are set."""
    name, shows_code = "intouch", False
    URL = "https://www.intouchsms.co.rw/api/sendsms/.json"
    NEEDS = ("YUMODI_INTOUCH_USERNAME", "YUMODI_INTOUCH_PASSWORD", "YUMODI_INTOUCH_SENDER")

    def __init__(self, env: Mapping[str, str] = os.environ):
        self.user, self.password, self.sender = (env.get(k, "").strip() for k in self.NEEDS)

    def send(self, phone: str, text: str) -> None:
        body = urllib.parse.urlencode({"recipients": phone, "message": text, "sender": self.sender}).encode()
        key = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
        req = urllib.request.Request(self.URL, body, {"Authorization": "Basic " + key,
                                                      "Content-Type": "application/x-www-form-urlencoded"})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # certificates are checked (the default)
                answer = json.loads(r.read() or b"{}")
        except (OSError, ValueError) as e:  # refused (HTTP 400 is an HTTPError, an OSError), timed out, or not JSON
            raise SmsError(type(e).__name__) from None  # never the company's text: it may repeat the message
        if answer.get("success") is not True or any(d.get("status") in ("E", "U") for d in answer.get("details") or []):
            raise SmsError("refused")


def missing(cls) -> list[str]:
    """The settings a company still needs, by name (never their values)."""
    return [k for k in getattr(cls, "NEEDS", ()) if not os.environ.get(k, "").strip()]


# The companies Yumodi can use. Choosing one is the owner's decision (YUMODI_SMS_PROVIDER); none is active by default.
COMPANIES: dict[str, type] = {"intouch": IntouchSms}


def sender() -> Sender | None:
    """The sender for this server, or None when SMS is chosen but no company is set up (requests then get 503)."""
    if OTP_MODE == "screen":
        return Screen()
    cls = COMPANIES.get(SMS_PROVIDER)
    return cls() if cls and not missing(cls) else None


def status() -> dict:
    """What the admin page may show: mode, company and which settings are missing, never a key or a company's answer."""
    cls = COMPANIES.get(SMS_PROVIDER) if OTP_MODE == "sms" else None
    need = missing(cls) if cls else []
    return {"mode": OTP_MODE, "provider": SMS_PROVIDER or None, "known": OTP_MODE == "screen" or bool(cls),
            "missing": need, "connected": OTP_MODE == "screen" or bool(cls and not need),
            "real_sms": OTP_MODE == "sms", "companies": sorted(COMPANIES)}
