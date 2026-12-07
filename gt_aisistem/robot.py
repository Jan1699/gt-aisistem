"""Conservative demo robot. It never submits orders to a broker."""
from __future__ import annotations
from datetime import datetime, timezone
from .analysis import analyze
from .risk import DAILY_LOSS_LIMIT, MAX_OPEN_POSITIONS, REWARD_RISK, risk_check, position_size
from .models import Snapshot


class PaperRobot:
    def __init__(self, store, *, initial_equity: float = 100_000.0, max_age_seconds: int = 900):
        if initial_equity <= 0:
            raise ValueError("initial demo equity must be positive")
        self.store = store
        self.initial_equity = initial_equity
        self.max_age_seconds = max_age_seconds
        self.enabled = False
        self.emergency_stopped = False

    def status(self):
        return {"enabled": self.enabled, "emergency_stopped": self.emergency_stopped,
                "mode": "paper", "live_trading_enabled": False, "open_positions": len(self.store.open_positions()),
                "initial_demo_equity": self.initial_equity}

    def start(self):
        self.emergency_stopped = False
        self.enabled = True
        return self.status()

    def stop(self, emergency=False):
        self.enabled = False
        self.emergency_stopped = bool(emergency)
        return self.status()

    def tick(self, instrument: str, *, now: datetime | None = None):
        now = now or datetime.now(timezone.utc)
        raw = self.store.get_snapshot(instrument)
        if not raw:
            raise KeyError(f"No submitted market data for {instrument.upper()}")
        snapshot = Snapshot.from_dict(raw)
        result = analyze(snapshot, now=now, max_age_seconds=self.max_age_seconds)
        positions = self.store.open_positions()
        day_pnl = self.store.daily_pnl(now.date().isoformat())
        current_equity = self.initial_equity + day_pnl
        action, reason = "none", "; ".join(result["reasons"])
        if not self.enabled or self.emergency_stopped:
            action, reason = "blocked", "Robot není spuštěn nebo je nouzově zastaven."
        elif result["stale"]:
            action, reason = "blocked", "Data jsou zastaralá; robot neobchoduje."
        else:
            matching = next((p for p in positions if p["instrument"] == snapshot.instrument), None)
            if matching:
                side = matching["side"]
                hit = (side == "long" and snapshot.price <= matching["stop"]) or (side == "short" and snapshot.price >= matching["stop"])
                target = (side == "long" and snapshot.price >= matching["target"]) or (side == "short" and snapshot.price <= matching["target"])
                reversal = (side == "long" and result["signal"] == "SELL") or (side == "short" and result["signal"] == "BUY")
                if hit or target or reversal:
                    pnl = (snapshot.price - matching["entry"]) * matching["quantity"] * (1 if side == "long" else -1)
                    self.store.close_position(matching["id"], snapshot.price, pnl, now)
                    action = "closed"
                    reason = "Stop Loss" if hit else "Take Profit" if target else "Potvrzený opačný analytický signál."
                    self.store.event("position_closed", f"{snapshot.instrument}: {reason}; P/L={pnl:.2f}", now)
            elif result["signal"] in {"BUY", "SELL"}:
                ok, risk_reason = risk_check(equity=current_equity, daily_realized_pnl=day_pnl, open_count=len(positions))
                if not ok:
                    action, reason = "blocked", risk_reason
                    self.store.event("risk_limit", risk_reason, now)
                else:
                    side = "long" if result["signal"] == "BUY" else "short"
                    # 1% price distance is the explicit demo SL convention; reward:risk is exactly 2:1.
                    distance = snapshot.price * 0.01
                    stop = snapshot.price - distance if side == "long" else snapshot.price + distance
                    target = snapshot.price + distance * REWARD_RISK if side == "long" else snapshot.price - distance * REWARD_RISK
                    quantity = position_size(current_equity, snapshot.price, stop)
                    if quantity > 0:
                        self.store.open_position(snapshot.instrument, side, quantity, snapshot.price, stop, target, now)
                        action, reason = "opened", f"Demo pozice {side}; score {result['score']}/100; SL/TP dle 1:2 R:R."
                        self.store.event("position_opened", f"{snapshot.instrument}: {reason}", now)
        self.store.decision(snapshot.instrument, now, result["signal"], result["score"], reason, action)
        return {**result, "action": action, "action_reason": reason, "risk": {"per_trade": 0.005,
                "daily_loss_limit": DAILY_LOSS_LIMIT, "max_open_positions": MAX_OPEN_POSITIONS,
                "reward_risk": REWARD_RISK}}
