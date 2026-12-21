"""Every text the marketplace screens pass through t() has a Kinyarwanda and a French version, and every activity in
the log can be described."""
import re

import pytest

from yumodi.activity import KINDS, describe
from yumodi.config import BASE
from yumodi.db import Event

APP = (BASE / "static" / "app.js").read_text(encoding="utf8")
MARKET = (BASE / "static" / "market.js").read_text(encoding="utf8")
KEY = re.compile(r'(?:^|[{,]\s*)(?:"((?:[^"\\]|\\.)+)"|([A-Za-z]+))\s*:')


def keys(block: str) -> set[str]:
    return {m.group(1) or m.group(2) for m in KEY.finditer(block)}


def words(lang: str) -> set[str]:
    """The base words in app.js plus the marketplace words added in market.js."""
    base = re.search(r"const WORDS = \{rw: \{(.*?)\},\nfr: \{(.*?)\}\};", APP, re.S)
    added = re.search(r"Object\.assign\(WORDS\." + lang + r", \{(.*?)\}\);", MARKET, re.S)
    return keys(base.group(1 if lang == "rw" else 2)) | keys(added.group(1))


def used() -> set[str]:
    out = set(re.findall(r'\bt\("((?:[^"\\]|\\.)+)"\)', MARKET))
    for name in ("STATUS", "PAYS", "PAID", "METHOD"):  # these labels are shown through t() too
        out |= set(re.findall(r':\s*"([^"]+)"', re.search(r"const " + name + r" = \{(.*?)\};", MARKET).group(1)))
    out |= set(re.findall(r'"(\w+)"', re.search(r"const UNITS = \[(.*?)\]", MARKET).group(1)))
    return out


@pytest.mark.parametrize("lang", ["rw", "fr"])
def test_every_marketplace_text_is_translated(lang):
    missing = used() - words(lang)
    assert not missing, f"{lang} is missing: {sorted(missing)}"


def test_every_activity_kind_can_be_described_even_without_details():
    for kind in KINDS:
        assert describe(Event(kind=kind), None)
