"""All settings in one place, read from the environment."""
import os
from datetime import timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
ENV = os.getenv("YUMODI_ENV", "dev")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE / 'yumodi.db'}")
SECRET = os.getenv("YUMODI_SECRET", "dev-only-secret-change-me-in-production")
ORIGINS = [o.strip() for o in os.getenv("YUMODI_ORIGINS", "*").split(",") if o.strip()]
DEV = ENV == "dev"

# Outside the laptop demo: a real secret (at least 32 characters, as HS256 needs) and named sites only. A "*" in any
# address ("*" alone, or a pattern like https://*.example.com) would let sites nobody named call the API with a token.
if not DEV and (SECRET.startswith("dev-only") or len(SECRET) < 32 or not ORIGINS or any("*" in o for o in ORIGINS)):
    raise RuntimeError("Set YUMODI_SECRET and YUMODI_ORIGINS before running in production: a secret of at least "
                       "32 characters, and the site addresses, without '*'.")


def demo_database(url: str) -> bool:
    """A demo database (made by yumodi.demo) has "demo" in its file name. Its phone numbers are made up but look real."""
    return "demo" in url.rsplit("/", 1)[-1].lower()


def otp_mode(env: dict, dev: bool, url: str) -> str:
    """How login codes reach people: "screen" (shown in the app, no SMS: development and demos only) or "sms" (sent
    by the SMS company named in YUMODI_SMS_PROVIDER). Wrong combinations stop the server instead of quietly changing.
    """
    mode = env.get("YUMODI_OTP", "").strip().lower() or ("screen" if dev else "sms")
    if mode not in ("screen", "sms"):
        raise RuntimeError("YUMODI_OTP must be 'screen' or 'sms'.")
    if mode == "screen" and not dev:
        raise RuntimeError("YUMODI_OTP=screen shows login codes on screen, so it only works with YUMODI_ENV=dev.")
    if demo_database(url) and mode != "screen":  # never a real SMS to a demo number, which may belong to someone
        raise RuntimeError("The demo database only works with codes on screen (YUMODI_OTP=screen, YUMODI_ENV=dev).")
    return mode


OTP_MODE = otp_mode(os.environ, DEV, DATABASE_URL)
# A demo database: everything made in it is marked Demo, and admins may move demo orders' delivery steps.
DEMO_DB = demo_database(DATABASE_URL)
SMS_PROVIDER = os.getenv("YUMODI_SMS_PROVIDER", "").strip().lower()  # its keys come from its own variables (sms.py)
# Login codes: how long one works, how soon a new one may be asked for, how many per phone, how many wrong tries.
OTP_MINUTES = 5
OTP_RESEND_SECONDS = 60
OTP_LIMITS = ((timedelta(minutes=15), 3), (timedelta(hours=24), 10))
OTP_TRIES = 5

WELCOME_CREDITS = 10
UNLOCK_COST = 5
# What a person can buy. Amounts are in RWF.
BUNDLES = {"starter": {"credits": 10, "rwf": 1000, "days": 0},
           "family": {"credits": 30, "rwf": 2500, "days": 0},
           "week": {"credits": 0, "rwf": 2500, "days": 7}}
