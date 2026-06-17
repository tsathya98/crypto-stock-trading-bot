"""Tests for app/reco/discovery.py — ranking, analyst decoration, caching."""

import pytest

import app.reco.discovery as discovery


@pytest.fixture(autouse=True)
def reset_cache():
    discovery._cache["ts"] = 0.0
    discovery._cache["items"] = []
    yield


def _closes(up: bool) -> list[float]:
    factor = 1.004 if up else 0.997
    return [100 * factor**i for i in range(300)]


async def test_discover_ranks_by_quant_score(monkeypatch):
    monkeypatch.setattr(
        discovery, "_bulk_daily_closes",
        lambda symbols: {"WINNER": _closes(up=True), "LOSER": _closes(up=False)},
    )
    monkeypatch.setattr(
        discovery, "_analyst_summary",
        lambda symbol: {"strongBuy": 10, "buy": 5, "hold": 2, "sell": 0,
                        "strongSell": 0, "total": 17, "buy_pct": 88.2},
    )
    out = await discovery.discover(limit=2)
    assert [i["symbol"] for i in out["items"]] == ["WINNER", "LOSER"]
    assert out["items"][0]["score"] > out["items"][1]["score"]
    assert out["items"][0]["analyst"]["buy_pct"] == 88.2


async def test_discover_uses_cache_until_refresh(monkeypatch):
    builds = []

    def fake_build(limit):
        builds.append(limit)
        return [{"symbol": "X", "score": 10}]

    monkeypatch.setattr(discovery, "_build", fake_build)
    await discovery.discover(limit=5)
    await discovery.discover(limit=5)          # cached — no rebuild
    assert len(builds) == 1
    await discovery.discover(limit=5, refresh=True)
    assert len(builds) == 2


async def test_discover_tolerates_missing_analyst_data(monkeypatch):
    monkeypatch.setattr(
        discovery, "_bulk_daily_closes", lambda symbols: {"SOLO": _closes(up=True)}
    )
    monkeypatch.setattr(discovery, "_analyst_summary", lambda symbol: None)
    out = await discovery.discover(limit=1, refresh=True)
    assert out["items"][0]["analyst"] is None
