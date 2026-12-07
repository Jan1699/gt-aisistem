"""Transparent deterministic analysis; never fabricates market observations."""
from __future__ import annotations

from datetime import datetime, timezone
from .models import Snapshot


def analyze(snapshot: Snapshot, *, now: datetime | None = None, max_age_seconds: int = 900) -> dict:
    now = now or datetime.now(timezone.utc)
    age = (now - snapshot.observed_at).total_seconds()
    stale = age < 0 or age > max_age_seconds
    valid_factors = [f for f in snapshot.factors if 0 <= (now - f.observed_at).total_seconds() <= max_age_seconds * 24]
    fundamental = (sum(f.impact for f in valid_factors) / len(valid_factors)) if valid_factors else 0.0
    # Simple momentum from explicitly supplied, chronologically ordered closes.
    prices = list(snapshot.bars)
    if not prices or prices[-1] != snapshot.price:
        prices.append(snapshot.price)
    technical = 0.0
    if len(prices) >= 2:
        technical = max(-1.0, min(1.0, (prices[-1] / prices[0] - 1) * 10))
    components = {"fundamental": round(fundamental, 4), "technical_momentum": round(technical, 4)}
    # Equal contribution: normalized score is a transparent conviction index, not a profit probability.
    score = round(max(0, min(100, 50 + 25 * (fundamental + technical))), 1)
    signal = "WAIT" if stale or (not valid_factors and len(prices) < 2) else ("BUY" if score >= 60 else "SELL" if score <= 40 else "WAIT")
    reasons = [f"Fundamentální komponenta: {fundamental:+.2f} z {len(valid_factors)} platných faktorů.",
               f"Technické momentum: {technical:+.2f} z dodaných závěrečných cen."]
    if stale:
        reasons.append("Cena je zastaralá nebo má čas v budoucnosti; obchodování blokováno.")
    if not valid_factors:
        reasons.append("Fundamentální faktory nejsou k dispozici; žádná data nebyla doplněna odhadem.")
    return {"instrument": snapshot.instrument, "score": score, "signal": signal, "stale": stale,
            "age_seconds": round(age, 1), "components": components, "reasons": reasons,
            "factor_provenance": [{"name": f.name, "value": f.value, "source": f.source,
                                   "direct": f.direct, "impact": f.impact} for f in valid_factors]}


def capital_flows(rows: list[dict]) -> dict:
    """Aggregate submitted flows by asset class, preserving measured vs estimated totals."""
    totals: dict[str, dict[str, float | int]] = {}
    for row in rows:
        asset = str(row["asset_class"]).lower()
        amount = float(row["amount"])
        if not row.get("source"):
            raise ValueError("capital flow source is required")
        bucket = totals.setdefault(asset, {"direct_amount": 0.0, "estimated_amount": 0.0,
                                           "direct_records": 0, "estimated_records": 0})
        key = "direct" if bool(row.get("direct", False)) else "estimated"
        bucket[f"{key}_amount"] += amount
        bucket[f"{key}_records"] += 1
    return {"asset_classes": totals, "note": "Toky jsou pouze dodaná pozorování; odhady nejsou vydávány za přímé toky."}
