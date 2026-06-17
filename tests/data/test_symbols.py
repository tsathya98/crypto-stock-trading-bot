"""Tests for app/data/symbols.py."""

from app.config.instruments import INSTRUMENTS
from app.data.symbols import NSE_SYMBOLS, search_symbols


def test_universe_is_searchable():
    """Every trading-universe symbol appears in the searchable list."""
    listed = {s for s, _ in NSE_SYMBOLS}
    assert set(INSTRUMENTS) <= listed


def test_symbol_prefix_ranks_first():
    """'rel' surfaces RELIANCE at the top (symbol prefix beats name match)."""
    out = search_symbols("rel")
    assert out[0] == {"symbol": "RELIANCE", "name": "Reliance Industries"}


def test_name_search_matches():
    """Company-name fragments match too."""
    out = search_symbols("apollo")
    assert out[0]["symbol"] == "APOLLOHOSP"


def test_limit_and_empty_query():
    """The limit caps results; a blank query returns nothing."""
    assert len(search_symbols("a", limit=3)) == 3
    assert search_symbols("  ") == []
    assert search_symbols("zzzzz") == []
