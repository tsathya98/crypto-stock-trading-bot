"""Trading bot package.

TLS note: machines behind a TLS-intercepting proxy (common on corporate
laptops) present a self-signed root certificate that Python's bundled
certifi store rejects, breaking every httpx/yfinance call while curl and the
browser work fine. ``truststore`` switches Python to the OS trust store
(macOS Keychain / Windows cert store), which has the proxy's root. Harmless
on machines without interception.
"""

try:
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # optional — everything still works on a clean network
    pass
