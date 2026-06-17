"""Tests for the research cache / pre-warm behavior (all agents mocked)."""

import pytest

import app.news.research as research


@pytest.fixture(autouse=True)
def clean_cache(monkeypatch):
    """Isolate the in-process research cache per test."""
    monkeypatch.setattr(research, "_cache", {})


@pytest.fixture
def mocked_agents(monkeypatch):
    """Count agent invocations; OpenAI returns a brief, Google returns headlines."""
    calls = {"news": 0, "ai": 0}

    async def fake_headlines(symbol):
        calls["news"] += 1
        return [{"id": "h1", "title": f"{symbol} story", "sentiment": 1}]

    async def fake_brief(symbol):
        calls["ai"] += 1
        return f"brief on {symbol}", [{"title": "src", "url": "https://x"}]

    monkeypatch.setattr(research, "_google_news_headlines", fake_headlines)
    monkeypatch.setattr(research, "_openai_brief", fake_brief)
    monkeypatch.setattr(research, "_client", object())  # pretend a key exists
    return calls


async def test_deep_research_is_cached(mocked_agents):
    """A second deep request within the TTL never re-hits the agents."""
    first = await research.research_symbol("INFY", deep=True)
    assert first["summary"] == "brief on INFY" and first["cached"] is False
    assert first["generated_at"]
    second = await research.research_symbol("INFY", deep=True)
    assert second["cached"] is True and second["summary"] == "brief on INFY"
    assert mocked_agents == {"news": 1, "ai": 1}


async def test_light_research_skips_openai_but_keeps_old_brief(mocked_agents):
    """deep=False never bills OpenAI; an earlier brief survives the refresh."""
    light = await research.research_symbol("TCS", deep=False)
    assert light["summary"] is None and mocked_agents["ai"] == 0
    await research.research_symbol("TCS", deep=True, refresh=True)
    again = await research.research_symbol("TCS", deep=False, refresh=True)
    assert again["summary"] == "brief on TCS"  # kept, not re-billed
    assert mocked_agents["ai"] == 1


async def test_light_cache_does_not_satisfy_deep_request(mocked_agents):
    """A headlines-only cache entry upgrades to deep on request."""
    await research.research_symbol("SBIN", deep=False)
    deep = await research.research_symbol("SBIN", deep=True)
    assert deep["summary"] == "brief on SBIN" and mocked_agents["ai"] == 1


async def test_cached_research_expires(mocked_agents, monkeypatch):
    """cached_research honours the TTL."""
    await research.research_symbol("RELIANCE", deep=False)
    assert research.cached_research("RELIANCE") is not None
    monkeypatch.setattr(research.settings, "research_cache_minutes", 0.0)
    assert research.cached_research("RELIANCE") is None


def test_prewarm_symbols_universe_plus_positions(monkeypatch):
    """The warmer covers the universe and any open paper positions."""
    import app.reco.portfolio as pf

    monkeypatch.setattr(pf, "_load", lambda: {"open": {"x": {"symbol": "ZOMATO"}},
                                              "closed": [], "rejected": []})
    symbols = research._prewarm_symbols()
    assert "RELIANCE" in symbols and "ZOMATO" in symbols
    assert len(symbols) == len(set(symbols))
