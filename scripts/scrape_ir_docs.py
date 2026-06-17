"""One-off: render the JS-only InvestRight docs pages and dump their text.

Usage:  python scripts/scrape_ir_docs.py
Writes one .txt per docs page into reference/ir-docs/.
"""

import asyncio
import sys
from pathlib import Path

from playwright.async_api import async_playwright

OUT_DIR = Path(__file__).resolve().parents[1] / "reference" / "ir-docs"
BASE = "https://developer.hdfcsec.com/ir-docs/docs"
PAGES = [
    "intro",
    "token_id_fe",
    "fetch_access_token_via_api/authorize",
    "fetch_access_token_via_api/2FA",
    "fetch_access_token_via_api/resend2fa",
    "fetch_access_token_via_api/validate",
    "fetch_access_token_via_api/token_id",
    "fetch_access_token_via_api/access_token",
    "security_master",
    "fetchltp",
    "place_order",
    "modify_order",
    "cancel_order",
    "order_status",
    "single_order",
    "trade_book",
    "holdings",
    "overall_position",
    "funds_and_margins",
    "user_profile",
    "error_structure",
    "response",
]


UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


async def main() -> None:
    """Render each docs page in headless Chromium and save its visible text."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(
            args=["--disable-blink-features=AutomationControlled"]
        )
        context = await browser.new_context(user_agent=UA, viewport={"width": 1400, "height": 900})
        page = await context.new_page()
        for slug in PAGES:
            url = f"{BASE}/{slug}"
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=45000)
                await page.wait_for_timeout(5000)  # let the SPA hydrate
                text = await page.inner_text("body")
                out = OUT_DIR / (slug.replace("/", "__") + ".txt")
                out.write_text(text, encoding="utf-8")
                print(f"OK   {slug}  ({len(text)} chars)")
            except Exception as exc:
                print(f"FAIL {slug}: {exc}", file=sys.stderr)
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
