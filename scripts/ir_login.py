"""Interactive InvestRight login: run this yourself to generate an access token.

Usage:  python scripts/ir_login.py
Prompts for your InvestRight username, password (hidden), and the OTP sent to
your registered email/mobile. Credentials are used once and never stored;
only the resulting access token is cached in data/ir_token.json.
"""

import asyncio
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config.settings import settings
from app.engine.investright import InvestRightClient, save_access_token


async def main() -> None:
    """Walk the 5-step auth flow interactively and cache the access token."""
    if not (settings.investright_api_key and settings.investright_api_secret):
        print("Set INVESTRIGHT_API_KEY and INVESTRIGHT_API_SECRET in .env first.")
        return
    client = InvestRightClient()
    try:
        token_id = await client.get_token_id()
        print("Session started.")
        username = input("InvestRight username/client id: ").strip()
        password = getpass.getpass("Password (hidden, not stored): ")
        login_resp = await client.login(token_id, username, password)
        question = login_resp.get("twofa", {}).get("questions", [{}])[0].get("question", "OTP")
        otp = input(f"{question}: ").strip()
        request_token = await client.validate_2fa(token_id, otp)
        request_token = await client.authorize(token_id, request_token)
        access_token = await client.get_access_token(request_token)
        save_access_token(access_token)
        print("\nAccess token saved to data/ir_token.json")
        print("Note: broker sessions typically expire daily - re-run this script when API calls start failing with 401.")
    finally:
        await client.close()


if __name__ == "__main__":
    asyncio.run(main())
