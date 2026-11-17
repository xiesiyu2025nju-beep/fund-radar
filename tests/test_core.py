import datetime
import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import common  # noqa: E402
import estimate  # noqa: E402
import funddata  # noqa: E402
import render_html  # noqa: E402
import report  # noqa: E402
import run_daily  # noqa: E402


def ts(day):
    return datetime.datetime.strptime(day, "%Y-%m-%d").timestamp() * 1000


class FundRadarCoreTests(unittest.TestCase):
    def test_calendar_return_uses_last_value_on_or_before_target(self):
        series = [
            (ts("2026-01-02"), 100.0),
            (ts("2026-01-05"), 110.0),
            (ts("2026-01-12"), 121.0),
        ]
        self.assertEqual(funddata.ret_calendar(series, 7), 10.0)

    def test_calendar_return_requires_full_horizon(self):
        series = [
            (ts("2026-01-05"), 100.0),
            (ts("2026-06-01"), 120.0),
        ]
        self.assertIsNone(funddata.ret_calendar(series, 365))

    def test_row_return_requires_full_window(self):
        series = [(ts(f"2026-01-{i:02d}"), 100.0 + i) for i in range(1, 11)]
        self.assertIsNone(funddata.ret_rows(series, 20))

    def test_ytd_includes_first_trading_day(self):
        series = [
            (ts("2025-12-31"), 100.0),
            (ts("2026-01-02"), 110.0),
            (ts("2026-01-05"), 121.0),
        ]
        self.assertEqual(funddata.year_return(series, 2026), 21.0)

    def test_missing_weights_really_use_equal_weight_hhi(self):
        rows = [
            {"holding": {"short": "A", "asset_class": "x"}},
            {"holding": {"short": "B", "asset_class": "y"}},
        ]
        result = report._portfolio_block(rows, {})
        self.assertEqual(result["concentration"]["hhi"], 5000)
        self.assertIn("等权", result["weight_note"])

    def test_portfolio_includes_actual_nav_correlation(self):
        dates = [f"2026-01-{i:02d}" for i in range(1, 32)]
        a = {d: float(i) for i, d in enumerate(dates)}
        b = {d: float(i) * 2 for i, d in enumerate(dates)}
        rows = [
            {"holding": {"short": "A", "asset_class": "x"}, "_fund_ret": a},
            {"holding": {"short": "B", "asset_class": "y"}, "_fund_ret": b},
        ]
        result = report._portfolio_block(rows, {})
        self.assertEqual(result["nav_matrix"][0]["corr"], 1.0)

    def test_partial_weights_are_rejected(self):
        data = {
            "holdings": [
                {"code": "000001", "proxy": "sh510300", "weight": 0.5},
                {"code": "000002", "proxy": "sh510500"},
            ]
        }
        errors, _ = common.validate_watchlist(data)
        self.assertTrue(any("全部填写或全部不填" in e for e in errors))

    def test_invalid_weights_return_errors_instead_of_crashing(self):
        data = {"holdings": [{"code": "000001", "proxy": "sh510300", "weight": "bad"}]}
        errors, _ = common.validate_watchlist(data)
        self.assertTrue(any("不是数字" in e for e in errors))

    def test_estimate_returns_prediction_band_metadata(self):
        dates = [datetime.date(2026, 1, 1) + datetime.timedelta(days=i) for i in range(30)]
        proxy_close = []
        fund_value = []
        p, f = 100.0, 1.0
        for i, day in enumerate(dates):
            r = ((i % 5) - 2) * 0.2
            p *= 1 + r / 100
            f *= 1 + (0.1 + 0.8 * r) / 100
            proxy_close.append((day.isoformat(), p))
            fund_value.append((ts(day.isoformat()), f))
        out = estimate.estimate(fund_value, proxy_close, 1.0, window=25, min_pairs=15)
        self.assertIsNotNone(out)
        self.assertEqual(out["interval_method"], "normal_approx_80_prediction_band")
        self.assertGreaterEqual(out["high"], out["low"])
        self.assertIsNotNone(out["backtest"])
        self.assertGreater(out["backtest"]["n"], 0)

    def test_low_reliability_hides_number_and_stance(self):
        rep = {
            "date": "2026-01-01",
            "generated_at": "2026-01-01 14:45",
            "title": "测试",
            "session_label": "",
            "market": [],
            "gaps": [],
            "portfolio": {},
            "rows": [{
                "holding": {"code": "000001", "name": "测试基金", "short": "测试", "proxy_name": "代理"},
                "metrics": {"nav": 1.0, "nav_date": "2025-12-31"},
                "quote": {"pct": 1.0},
                "estimate": {"est_pct": 9.99, "low": 8.0, "high": 12.0, "beta": 0.1,
                             "corr": 0.2, "n": 60, "resid_std": 1.0, "reliability": "低"},
                "valuation": {"bucket": "中性", "score": 50, "hint": ""},
            }],
        }
        nar = {"per_fund": {"000001": {"stance": "偏积极", "stance_reason": "测试"}}}
        html = render_html.render_html(rep, nar)
        self.assertIn("不展示确定数字", html)
        self.assertNotIn("9.99%", html)
        self.assertNotIn("偏积极", html)

    def test_empty_core_data_blocks_default_send(self):
        rep = {"rows": [{"metrics": {"error": "失败"}, "quote": None}]}
        problems = run_daily.critical_data_gaps(rep)
        self.assertEqual(len(problems), 2)


if __name__ == "__main__":
    unittest.main()
