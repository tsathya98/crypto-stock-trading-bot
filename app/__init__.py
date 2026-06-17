"""Trading bot package.

TLS note: machines behind a TLS-intercepting proxy (common on corporate
laptops) present a self-signed root certificate that Python's bundled
certifi store rejects, breaking every httpx/yfinance call while curl and the
browser work fine. ``truststore`` switches Python to the OS trust store
(macOS Keychain / Windows cert store), which has the proxy's root. Harmless
on machines without interception.

Skipped under pytest: the injected SSLContext rejects the common
``verify_mode = CERT_NONE`` idiom while ``check_hostname`` is on, which trips
test machinery (httpx/SSL) under a TLS-proxied environment. Tests never talk to
the real proxied network, so the OS trust store isn't needed there.
"""

import sys

if "pytest" not in sys.modules:
    try:
        import truststore

        truststore.inject_into_ssl()
    except ImportError:  # optional — everything still works on a clean network
        pass
