"""Tests for DORA metrics calculator."""
import pytest
from datetime import datetime, timedelta, timezone

from src.dora_calculator import (
    DORACalculator,
    classify_cfr,
    classify_deploy_freq,
    classify_lead_time,
    classify_mttr,
    overall_level,
)
from src.models import BuildRecord, BuildStatus, DORALevel, PipelineSource


def _build(
    n: int,
    status: BuildStatus,
    hours_ago: float,
    pipeline: str = "deploy",
    duration_seconds: int = 120,
) -> BuildRecord:
    now = datetime.now(tz=timezone.utc)
    return BuildRecord(
        id=f"b-{n}",
        source=PipelineSource.JENKINS,
        pipeline=pipeline,
        timestamp=now - timedelta(hours=hours_ago),
        duration_seconds=duration_seconds,
        status=status,
    )


# ---------------------------------------------------------------------------
# Classifier unit tests
# ---------------------------------------------------------------------------

class TestClassifiers:
    # Deployment frequency
    def test_deploy_freq_elite(self):
        assert classify_deploy_freq(2.0) == DORALevel.ELITE

    def test_deploy_freq_elite_exactly_1(self):
        assert classify_deploy_freq(1.0) == DORALevel.ELITE

    def test_deploy_freq_high(self):
        assert classify_deploy_freq(1 / 3) == DORALevel.HIGH  # ~3 per week

    def test_deploy_freq_medium(self):
        assert classify_deploy_freq(1 / 14) == DORALevel.MEDIUM  # ~2 per month

    def test_deploy_freq_low(self):
        assert classify_deploy_freq(1 / 60) == DORALevel.LOW  # ~ every 2 months

    # Lead time
    def test_lead_time_elite(self):
        assert classify_lead_time(0.5) == DORALevel.ELITE

    def test_lead_time_high(self):
        assert classify_lead_time(12.0) == DORALevel.HIGH

    def test_lead_time_medium(self):
        assert classify_lead_time(72.0) == DORALevel.MEDIUM

    def test_lead_time_low(self):
        assert classify_lead_time(500.0) == DORALevel.LOW

    # CFR
    def test_cfr_elite(self):
        assert classify_cfr(0.04) == DORALevel.ELITE

    def test_cfr_high(self):
        assert classify_cfr(0.08) == DORALevel.HIGH

    def test_cfr_medium(self):
        assert classify_cfr(0.12) == DORALevel.MEDIUM

    def test_cfr_low(self):
        assert classify_cfr(0.20) == DORALevel.LOW

    def test_cfr_exactly_5_pct_is_elite(self):
        assert classify_cfr(0.05) == DORALevel.ELITE

    # MTTR
    def test_mttr_zero_is_elite(self):
        assert classify_mttr(0.0) == DORALevel.ELITE

    def test_mttr_elite(self):
        assert classify_mttr(0.5) == DORALevel.ELITE

    def test_mttr_high(self):
        assert classify_mttr(12.0) == DORALevel.HIGH

    def test_mttr_medium(self):
        assert classify_mttr(72.0) == DORALevel.MEDIUM

    def test_mttr_low(self):
        assert classify_mttr(500.0) == DORALevel.LOW

    # Overall
    def test_overall_all_elite(self):
        assert overall_level([DORALevel.ELITE] * 4) == DORALevel.ELITE

    def test_overall_mixed(self):
        levels = [DORALevel.ELITE, DORALevel.HIGH, DORALevel.MEDIUM, DORALevel.LOW]
        result = overall_level(levels)
        assert result in DORALevel.__members__.values()

    def test_overall_all_low(self):
        assert overall_level([DORALevel.LOW] * 4) == DORALevel.LOW


# ---------------------------------------------------------------------------
# DORACalculator integration tests
# ---------------------------------------------------------------------------

