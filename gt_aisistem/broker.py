"""Read-only Trading 212 Invest API client; documented endpoints only."""
from __future__ import annotations
import base64
import json
import os
import urllib.error
import urllib.request


class Trading212ReadOnly:
    # Verified against https://docs.trading212.com/api/accounts,
    # /api/positions/getpositions, /api/orders and /api/historical-events/orders_1.
    PATHS = {"summary": "/api/v0/equity/account/summary", "positions": "/api/v0/equity/positions",
             "orders": "/api/v0/equity/orders", "history": "/api/v0/equity/history/orders"}

    def __init__(self, *, account: str | None = None, api_key: str | None = None,
                 api_secret: str | None = None, timeout: float = 8.0):
        account = (account or os.getenv("T212_ACCOUNT", "demo")).lower()
        if account not in {"demo", "live"}:
            raise ValueError("T212_ACCOUNT must be demo or live")
        self.account = account
        self.base_url = "https://demo.trading212.com" if account == "demo" else "https://live.trading212.com"
        self.api_key = api_key if api_key is not None else os.getenv("T212_API_KEY")
        self.api_secret = api_secret if api_secret is not None else os.getenv("T212_API_SECRET")
        self.timeout = timeout

    def status(self):
        return {"configured": bool(self.api_key and self.api_secret), "account": self.account,
                "mode": "read-only", "trading_enabled": False}

    def get(self, resource: str):
        if resource not in self.PATHS:
            raise ValueError("unsupported read-only Trading 212 resource")
        if not self.api_key or not self.api_secret:
            raise RuntimeError("Trading 212 server-side credentials are not configured")
        token = base64.b64encode(f"{self.api_key}:{self.api_secret}".encode()).decode()
        req = urllib.request.Request(self.base_url + self.PATHS[resource], headers={"Authorization": f"Basic {token}", "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                if response.status != 200:
                    raise RuntimeError(f"Trading 212 returned HTTP {response.status}")
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"Trading 212 returned HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError("Trading 212 connection failed or timed out") from None
