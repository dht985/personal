"""自用版竞赛雷达的规则、持久化与离线流水线测试。"""

from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

from lxml import html as lxml_html

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from personal_radar.assess import assess_competition  # noqa: E402
from personal_radar.catalog import load_catalog, opportunity_priority_hint  # noqa: E402
from personal_radar.config import load_personal_config  # noqa: E402
from personal_radar.evidence import Evidence  # noqa: E402
from personal_radar.pipeline import run_personal_pipeline  # noqa: E402
from personal_radar.search import _result_is_relevant  # noqa: E402
from personal_radar.search import select_search_targets  # noqa: E402
from personal_radar.store import PersonalStore  # noqa: E402
from personal_radar.signals import _award_ratios, evaluate_signals  # noqa: E402


class TestPersonalCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_personal_config(ROOT)
        cls.catalog = load_catalog(cls.config)
        cls.by_no = {item.no: item for item in cls.catalog.entries}

    def test_catalog_is_fixed_to_2026_entries(self):
        self.assertEqual(len(self.catalog.entries), 111)
        self.assertEqual(self.catalog.version, "2026版")

    def test_weekly_refresh_budget_covers_entire_catalog(self):
        search = self.config.settings["search"]
        self.assertGreaterEqual(search["max_competitions_per_run"], 109)
        self.assertLessEqual(search["refresh_days"], 7)
        script = (ROOT / "scripts" / "run_personal_weekly.ps1").read_text(
            encoding="utf-8"
        )
        self.assertIn("personal_radar run --force --limit 120", script)

    def test_planned_competitions_are_excluded(self):
        planned = {item.name for item in self.catalog.entries if item.planned}
        self.assertEqual(
            planned,
            {"全国大学生数学竞赛", "全国大学生数学建模竞赛"},
        )
        for item in self.catalog.entries:
            if item.planned:
                self.assertFalse(item.high_quality_candidate)
                self.assertFalse(item.opportunity_candidate)

    def test_high_quality_requires_class_one_or_two_and_cs_relevance(self):
        icpc = self.by_no[12]
        self.assertTrue(icpc.high_quality_candidate)
        self.assertEqual(icpc.category, "二类")
        self.assertEqual(icpc.cs_fit, "核心")

        class_three_software = self.by_no[45]
        self.assertFalse(class_three_software.high_quality_candidate)
        self.assertTrue(class_three_software.opportunity_candidate)

        new_humanities = self.by_no[5]
        self.assertEqual(new_humanities.cs_fit, "弱")
        self.assertFalse(new_humanities.high_quality_candidate)
        # 与计算机弱相关不影响它留在机会榜调查池中。
        self.assertTrue(new_humanities.opportunity_candidate)

    def test_opportunity_pool_does_not_require_cs_relevance(self):
        chemistry = self.by_no[10]
        self.assertNotEqual(chemistry.cs_fit, "核心")
        self.assertTrue(chemistry.opportunity_candidate)

    def test_opportunity_rotation_does_not_put_all_class_two_behind_class_four(self):
        hints = {
            self.by_no[5].name: opportunity_priority_hint(
                self.by_no[5].name, self.config.rules
            ),
            self.by_no[4].name: opportunity_priority_hint(
                self.by_no[4].name, self.config.rules
            ),
            self.by_no[79].name: opportunity_priority_hint(
                self.by_no[79].name, self.config.rules
            ),
        }
        self.assertTrue(all(value > 0 for value in hints.values()), hints)
        self.assertGreater(hints["全国大学生职业规划大赛"], 0)
        self.assertGreater(hints["大学生新文科实践创新大赛"], 0)
        self.assertGreater(hints["两岸新锐设计竞赛·华灿奖"], 0)

    def test_user_curated_opportunities_are_marked_and_searched_first(self):
        curated = {item.name for item in self.catalog.entries if item.curated_opportunity}
        self.assertEqual(
            curated,
            {
                "大学生新文科实践创新大赛",
                "全国大学生职业规划大赛",
                "两岸新锐设计竞赛·华灿奖",
            },
        )
        with tempfile.TemporaryDirectory() as temp:
            store = PersonalStore(Path(temp) / "radar.db")
            try:
                store.sync_catalog(self.catalog.entries)
                targets = select_search_targets(
                    self.config,
                    store,
                    self.catalog.entries,
                    limit=16,
                )
                names = {item.name for item in targets}
                self.assertTrue(curated <= names)
                all_targets = select_search_targets(
                    self.config,
                    store,
                    self.catalog.entries,
                    limit=120,
                    force=True,
                )
                self.assertEqual(len(all_targets), 109)
                self.assertTrue(all(not item.planned for item in all_targets))
            finally:
                store.close()


