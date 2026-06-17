"""Tests for app/engine/investright.py."""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

import app.engine.investright as ir
from app.config.settings import settings
from app.engine.investright import (
    InvestRightClient,
    InvestRightError,
    load_access_token,
    save_access_token,
)


@pytest.fixture
def creds(monkeypatch):
    """Set fake InvestRight credentials on settings."""
    monkeypatch.setattr(settings, "investright_api_key", "key")
    monkeypatch.setattr(settings, "investright_api_secret", "secret")


def _response(payload, status_code=200):
    """Build a mock httpx response."""
    resp = MagicMock(status_code=status_code)
    resp.json.return_value = payload
    resp.raise_for_status.return_value = None
    return resp


async def test_full_auth_flow(creds):
    """The five-step flow chains token id -> login -> 2FA -> authorize -> access token."""
    client = InvestRightClient()
    client._client.request = AsyncMock(
        side_effect=[
            _response({"tokenId": "tid-1"}),
            _response({"twoFAEnabled": True, "twofa": {"questions": [{"question": "OTP?"}]}}),
            _response({"requestToken": "req-1", "authorised": False}),
            _response({"requestToken": "req-2"}),
            _response({"accessToken": "jwt-token"}),
        ]
    )
    token_id = await client.get_token_id()
    await client.login(token_id, "user", "pass")
    request_token = await client.validate_2fa(token_id, "123456")
    request_token = await client.authorize(token_id, request_token)
    access = await client.get_access_token(request_token)
    assert (token_id, request_token, access) == ("tid-1", "req-2", "jwt-token")
    assert client.access_token == "jwt-token"
    # The authorize call must carry consent=true
    authorize_call = client._client.request.call_args_list[3]
    assert authorize_call.kwargs["params"]["consent"] == "true"
    await client.close()


async def test_error_responses_raise(creds):
    """HTTP errors and non-JSON bodies raise InvestRightError."""
    client = InvestRightClient()
    client._client.request = AsyncMock(
        return_value=_response({"message": "invalid api key"}, status_code=401)
    )
    with pytest.raises(InvestRightError, match="HTTP 401"):
        await client.get_token_id()

    bad = MagicMock(status_code=200)
    bad.json.side_effect = ValueError("not json")
    client._client.request = AsyncMock(return_value=bad)
    with pytest.raises(InvestRightError, match="non-JSON"):
        await client.get_token_id()
    await client.close()


async def test_fetch_ltp_sends_auth_header(creds):
    """LTP requests carry the access token and unwrap the data list."""
    client = InvestRightClient(access_token="jwt")
    client._client.request = AsyncMock(
        return_value=_response({"data": [{"exchange": "NSE", "token": 2885, "ltp": 1500.5}]})
    )
    rows = await client.fetch_ltp([{"exchange": "NSE", "token": "2885"}])
    assert rows[0]["ltp"] == 1500.5
    assert client._client.request.call_args.kwargs["headers"] == {"Authorization": "jwt"}
    await client.close()


async def test_security_master_parses_csv(creds):
    """The master CSV parses into a DataFrame with upper-cased columns."""
    client = InvestRightClient(access_token="jwt")
    resp = MagicMock(status_code=200, text="symbol,security_id\nRELIANCE,2885\n")
    resp.raise_for_status.return_value = None
    client._client.get = AsyncMock(return_value=resp)
    df = await client.security_master()
    assert list(df.columns) == ["SYMBOL", "SECURITY_ID"]
    assert df.iloc[0]["SECURITY_ID"] == 2885
    await client.close()


async def test_place_order_success_and_rejection(creds):
    """Orders return the broker id on success and raise on rejection."""
    client = InvestRightClient(access_token="jwt")
    client._client.request = AsyncMock(
        return_value=_response({"status": "success", "data": {"order_id": "240625000123"}})
    )
    order_id = await client.place_order("RELIANCEEQNR", "Buy", 10)
    assert order_id == "240625000123"
    body = client._client.request.call_args.kwargs["json"]
    assert body["product"] == "INTRADAY"
    assert body["instrument_segment"] == "EQUITY"

    client._client.request = AsyncMock(return_value=_response({"status": "error"}))
    with pytest.raises(InvestRightError, match="rejected"):
        await client.place_order("RELIANCEEQNR", "Sell", 10)
    await client.close()


def test_token_cache_roundtrip(tmp_path, monkeypatch):
    """Saved tokens load back; a missing cache raises a clear error."""
    monkeypatch.setattr(ir, "TOKEN_FILE", tmp_path / "ir_token.json")
    with pytest.raises(InvestRightError, match="ir_login"):
        load_access_token()
    save_access_token("jwt-abc")
    assert load_access_token() == "jwt-abc"
    assert "created_at" in json.loads((tmp_path / "ir_token.json").read_text())


async def test_positions_normalises_net_dict(monkeypatch):
    """Live API wraps cumulative positions in {'net': [...]} — docs show a list."""
    from app.engine.investright import InvestRightClient

    client = InvestRightClient(access_token="tok")

    async def fake_request(method, path, params, body=None):
        return {"data": {"net": [{"security_id": "X", "net_quantity": 1}]}}

    monkeypatch.setattr(client, "_request", fake_request)
    rows = await client.positions()
    assert rows == [{"security_id": "X", "net_quantity": 1}]

    async def fake_request_list(method, path, params, body=None):
        return {"data": [{"security_id": "Y"}]}

    monkeypatch.setattr(client, "_request", fake_request_list)
    assert await client.positions() == [{"security_id": "Y"}]
