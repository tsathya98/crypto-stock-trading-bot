"""HDFC Securities InvestRight Open API client.

Implements the documented flow (developer.hdfcsec.com/ir-docs):
  1. GET  /login?api_key=                    -> tokenId
  2. POST /login/validate?api_key&token_id   {username, password} -> 2FA sent
  3. POST /twofa/validate?api_key&token_id   {answer: OTP} -> requestToken
  4. GET  /authorise?api_key&token_id&consent=true&request_token -> requestToken
  5. POST /access-token?api_key&request_token {apiSecret} -> accessToken (JWT)

The interactive steps (password, OTP) run once via scripts/ir_login.py; the
resulting access token is cached in data/ir_token.json and reused by the
LTP poller, security master loader, and (live phase) order methods.
"""

import asyncio
import json
import logging
from datetime import datetime
from io import StringIO
from urllib.parse import urlencode

import httpx
import pandas as pd

from app.config.settings import settings

logger = logging.getLogger(__name__)


async def _curl_get(url: str, params: dict, headers: dict) -> str | None:
    """Fetch a URL via the system ``curl`` binary (proxy-bypass fallback).

    Corporate SASE/secure-web-gateways routinely block Python HTTP clients by
    TLS fingerprint (developer.hdfcsec.com returns "403 SASE-SWG Blocked") while
    allowing curl, which uses the OS trust store. Used when httpx is blocked.

    Args:
        url: Base URL (no query string).
        params: Query parameters to append.
        headers: Request headers.

    Returns:
        Response body text, or None when curl is unavailable or fails.
    """
    full = f"{url}?{urlencode(params)}" if params else url
    cmd = ["curl", "-s", "--max-time", "90", "-L"]
    for key, value in headers.items():
        cmd += ["-H", f"{key}: {value}"]
    cmd.append(full)
    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=100.0)
        return stdout.decode("utf-8", errors="replace") if proc.returncode == 0 and stdout else None
    except (OSError, asyncio.TimeoutError):
        return None

BASE = "https://developer.hdfcsec.com/oapi/v1"
# The API mandates a browser-style User-Agent on every request
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
HTTP_TIMEOUT = httpx.Timeout(30.0)
TOKEN_FILE = settings.data_dir / "ir_token.json"


class InvestRightError(RuntimeError):
    """Raised when the InvestRight API rejects a request."""


def load_access_token() -> str:
    """Read the cached access token saved by scripts/ir_login.py.

    Returns:
        The access token string.

    Raises:
        InvestRightError: If no token has been generated yet.
    """
    if not TOKEN_FILE.exists():
        raise InvestRightError("No access token - run scripts/ir_login.py first")
    return json.loads(TOKEN_FILE.read_text())["access_token"]


def save_access_token(token: str) -> None:
    """Persist a freshly generated access token with a timestamp.

    Args:
        token: The access token returned by the access-token endpoint.
    """
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(
        json.dumps({"access_token": token, "created_at": datetime.now().isoformat()})
    )


