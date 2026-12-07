"""Position sizing and hard demo-account risk limits."""
from __future__ import annotations

RISK_PER_TRADE = 0.005
DAILY_LOSS_LIMIT = 0.02
MAX_OPEN_POSITIONS = 3
REWARD_RISK = 2.0


def position_size(equity: float, entry: float, stop: float) -> float:
    if equity <= 0 or entry <= 0 or stop <= 0 or entry == stop:
        return 0.0
    return equity * RISK_PER_TRADE / abs(entry - stop)


def risk_check(*, equity: float, daily_realized_pnl: float, open_count: int) -> tuple[bool, str]:
    if equity <= 0:
        return False, "Neplatná hodnota demo kapitálu."
    if daily_realized_pnl <= -equity * DAILY_LOSS_LIMIT:
        return False, "Byl dosažen denní limit ztráty 2 %."
    if open_count >= MAX_OPEN_POSITIONS:
        return False, "Dosažen limit tří otevřených pozic."
    return True, "Rizikové limity splněny."