class TestPersonalSignals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rules = load_personal_config(ROOT).rules

    def evidence(self, text: str, *, source_type="ynu_official", url="https://jwc.ynu.edu.cn/a"):
        return Evidence(
            competition_no=1,
            kind="notice",
            title="赛事通知",
            url=url,
            snippet=text,
            source_type=source_type,
            fetched_at="2026-12-15T10:00:00+08:00",
            strength=3,
        )

    def test_award_ratio_uses_explicit_total_instead_of_summing_all_numbers(self):
        text = (
            "大学组、高中组、小星星组分别按照约10%、20%、30%的比例，"
            "（共约60%）依次评出总决赛金银铜奖"
        )
        ratios = _award_ratios(text)
        self.assertEqual(ratios[0][0], 60.0)

    def test_level_ratios_can_be_summed_when_no_explicit_total(self):
        ratios = _award_ratios("设一等奖5%、二等奖15%、三等奖25%，颁发证书")
        self.assertEqual(ratios[0][0], 45.0)

    def test_missing_evidence_never_becomes_easy_award(self):
        result = evaluate_signals([], self.rules)
        self.assertEqual(result.opportunity_score, 0)
        self.assertFalse(result.award_ease_verified)
        self.assertFalse(result.opportunity_recommended)

    def test_online_registration_alone_is_not_enough_for_water_list(self):
        evidence = self.evidence(
            "面向本科生，在线提交作品。获奖比例为60%。"
        )
        result = evaluate_signals([evidence], self.rules)
        self.assertGreaterEqual(result.award_points, 15)
        self.assertLess(result.effort_points, 15)
        self.assertFalse(result.opportunity_recommended)

    def test_individual_online_competition_can_supply_low_effort_evidence(self):
        evidence = self.evidence(
            "面向全日制在校本科生，个人赛在线报名，获奖比例为30%。"
        )
        result = evaluate_signals([evidence], self.rules)
        self.assertGreaterEqual(result.effort_points, 15)
        self.assertTrue(result.opportunity_recommended)

    def test_free_online_large_awards_can_be_recommended(self):
        evidence = self.evidence(
            "面向全日制在校本科生，个人赛，线上提交，不收取报名费。"
            "赛事设一、二、三等奖共60名，获奖比例为50%。"
        )
        result = evaluate_signals([evidence], self.rules)
        self.assertTrue(result.opportunity_recommended)
        self.assertGreaterEqual(result.effort_points, 15)
        self.assertGreaterEqual(result.award_points, 15)

    def test_community_water_review_can_supply_low_effort_evidence(self):
        official = self.evidence("面向在校本科生，线上提交，获奖比例为40%。")
        community = self.evidence(
            "这个比赛比较水，准备很轻松，适合保底。",
            source_type="community",
            url="https://www.zhihu.com/question/1",
        )
        result = evaluate_signals([official, community], self.rules)
        self.assertTrue(result.opportunity_recommended)
        self.assertTrue(
            any(signal.kind == "community_easy_award" for signal in result.signals)
        )

    def test_explicit_ineligibility_blocks_recommendation(self):
        evidence = self.evidence(
            "仅限研究生，不接受本科生；免费、线上、获奖比例为60%。"
        )
        result = evaluate_signals([evidence], self.rules)
        self.assertTrue(result.explicit_ineligible)
        self.assertFalse(result.opportunity_recommended)

    def test_other_university_internal_rules_do_not_score_as_ynu_evidence(self):
        evidence = self.evidence(
            "面向本校所有本科生，个人赛、线上、免费，获奖比例为60%。",
            source_type="other_university",
            url="https://jwc.other.edu.cn/a",
        )
        result = evaluate_signals([evidence], self.rules)
        self.assertEqual(result.opportunity_score, 0)
        self.assertFalse(result.opportunity_recommended)

    def test_award_ease_score_is_clamped_to_zero(self):
        evidence = self.evidence(
            "必须开发完整系统并现场答辩，不接受本科生，获奖比例为5%。"
        )
        result = evaluate_signals([evidence], self.rules)
        self.assertGreaterEqual(result.award_ease_score, 0)
        self.assertLessEqual(result.award_ease_score, 100)


