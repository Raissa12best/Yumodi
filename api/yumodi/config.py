"""All settings in one place, read from the environment."""
import os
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

WELCOME_CREDITS = 10
UNLOCK_COST = 5
# What a person can buy. Amounts are in RWF.
BUNDLES = {"starter": {"credits": 10, "rwf": 1000, "days": 0},
           "family": {"credits": 30, "rwf": 2500, "days": 0},
           "week": {"credits": 0, "rwf": 2500, "days": 7}}
