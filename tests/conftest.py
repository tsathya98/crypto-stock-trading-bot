"""Shared test config. Crypto tests build their own candle dicts and isolate
state with tmp_path, so no global fixtures are needed here — this file just
marks the tests directory as the pytest root (asyncio_mode is set in pyproject).
"""