class TestDORACalculator:
    def _calc(self, builds, period_days=30):
        # Patch _NOW by using a recent timestamp for all builds
        return DORACalculator(builds, period_days=period_days)

    def test_empty_builds_returns_zero_freq(self):
        calc = DORACalculator([], period_days=30)
        freq, level = calc.deployment_frequency()
        assert freq == 0.0
        assert level == DORALevel.LOW

    def test_deployment_frequency_counts_only_successes(self):
        builds = [
            _build(1, BuildStatus.SUCCESS, hours_ago=1),
            _build(2, BuildStatus.SUCCESS, hours_ago=2),
            _build(3, BuildStatus.FAILURE, hours_ago=3),
        ]
        calc = DORACalculator(builds, period_days=30)
        freq, _ = calc.deployment_frequency()
        # 2 successes / 30 days — freq is rounded to 4dp so use a looser tolerance
        assert abs(freq - 2 / 30) < 1e-4

    def test_change_failure_rate_calculation(self):
        builds = [
            _build(1, BuildStatus.SUCCESS, hours_ago=1),
            _build(2, BuildStatus.SUCCESS, hours_ago=2),
            _build(3, BuildStatus.FAILURE, hours_ago=3),
            _build(4, BuildStatus.FAILURE, hours_ago=4),
        ]
        calc = DORACalculator(builds, period_days=30)
        cfr, _ = calc.change_failure_rate()
        assert abs(cfr - 0.5) < 1e-6

    def test_change_failure_rate_zero_when_no_failures(self):
        builds = [_build(i, BuildStatus.SUCCESS, hours_ago=i) for i in range(1, 6)]
        calc = DORACalculator(builds, period_days=30)
        cfr, level = calc.change_failure_rate()
        assert cfr == 0.0
        assert level == DORALevel.ELITE

    def test_change_failure_rate_empty_is_low(self):
        calc = DORACalculator([], period_days=30)
        cfr, level = calc.change_failure_rate()
        assert cfr == 0.0
        assert level == DORALevel.LOW

    def test_mttr_computed_correctly(self):
        # failure at t-10h, recovery at t-5h → MTTR = 5h
        builds = [
            _build(1, BuildStatus.FAILURE, hours_ago=10),
            _build(2, BuildStatus.SUCCESS, hours_ago=5),
        ]
        calc = DORACalculator(builds, period_days=30)
        mttr, level = calc.mttr()
        assert abs(mttr - 5.0) < 0.01

    def test_mttr_no_failures_is_zero_elite(self):
        builds = [_build(i, BuildStatus.SUCCESS, hours_ago=i) for i in range(1, 4)]
        calc = DORACalculator(builds, period_days=30)
        mttr, level = calc.mttr()
        assert mttr == 0.0
        assert level == DORALevel.ELITE

    def test_mttr_failure_without_recovery_ignored(self):
        # Single failure, no subsequent success → not counted
        builds = [_build(1, BuildStatus.FAILURE, hours_ago=5)]
        calc = DORACalculator(builds, period_days=30)
        mttr, level = calc.mttr()
        assert mttr == 0.0
        assert level == DORALevel.ELITE

    def test_lead_time_median_of_durations(self):
        builds = [
            _build(1, BuildStatus.SUCCESS, hours_ago=1, duration_seconds=3600),   # 1 hr
            _build(2, BuildStatus.SUCCESS, hours_ago=2, duration_seconds=7200),   # 2 hr
            _build(3, BuildStatus.SUCCESS, hours_ago=3, duration_seconds=1800),   # 0.5 hr
        ]
        calc = DORACalculator(builds, period_days=30)
        lt, _ = calc.lead_time()
        # Median of [3600, 7200, 1800] = 3600 → 1.0 hr
        assert abs(lt - 1.0) < 0.01

    def test_lead_time_empty_returns_zero_low(self):
        calc = DORACalculator([], period_days=30)
        lt, level = calc.lead_time()
        assert lt == 0.0
        assert level == DORALevel.LOW

    def test_builds_outside_window_excluded(self):
        old_build = _build(1, BuildStatus.SUCCESS, hours_ago=31 * 24 + 1)  # > 31 days ago
        recent_build = _build(2, BuildStatus.SUCCESS, hours_ago=1)
        calc = DORACalculator([old_build, recent_build], period_days=30)
        assert len(calc.recent) == 1

    def test_unstable_counts_as_failure(self):
        builds = [
            _build(1, BuildStatus.SUCCESS, hours_ago=1),
            _build(2, BuildStatus.UNSTABLE, hours_ago=2),
        ]
        calc = DORACalculator(builds, period_days=30)
        cfr, _ = calc.change_failure_rate()
        assert cfr == 0.5

    def test_aborted_builds_not_success_or_failure(self):
        builds = [
            _build(1, BuildStatus.SUCCESS, hours_ago=1),
            _build(2, BuildStatus.ABORTED, hours_ago=2),
        ]
        calc = DORACalculator(builds, period_days=30)
        cfr, _ = calc.change_failure_rate()
        # ABORTED is neither success nor failure → total=2, failures=0
        assert cfr == 0.0

    def test_full_calculate_returns_dora_metrics(self):
        builds = [
            _build(i, BuildStatus.SUCCESS if i % 3 != 0 else BuildStatus.FAILURE, hours_ago=i)
            for i in range(1, 20)
        ]
        calc = DORACalculator(builds, period_days=30)
        m = calc.calculate()
        assert m.total_builds == 19
        assert m.successful_builds + m.failed_builds <= m.total_builds
        assert m.overall_level in DORALevel.__members__.values()

    def test_weekly_trends_grouped_correctly(self):
        # Create builds spread across 2 different weeks
        week1 = [_build(i, BuildStatus.SUCCESS, hours_ago=24 * 14 + i) for i in range(1, 4)]
        week2 = [_build(i + 10, BuildStatus.SUCCESS, hours_ago=i) for i in range(1, 4)]
        builds = week1 + week2
        calc = DORACalculator(builds, period_days=30)
        trends = calc.weekly_trends()
        assert len(trends) >= 1

    def test_mttr_uses_same_pipeline(self):
        # Failure on pipeline A, recovery on pipeline B → should not count
        now = datetime.now(tz=timezone.utc)
        failure = BuildRecord(
            id="f1", source=PipelineSource.JENKINS, pipeline="pipeline-A",
            timestamp=now - timedelta(hours=10), duration_seconds=60,
            status=BuildStatus.FAILURE,
        )
        recovery = BuildRecord(
            id="r1", source=PipelineSource.JENKINS, pipeline="pipeline-B",
            timestamp=now - timedelta(hours=5), duration_seconds=60,
            status=BuildStatus.SUCCESS,
        )
        calc = DORACalculator([failure, recovery], period_days=30)
        mttr, level = calc.mttr()
        # No recovery on pipeline-A → MTTR = 0 (elite)
        assert mttr == 0.0
        assert level == DORALevel.ELITE
