"""Debug: inspect what the InvestRight docs site serves a headless browser."""

import asyncio
from pathlib import Path

from playwright.async_api import async_playwright

OUT_DIR = Path(__file__).resolve().parents[1] / "reference" / "ir-docs"
URL = "https://developer.hdfcsec.com/ir-docs/docs/fetchltp"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


async def main() -> None:
    """Load one docs page with a realistic fingerprint and dump HTML + screenshot."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(args=["--disable-blink-features=AutomationControlled"])
        context = await browser.new_context(user_agent=UA, viewport={"width": 1400, "height": 900})
        page = await context.new_page()
        response = await page.goto(URL, wait_until="domcontentloaded", timeout=45000)
        print("HTTP status:", response.status if response else "none")
        await page.wait_for_timeout(8000)  # give the SPA time to hydrate
        html = await page.content()
        (OUT_DIR / "debug_page.html").write_text(html, encoding="utf-8")
        await page.screenshot(path=str(OUT_DIR / "debug_page.png"), full_page=True)
        text = await page.inner_text("body")
        print("Body text length:", len(text))
        print("Body text head:", text[:500])
        print("HTML length:", len(html))
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
