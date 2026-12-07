"""Conservative demo robot. It never submits orders to a broker."""
from __future__ import annotations
from datetime import datetime, timezone
from threading import RLock, Event, Thread
from .analysis import analyze
from .risk import DAILY_LOSS_LIMIT, MAX_OPEN_POSITIONS, REWARD_RISK, risk_check, position_size, RISK_PER_TRADE
from .models import Snapshot


class PaperRobot:
    def __init__(self, store, *, initial_equity: float = 1_000.0, max_age_seconds: int = 900):
        if initial_equity <= 0:
            raise ValueError("initial demo equity must be positive")
        self.store = store
        self.initial_equity = initial_equity
        self.max_age_seconds = max_age_seconds
        self.enabled = False
        self.emergency_stopped = False
        self._lock = RLock()
        self._stop_event = Event()
        self._worker = None

    def _portfolio(self, now):
        positions = self.store.open_positions()
        realized = self.store.realized_pnl()
        unrealized = 0.0
        open_risk = 0.0
        committed = 0.0
        marked = []
        for p in positions:
            raw = self.store.get_snapshot(p["instrument"])
            market_price = Snapshot.from_dict(raw).price if raw else p["entry"]
            signed = 1 if p["side"] == "long" else -1
            u_pnl = (market_price - p["entry"]) * p["quantity"] * signed
            risk = max(0.0, abs(p["entry"] - p["stop"]) * p["quantity"])
            notional = p["entry"] * p["quantity"]
            unrealized += u_pnl
            open_risk += risk
            committed += notional
            marked.append({"id": p["id"], "instrument": p["instrument"], "unrealized_pnl": u_pnl,
                           "risk_at_stop": risk, "committed_capital": notional, "mark_price": market_price})
        equity = self.initial_equity + realized + unrealized
        # Open P/L is included conservatively in the current day's loss guard.
        daily = self.store.daily_pnl(now.date().isoformat()) + sum(x["unrealized_pnl"] for x in marked)
        return {"initial_equity": self.initial_equity, "realized_pnl_all_time": realized,
                "unrealized_pnl": unrealized, "equity": equity, "available_capital": max(0.0, equity - committed),
                "committed_capital": committed, "open_risk_at_stop": open_risk, "daily_pnl_including_open": daily,
                "marked_positions": marked}

    def status(self):
        portfolio = self._portfolio(datetime.now(timezone.utc))
        return {"enabled": self.enabled, "emergency_stopped": self.emergency_stopped, "mode": "paper",
                "live_trading_enabled": False, "open_positions": len(self.store.open_positions()), **portfolio}

    def start(self):
        with self._lock:
            self.emergency_stopped = False
            self.enabled = True
            self._stop_event.clear()
        return self.status()

    def stop(self, emergency=False):
        with self._lock:
            self.enabled = False
            self.emergency_stopped = bool(emergency)
            self._stop_event.set()
        return self.status()

    def start_worker(self, interval_seconds=5):
        """Continuously evaluates newly submitted snapshots while enabled; no market feed is invented."""
        if interval_seconds < 1:
            raise ValueError("interval_seconds must be >= 1")
        with self._lock:
            if self._worker and self._worker.is_alive():
                return
            self._stop_event.clear()
            def run():
                while not self._stop_event.wait(interval_seconds):
                    if not self.enabled or self.emergency_stopped:
                        continue
                    for instrument in self.store.instruments():
                        try:
                            self.tick(instrument)
                        except (KeyError, ValueError):
                            continue
            self._worker = Thread(target=run, name="gt-paper-evaluator", daemon=True)
            self._worker.start()

    def tick(self, instrument: str, *, now: datetime | None = None):
        now = now or datetime.now(timezone.utc)
        with self._lock:
            raw = self.store.get_snapshot(instrument)
            if not raw:
                raise KeyError(f"No submitted market data for {instrument.upper()}")
            snapshot = Snapshot.from_dict(raw)
            result = analyze(snapshot, now=now, max_age_seconds=self.max_age_seconds)
            positions = self.store.open_positions()
            portfolio = self._portfolio(now)
            action, reason = "none", "; ".join(result["reasons"])
            if not self.enabled or self.emergency_stopped:
                action, reason = "blocked", "Robot není spuštěn nebo je nouzově zastaven."
            elif result["stale"]:
                action, reason = "blocked", "Data jsou zastaralá; robot neobchoduje."
            else:
                matching = next((p for p in positions if p["instrument"] == snapshot.instrument), None)
                state = self.store.evaluation_state(snapshot.instrument)
                observed = snapshot.observed_at.isoformat()
                if state and observed <= state["observed_at"]:
                    action, reason = "duplicate_ignored", "Tato tržní pozorování již byla vyhodnocena."
                elif matching:
                    side = matching["side"]
                    hit = (side == "long" and snapshot.price <= matching["stop"]) or (side == "short" and snapshot.price >= matching["stop"])
                    target = (side == "long" and snapshot.price >= matching["target"]) or (side == "short" and snapshot.price <= matching["target"])
                    opposing = (side == "long" and result["signal"] == "SELL") or (side == "short" and result["signal"] == "BUY")
                    momentum = result["components"]["technical_momentum"]
                    momentum_confirms = (side == "long" and momentum < 0) or (side == "short" and momentum > 0)
                    opposite_count = (state["opposite_count"] if state else 0) + 1 if opposing and momentum_confirms else 0
                    self.store.set_evaluation_state(snapshot.instrument, observed, opposite_count)
                    if hit or target or opposite_count >= 2:
                        pnl = (snapshot.price - matching["entry"]) * matching["quantity"] * (1 if side == "long" else -1)
                        closed = self.store.close_position(matching["id"], snapshot.price, pnl, now)
                        if closed:
                            action = "closed"
                            reason = "Stop Loss" if hit else "Take Profit" if target else "Potvrzený obrat: dva nové protisměrné signály s potvrzením momentem."
                            self.store.event("position_closed", f"{snapshot.instrument}: {reason}; P/L={pnl:.2f}", now)
                elif result["signal"] in {"BUY", "SELL"}:
                    self.store.set_evaluation_state(snapshot.instrument, observed, 0)
                    ok, risk_reason = risk_check(equity=portfolio["equity"], daily_realized_pnl=portfolio["daily_pnl_including_open"], open_count=len(positions))
                    proposed_side = "long" if result["signal"] == "BUY" else "short"
                    distance = snapshot.price * 0.01
                    stop = snapshot.price - distance if proposed_side == "long" else snapshot.price + distance
                    target = snapshot.price + distance * REWARD_RISK if proposed_side == "long" else snapshot.price - distance * REWARD_RISK
                    quantity = position_size(portfolio["equity"], snapshot.price, stop)
                    proposed_risk = abs(snapshot.price - stop) * quantity
                    proposed_notional = snapshot.price * quantity
                    max_open_risk = portfolio["equity"] * RISK_PER_TRADE * MAX_OPEN_POSITIONS
                    if not ok:
                        action, reason = "blocked", risk_reason
                    elif portfolio["available_capital"] < proposed_notional:
                        action, reason = "blocked", "Nedostatek volného demo kapitálu pro pozici."
                    elif portfolio["open_risk_at_stop"] + proposed_risk > max_open_risk:
                        action, reason = "blocked", "Překročen souhrnný limit rizika otevřených pozic."
                    elif quantity > 0 and self.store.open_position(snapshot.instrument, proposed_side, quantity, snapshot.price, stop, target, now):
                        action, reason = "opened", f"Demo pozice {proposed_side}; score {result['score']}/100; SL/TP dle 1:2 R:R."
                        self.store.event("position_opened", f"{snapshot.instrument}: {reason}", now)
                    else:
                        action, reason = "blocked", "Duplicitní otevřená pozice byla odmítnuta."
                else:
                    self.store.set_evaluation_state(snapshot.instrument, observed, 0)
            self.store.decision(snapshot.instrument, now, result["signal"], result["score"], reason, action)
            return {**result, "action": action, "action_reason": reason,
                    "portfolio": self._portfolio(now), "risk": {"per_trade": RISK_PER_TRADE,
                    "daily_loss_limit": DAILY_LOSS_LIMIT, "max_open_positions": MAX_OPEN_POSITIONS,
                    "reward_risk": REWARD_RISK}}
