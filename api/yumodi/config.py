"""All settings in one place, read from the environment."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
ENV = os.getenv("YUMODI_ENV", "dev")
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE / 'yumodi.db'}")
SECRET = os.getenv("YUMODI_SECRET", "dev-only-secret-change-me-in-production")
ORIGINS = os.getenv("YUMODI_ORIGINS", "*").split(",")
DEV = ENV == "dev"

if not DEV and (SECRET.startswith("dev-only") or ORIGINS == ["*"]):
    raise RuntimeError("Set YUMODI_SECRET and YUMODI_ORIGINS before running in production.")

WELCOME_CREDITS = 10
UNLOCK_COST = 5
# What a person can buy. Amounts are in RWF.
BUNDLES = {"starter": {"credits": 10, "rwf": 1000, "days": 0},
           "family": {"credits": 30, "rwf": 2500, "days": 0},
           "week": {"credits": 0, "rwf": 2500, "days": 7}}