class TestPersonalAssessment(unittest.TestCase):
    def test_high_quality_record_contains_explainable_dimensions(self):
        config = load_personal_config(ROOT)
        catalog = load_catalog(config)
        icpc = next(item for item in catalog.entries if item.no == 12)
        result = assess_competition(icpc, [], config.rules)
        self.assertEqual(result["catalog_no"], 12)
        self.assertEqual(result["category"], "二类")
        self.assertEqual(result["cs_fit"], "核心")
        self.assertEqual(result["high_quality_status"], "待核实获奖难度")
        self.assertGreaterEqual(result["high_quality_score"], 50)
        self.assertIn("未找到可复核", " ".join(result["risks"]))

    def test_user_curated_opportunity_is_recommended_without_fabricating_score(self):
        config = load_personal_config(ROOT)
        catalog = load_catalog(config)
        item = next(entry for entry in catalog.entries if entry.no == 5)
        result = assess_competition(item, [], config.rules)
        self.assertTrue(result["opportunity_recommended"])
        self.assertEqual(result["opportunity_status"], "人工确认机会候选")
        self.assertEqual(result["opportunity_score"], 0)
        self.assertIn("本人已确认值得尝试", result["tags"])
        self.assertIn("本人已明确确认", " ".join(result["reasons"]))
        self.assertIn("仍待补充", " ".join(result["risks"]))

    def test_search_result_title_must_match_the_catalog_competition(self):
        self.assertTrue(
            _result_is_relevant(
                "ACM-ICPC国际大学生程序设计竞赛",
                "关于举办2026年ACM-ICPC国际大学生程序设计竞赛校赛的通知",
            )
        )
        self.assertFalse(
            _result_is_relevant(
                "ACM-ICPC国际大学生程序设计竞赛",
                "关于举办2026年大学生程序设计竞赛的通知",
            )
        )


class TestPersonalPipeline(unittest.TestCase):
    def test_offline_pipeline_stays_inside_catalog_and_writes_reports(self):
        config = load_personal_config(ROOT)
        config = copy.deepcopy(config)
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            paths = config.settings["paths"]
            paths["data"] = str(temp_path / "data")
            paths["raw"] = str(temp_path / "data" / "raw")
            paths["db"] = str(temp_path / "data" / "radar.db")
            paths["output"] = str(temp_path / "out")
            paths["latest_json"] = str(temp_path / "out" / "latest.json")
            paths["digest"] = str(temp_path / "out" / "digest.md")
            paths["dashboard"] = str(temp_path / "out" / "dashboard.html")

            payload = run_personal_pipeline(
                config,
                offline=True,
                no_search=False,
            )
            self.assertEqual(payload["stats"]["catalog_total"], 111)
            self.assertTrue(all(1 <= row["catalog_no"] <= 111 for row in payload["all"]))
            self.assertEqual(
                len({row["catalog_no"] for row in payload["all"]}),
                111,
            )
            self.assertTrue(Path(paths["digest"]).exists())
            self.assertTrue(Path(paths["dashboard"]).exists())
            self.assertTrue(Path(paths["latest_json"]).exists())
            dashboard = lxml_html.fromstring(
                Path(paths["dashboard"]).read_text(encoding="utf-8")
            )
            self.assertEqual(len(dashboard.xpath("//tbody/tr")), 111)
            self.assertFalse(
                {row["catalog_no"] for row in payload["high_quality"]}
                & {row["catalog_no"] for row in payload["opportunities"]}
            )

    def test_scope_declares_no_catalog_external_discovery_or_szcp_check(self):
        config = load_personal_config(ROOT)
        config = copy.deepcopy(config)
        with tempfile.TemporaryDirectory() as temp:
            temp_path = Path(temp)
            paths = config.settings["paths"]
            paths["data"] = str(temp_path / "data")
            paths["raw"] = str(temp_path / "data" / "raw")
            paths["db"] = str(temp_path / "data" / "radar.db")
            paths["output"] = str(temp_path / "out")
            paths["latest_json"] = str(temp_path / "out" / "latest.json")
            paths["digest"] = str(temp_path / "out" / "digest.md")
            paths["dashboard"] = str(temp_path / "out" / "dashboard.html")
            payload = run_personal_pipeline(
                config,
                offline=True,
                no_search=True,
            )
            self.assertTrue(payload["scope"]["catalog_only"])
            self.assertFalse(payload["scope"]["checks_comprehensive_score"])


if __name__ == "__main__":
    unittest.main()