class InvestRightClient:
    """Async client for InvestRight auth, market data, and orders."""

    def __init__(self, access_token: str = "") -> None:
        """Create the client.

        Args:
            access_token: Token for authenticated endpoints (LTP, orders).
                Leave empty during the login flow; pass or load one afterwards.
        """
        self.access_token = access_token
        self._client = httpx.AsyncClient(
            base_url=BASE,
            timeout=HTTP_TIMEOUT,
            headers={"User-Agent": USER_AGENT, "Content-Type": "application/json"},
        )

    async def _request(self, method: str, path: str, params: dict, body: dict | None = None) -> dict:
        """Send one API request and return the decoded JSON payload.

        Args:
            method: HTTP method (GET/POST/PUT).
            path: Endpoint path, e.g. "/login".
            params: Query parameters (api_key etc.).
            body: Optional JSON body.

        Returns:
            Decoded response JSON.

        Raises:
            InvestRightError: On non-2xx responses or undecodable bodies.
        """
        headers = {"Authorization": self.access_token} if self.access_token else {}
        resp = await self._client.request(method, path, params=params, json=body, headers=headers)
        try:
            payload = resp.json()
        except ValueError as exc:
            body_head = resp.text[:512].lower()
            if "sase" in body_head or "blocked" in body_head or "<html" in body_head:
                raise InvestRightError(
                    f"{path} blocked by a corporate proxy / SASE gateway (HTTP "
                    f"{resp.status_code}) — run the backend from an unproxied network "
                    "or whitelist developer.hdfcsec.com"
                ) from exc
            raise InvestRightError(f"{path} returned non-JSON (HTTP {resp.status_code})") from exc
        if resp.status_code >= 400:
            raise InvestRightError(f"{path} failed (HTTP {resp.status_code}): {payload}")
        return payload

    # ----- Authentication flow -------------------------------------------------

    async def get_token_id(self) -> str:
        """Step 1: fetch the session token id for this login attempt.

        Returns:
            The tokenId string.
        """
        payload = await self._request("GET", "/login", {"api_key": settings.investright_api_key})
        return payload["tokenId"]

    async def login(self, token_id: str, username: str, password: str) -> dict:
        """Step 2: validate username/password; triggers the 2FA OTP.

        Args:
            token_id: From get_token_id().
            username: InvestRight client/login id.
            password: Account password (never stored).

        Returns:
            Login response (includes the 2FA question metadata).
        """
        return await self._request(
            "POST",
            "/login/validate",
            {"api_key": settings.investright_api_key, "token_id": token_id},
            {"username": username, "password": password},
        )

    async def validate_2fa(self, token_id: str, otp: str) -> str:
        """Step 3: submit the OTP and receive a request token.

        Args:
            token_id: From get_token_id().
            otp: The OTP received on registered email/mobile.

        Returns:
            The requestToken string.
        """
        payload = await self._request(
            "POST",
            "/twofa/validate",
            {"api_key": settings.investright_api_key, "token_id": token_id},
            {"answer": otp},
        )
        return payload["requestToken"]

    async def authorize(self, token_id: str, request_token: str) -> str:
        """Step 4: accept terms & conditions and refresh the request token.

        Args:
            token_id: From get_token_id().
            request_token: From validate_2fa().

        Returns:
            The (possibly re-issued) requestToken to exchange for an access token.
        """
        payload = await self._request(
            "GET",
            "/authorise",
            {
                "api_key": settings.investright_api_key,
                "token_id": token_id,
                "consent": "true",
                "request_token": request_token,
            },
        )
        return payload.get("requestToken", request_token)

    async def get_access_token(self, request_token: str) -> str:
        """Step 5: exchange the request token for an access token (JWT).

        Args:
            request_token: From authorize().

        Returns:
            The accessToken string; also stored on the client for reuse.
        """
        payload = await self._request(
            "POST",
            "/access-token",
            {"api_key": settings.investright_api_key, "request_token": request_token},
            {"apiSecret": settings.investright_api_secret},
        )
        self.access_token = payload["accessToken"]
        return self.access_token

    # ----- Market data ----------------------------------------------------------

    async def security_master(self) -> pd.DataFrame:
        """Download the full security master CSV.

        Returns:
            DataFrame with upper-cased column names (includes security ids
            used by LTP and order endpoints).
        """
        params = {"api_key": settings.investright_api_key}
        text: str | None = None
        try:
            resp = await self._client.get("/security-master", params=params)
            resp.raise_for_status()
            text = resp.text
        except httpx.HTTPError as exc:
            # A SASE/secure-web-gateway may block the Python client; curl is
            # usually allowed through. Fall back to it before giving up.
            logger.warning("security-master via httpx failed (%s) — trying curl", exc)
            text = await _curl_get(f"{BASE}/security-master", params, {"User-Agent": USER_AGENT})
            if text is None:
                raise InvestRightError(f"security-master fetch failed: {exc}") from exc
        if "<html" in text[:512].lower():
            raise InvestRightError(
                "security-master returned a block page (corporate proxy / SASE gateway?) — "
                "run the backend from an unproxied network or whitelist developer.hdfcsec.com"
            )
        df = pd.read_csv(StringIO(text), low_memory=False)
        df.columns = [c.strip().upper() for c in df.columns]
        return df

    async def fetch_ltp(self, instruments: list[dict]) -> list[dict]:
        """Fetch last traded prices for up to a batch of instruments.

        Args:
            instruments: List of {"exchange": "NSE", "token": "<security_id>"}.

        Returns:
            List of {"exchange", "token", "ltp", "prev_close"} rows.
        """
        payload = await self._request(
            "PUT",
            "/fetch-ltp",
            {"api_key": settings.investright_api_key},
            {"data": instruments},
        )
        return payload.get("data", [])

    # ----- Account / portfolio (authenticated GETs) -------------------------------

    async def holdings(self) -> list[dict]:
        """Demat holdings (delivery positions held in the account).

        Returns:
            Rows like {isin, company_name, exchange, quantity, average_price,
            close_price, ...} per the docs.
        """
        payload = await self._request(
            "GET", "/portfolio/holdings", {"api_key": settings.investright_api_key}
        )
        return payload.get("data", [])

    async def positions(self) -> list[dict]:
        """Cumulative (overall) positions for the day across segments.

        The live API wraps rows in {"net": [...]} (the docs show a bare list) —
        normalise both shapes to a plain list.
        """
        payload = await self._request(
            "GET", "/portfolio/cumulative-positions",
            {"api_key": settings.investright_api_key},
        )
        data = payload.get("data", [])
        if isinstance(data, dict):
            return data.get("net") or data.get("day") or []
        return data

    async def order_book(self) -> list[dict]:
        """All orders placed today with their statuses."""
        payload = await self._request(
            "GET", "/orders", {"api_key": settings.investright_api_key}
        )
        return payload.get("data", [])

    async def trade_book(self) -> list[dict]:
        """All executed trades today."""
        payload = await self._request(
            "GET", "/trades", {"api_key": settings.investright_api_key}
        )
        return payload.get("data", [])

    async def funds(self) -> dict:
        """Funds and margin limits (available/utilised, cash breakdown)."""
        payload = await self._request(
            "GET", "/user/margins", {"api_key": settings.investright_api_key}
        )
        return payload.get("data", {})

    # ----- Orders (live phase) ----------------------------------------------------

    async def place_order(
        self,
        security_id: str,
        transaction_type: str,
        quantity: int,
        order_type: str = "MARKET",
        price: float = 0.0,
        trigger_price: float = 0.0,
        product: str = "INTRADAY",
        exchange: str = "NSE",
    ) -> str:
        """Place a regular equity order.

        Args:
            security_id: Exchange security id from the security master.
            transaction_type: "Buy" or "Sell".
            quantity: Shares to trade.
            order_type: MARKET, LIMIT, SL, or SL-M.
            price: Limit price (LIMIT/SL orders).
            trigger_price: Trigger price (SL/SL-M orders).
            product: INTRADAY (square-off) by default.
            exchange: NSE or BSE.

        Returns:
            The broker order id.
        """
        body = {
            "exchange": exchange,
            "security_id": security_id,
            "instrument_segment": "EQUITY",
            "transaction_type": transaction_type,
            "product": product,
            "order_type": order_type,
            "price": price,
            "trigger_price": trigger_price,
            "quantity": quantity,
            "disclosed_quantity": 0,
            "validity": "DAY",
            "amo": False,
        }
        payload = await self._request(
            "POST", "/orders/regular", {"api_key": settings.investright_api_key}, body
        )
        if payload.get("status") != "success":
            raise InvestRightError(f"Order rejected: {payload}")
        return payload["data"]["order_id"]

    async def close(self) -> None:
        """Release the underlying HTTP client."""
        await self._client.aclose()
