"""Run with: python -m unittest discover -s tests"""
from datetime import datetime, timedelta, timezone
import unittest
from gt_aisistem.analysis import analyze, capital_flows
from gt_aisistem.broker import Trading212ReadOnly
from gt_aisistem.models import Snapshot
from gt_aisistem.risk import position_size, risk_check
from gt_aisistem.robot import PaperRobot
from gt_aisistem.store import Store

NOW = datetime.now(timezone.utc)


def snapshot(*, age_seconds=0, signal_impact=1.0, instrument="TEST", price=100, bars=None):
    observed = NOW - timedelta(seconds=age_seconds)
    return Snapshot.from_dict({"instrument": instrument, "asset_class": "commodity", "price": price,
        "currency": "USD", "source": "unit-test fixture (not market data)", "observed_at": observed.isoformat(),
        "bars": bars if bars is not None else [95, 98, price], "factors": [{"name": "supply_balance", "value": 1,
        "impact": signal_impact, "source": "unit-test fixture", "observed_at": observed.isoformat(), "direct": True}]})


class AnalysisTests(unittest.TestCase):
    def test_analysis_is_transparent_not_probability(self):
        result = analyze(snapshot(), now=NOW)
        self.assertEqual(result["signal"], "BUY")
        self.assertGreaterEqual(result["score"], 0)
        self.assertLessEqual(result["score"], 100)
        self.assertIn("technical_momentum", result["components"])

    def test_stale_data_waits(self):
        self.assertEqual(analyze(snapshot(age_seconds=1000), now=NOW)["signal"], "WAIT")

    def test_flows_separate_direct_and_estimated(self):
        result = capital_flows([{"asset_class": "bond", "amount": 10, "source": "feed", "direct": True},
                                {"asset_class": "bond", "amount": -3, "source": "model", "direct": False}])
        self.assertEqual(result["asset_classes"]["bond"]["direct_amount"], 10)
        self.assertEqual(result["asset_classes"]["bond"]["estimated_amount"], -3)


class RiskRobotTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.robot = PaperRobot(self.store, initial_equity=1_000)

    def test_memory_database_keeps_tables_between_connections(self):
        self.store.save_snapshot(snapshot())
        self.assertIsNotNone(self.store.get_snapshot("TEST"))
        self.assertEqual(self.store.rows("positions"), [])

    def test_risk_sizing_and_limits(self):
        self.assertAlmostEqual(position_size(1_000, 100, 99), 5)
        self.assertFalse(risk_check(equity=10_000, daily_realized_pnl=-200, open_count=0)[0])
        self.assertFalse(risk_check(equity=10_000, daily_realized_pnl=0, open_count=3)[0])

    def test_cumulative_equity_and_open_pnl_are_counted(self):
        self.store.open_position("OLD", "long", 2, 100, 99, 102, NOW - timedelta(days=2))
        self.store.close_position(1, 110, 20, NOW - timedelta(days=1))
        self.store.save_snapshot(snapshot(instrument="OPEN", price=90, bars=[100, 95, 90]))
        self.store.open_position("OPEN", "long", 1, 100, 99, 102, NOW)
        self.assertEqual(self.robot.status()["realized_pnl_all_time"], 20)
        self.assertEqual(self.robot.status()["equity"], 1010)

    def test_paper_only_stale_and_duplicate_snapshot(self):
        self.store.save_snapshot(snapshot())
        self.assertEqual(self.robot.tick("TEST", now=NOW)["action"], "blocked")
        self.robot.start()
        self.assertEqual(self.robot.tick("TEST", now=NOW)["action"], "opened")
        self.assertFalse(self.robot.status()["live_trading_enabled"])
        self.assertEqual(self.robot.tick("TEST", now=NOW)["action"], "duplicate_ignored")
        self.store.save_snapshot(snapshot(age_seconds=1000, price=101))
        self.assertEqual(self.robot.tick("TEST", now=NOW)["action"], "blocked")

    def test_emergency_stop(self):
        self.robot.stop(emergency=True)
        self.assertTrue(self.robot.status()["emergency_stopped"])

    def test_read_only_trading212_endpoint_names(self):
        self.assertEqual(Trading212ReadOnly.PATHS["history"], "/api/v0/equity/history/orders")
        self.assertNotIn("POST", Trading212ReadOnly.__dict__)


if __name__ == "__main__":
    unittest.main()
