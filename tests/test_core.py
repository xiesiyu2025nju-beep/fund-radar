import datetime
import json
import pathlib
import sys
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import common  # noqa: E402
import configure_holdings  # noqa: E402
import estimate  # noqa: E402
import funddata  # noqa: E402
import render_html  # noqa: E402
import report  # noqa: E402
import run_daily  # noqa: E402
import news_context  # noqa: E402


def ts(day):
    return datetime.datetime.strptime(day, "%Y-%m-%d").timestamp() * 1000


class FundRadarCoreTests(unittest.TestCase):
    def test_configure_holdings_resolves_exact_name_without_guessing(self):
        funds = [
            {"code": "000001", "name": "示例成长混合A", "type": "混合型"},
            {"code": "000002", "name": "示例成长混合C", "type": "混合型"},
        ]
        self.assertEqual(configure_holdings.choose_match("示例成长混合A", funds)[0]["code"], "000001")
        self.assertEqual(len(configure_holdings.choose_match("示例成长", funds)), 2)

    def test_configure_holdings_allows_missing_proxy_for_unknown_fund(self):
        profile = configure_holdings.infer_profile("示例灵活配置混合C", "混合型-灵活")
        self.assertEqual(profile["proxy"], "")
        self.assertEqual(profile["proxy_confidence"], "none")

    def test_configure_holdings_marks_active_sector_proxy_as_approximate(self):
        profile = configure_holdings.infer_profile("示例半导体精选混合C", "混合型-偏股")
        self.assertEqual(profile["proxy"], "sh512480")
        self.assertIn("主动管理", profile["note"])

    def test_domestic_sp_dividend_name_is_not_misclassified_as_qdii(self):
        profile = configure_holdings.infer_profile("南方标普红利低波50ETF联接A", "指数型-股票")
        self.assertFalse(profile["qdii"])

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

    def test_news_source_whitelist_rejects_unknown_domain(self):
        policy = news_context.load_policy()
        self.assertIsNone(news_context.source_for_url("https://example.com/post", policy))
        source = news_context.source_for_url("https://www.cls.cn/detail/1", policy)
        self.assertEqual(source["tier"], "S1")

    def test_search_candidate_is_not_evidence(self):
        context = {"items": [{
            "id": "ev-1", "status": "candidate", "url": "https://www.cls.cn/detail/1",
            "title": "候选", "fund_codes": ["000001"]
        }]}
        errors, _ = news_context.validate_evidence(context)
        self.assertEqual(errors, [])
        self.assertFalse(context["items"][0]["recommendation_eligible"])

    def test_tier1_action_requires_corroboration(self):
        context = {"items": [{
            "id": "ev-media", "status": "verified", "url": "https://www.cls.cn/detail/1",
            "title": "已核验报道", "publisher": "财联社", "published_at": "2026-11-17",
            "retrieved_at": "2026-11-17 14:40:00", "claim": "可核验事实",
            "fund_codes": ["000001"], "corroborated_by": []
        }]}
        errors, _ = news_context.validate_evidence(context)
        self.assertEqual(errors, [])
        self.assertFalse(context["items"][0]["recommendation_eligible"])

    def test_verified_primary_source_can_render_and_support_action(self):
        context = {"items": [{
            "id": "ev-primary", "status": "verified",
            "url": "https://www.sse.com.cn/disclosure/fund/announcement/1",
            "title": "基金公告", "publisher": "上海证券交易所",
            "published_at": "2026-11-17", "retrieved_at": "2026-11-17 14:40:00",
            "claim": "基金公告披露的可核验事实", "fund_codes": ["000001"],
            "corroborated_by": []
        }]}
        errors, _ = news_context.validate_evidence(context)
        self.assertEqual(errors, [])
        self.assertTrue(context["items"][0]["display_eligible"])
        self.assertTrue(context["items"][0]["recommendation_eligible"])

    def test_invalid_second_source_cannot_unlock_media_action(self):
        context = {"items": [
            {
                "id": "ev-media", "status": "verified", "url": "https://www.cls.cn/detail/1",
                "title": "媒体报道", "publisher": "财联社", "published_at": "2026-11-17",
                "retrieved_at": "2026-11-17 14:40:00", "claim": "媒体事实",
                "fund_codes": ["000001"], "corroborated_by": ["ev-bad"]
            },
            {
                "id": "ev-bad", "status": "verified",
                "url": "https://www.yicai.com/news/1", "title": "缺字段报道",
                "publisher": "第一财经", "published_at": "2026-11-17",
                "retrieved_at": "2026-11-17 14:41:00", "claim": "",
                "fund_codes": ["000001"], "corroborated_by": []
            }
        ]}
        errors, _ = news_context.validate_evidence(context)
        self.assertTrue(errors)
        self.assertFalse(context["items"][0]["recommendation_eligible"])

    def test_unverified_news_is_not_rendered(self):
        rep = {
            "date": "2026-11-17", "generated_at": "2026-11-17 14:45", "title": "测试",
            "session_label": "", "market": [], "gaps": [], "portfolio": {},
            "rows": [{
                "holding": {"code": "000001", "name": "测试基金", "short": "测试"},
                "metrics": {"nav": 1.0, "nav_date": "2026-11-16"}, "quote": None,
                "estimate": None, "valuation": {"bucket": "中性", "score": 50, "hint": ""}
            }]
        }
        evidence = {"items": [{
            "id": "ev-1", "status": "candidate", "fund_codes": ["000001"],
            "title": "不应出现的搜索摘要", "url": "https://www.cls.cn/detail/1"
        }]}
        html = render_html.render_html(rep, evidence=evidence)
        self.assertNotIn("不应出现的搜索摘要", html)
        self.assertIn("未检索到已核验的可靠信息", html)
        self.assertIn("本次未生成短期解读", html)
        self.assertIn("本次未生成长期解读", html)
        self.assertIn("持仓提示（非投资指令）", html)

    def test_rich_context_and_watchlist_render(self):
        rep = {
            "date": "2026-11-27", "generated_at": "2026-11-27 23:14",
            "title": "测试", "session_label": "收盘后复盘", "market": [],
            "gaps": [], "portfolio": {},
            "rows": [{
                "holding": {"code": "000001", "name": "测试基金", "short": "测试", "proxy_name": "代理"},
                "metrics": {"nav": 1.0, "nav_date": "2026-11-27"},
                "quote": None, "estimate": None,
                "valuation": {"bucket": "中性", "score": 50, "hint": ""}
            }]
        }
        nar = {
            "overview": "组合概览",
            "market_story": "市场主线",
            "next_watch": "组合观察节点",
            "per_fund": {"000001": {
                "drivers": "已核验驱动",
                "logic_chain": "从事实到基金的推演",
                "watch_next": "观察20日趋势是否转正"
            }}
        }
        html = render_html.render_html(rep, nar)
        self.assertIn("收盘后复盘", html)
        self.assertIn("今日市场主线", html)
        self.assertIn("逻辑链（推演）", html)
        self.assertIn("观察清单", html)
        self.assertIn("观察20日趋势是否转正", html)

    def test_portfolio_render_is_summary_not_full_matrix(self):
        rep = {
            "portfolio": {
                "matrix": [
                    {"a": "A", "b": "B", "corr": 0.8, "n": 90},
                    {"a": "A", "b": "C", "corr": 0.2, "n": 90}
                ],
                "nav_matrix": [
                    {"a": "A", "b": "B", "corr": 0.4, "n": 90},
                    {"a": "B", "b": "C", "corr": 0.6, "n": 90}
                ],
                "weight_note": "未配置真实权重，按等权估算"
            }
        }
        html = render_html.render_portfolio(rep, {"portfolio_note": "组合共同风险摘要。"})
        self.assertIn("组合共同风险摘要", html)
        self.assertIn("代理层为A与B（0.8）", html)
        self.assertIn("实际净值层为B与C（0.6）", html)
        self.assertNotIn("A × C", html)
        self.assertNotIn("<table", html)

    def test_decision_card_is_specific_but_fields_are_optional(self):
        n = {
            "action": "暂缓新增", "action_evidence_ids": ["ev-1"],
            "decision": {
                "now": "维持已有仓位，暂缓新增",
                "reasons": ["中期趋势仍弱", "代理与实际持仓不同"],
                "improve_if": "20日趋势转正并有盈利验证",
                "avoid": "不追单日大涨"
            }
        }
        html = render_html._render_action(n, [{"id": "ev-1", "recommendation_eligible": True}])
        self.assertIn("现阶段动作：维持已有仓位，暂缓新增", html)
        self.assertIn("改善条件", html)
        self.assertIn("当前避免", html)
        self.assertNotIn("恶化条件", html)


if __name__ == "__main__":
    unittest.main()
