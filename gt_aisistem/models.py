"""Validated domain models for externally sourced market data."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


def parse_time(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp must include a timezone")
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class Factor:
    name: str
    value: float
    impact: float
    observed_at: datetime
    source: str
    direct: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Factor":
        value = float(data["value"])
        impact = float(data["impact"])
        if not (-1 <= impact <= 1):
            raise ValueError("factor impact must be between -1 and 1")
        source = str(data["source"]).strip()
        if not source:
            raise ValueError("factor source is required")
        return cls(str(data["name"]), value, impact, parse_time(str(data["observed_at"])), source,
                   bool(data.get("direct", True)))


@dataclass(frozen=True)
class Snapshot:
    instrument: str
    asset_class: str
    price: float
    currency: str
    observed_at: datetime
    source: str
    bars: tuple[float, ...] = ()
    factors: tuple[Factor, ...] = ()

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Snapshot":
        instrument = str(data["instrument"]).strip().upper()
        asset_class = str(data["asset_class"]).strip().lower()
        allowed = {"equity", "commodity", "crypto", "fx", "bond"}
        if not instrument or asset_class not in allowed:
            raise ValueError("instrument is required and asset_class must be equity, commodity, crypto, fx, or bond")
        price = float(data["price"])
        if price <= 0:
            raise ValueError("price must be positive")
        source = str(data["source"]).strip()
        if not source:
            raise ValueError("source is required")
        bars = tuple(float(x) for x in data.get("bars", []))
        if any(x <= 0 for x in bars):
            raise ValueError("bar prices must be positive")
        factors = tuple(Factor.from_dict(x) for x in data.get("factors", []))
        return cls(instrument, asset_class, price, str(data.get("currency", "USD")),
                   parse_time(str(data["observed_at"])), source, bars, factors)

    def as_dict(self) -> dict[str, Any]:
        return {"instrument": self.instrument, "asset_class": self.asset_class, "price": self.price,
                "currency": self.currency, "observed_at": self.observed_at.isoformat(), "source": self.source,
                "bars": list(self.bars), "factors": [{"name": f.name, "value": f.value, "impact": f.impact,
                "observed_at": f.observed_at.isoformat(), "source": f.source, "direct": f.direct} for f in self.factors]}
