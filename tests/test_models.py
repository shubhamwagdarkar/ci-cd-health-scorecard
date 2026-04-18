"""Tests for data models."""
import pytest
from datetime import datetime, timezone

from src.models import (
    BuildRecord,
    BuildStatus,
    DORALevel,
    DORAMetrics,
    PipelineSource,
    WeeklyTrend,
    ScorecardReport,
)

_TS = datetime(2024, 3, 1, 12, 0, 0, tzinfo=timezone.utc)


def _make_build(**kwargs) -> BuildRecord:
    defaults = dict(
        id="b-1",
        source=PipelineSource.JENKINS,
        pipeline="deploy",
        timestamp=_TS,
        duration_seconds=120,
        status=BuildStatus.SUCCESS,
    )
    defaults.update(kwargs)
    return BuildRecord(**defaults)


class TestBuildRecord:
    def test_is_success_true(self):
        assert _make_build(status=BuildStatus.SUCCESS).is_success is True

    def test_is_success_false_on_failure(self):
        assert _make_build(status=BuildStatus.FAILURE).is_success is False

    def test_is_failure_on_failure(self):
        assert _make_build(status=BuildStatus.FAILURE).is_failure is True

    def test_is_failure_on_unstable(self):
        assert _make_build(status=BuildStatus.UNSTABLE).is_failure is True

    def test_is_failure_false_on_success(self):
        assert _make_build(status=BuildStatus.SUCCESS).is_failure is False

    def test_is_failure_false_on_aborted(self):
        assert _make_build(status=BuildStatus.ABORTED).is_failure is False

    def test_optional_commit_sha_defaults_none(self):
        b = _make_build()
        assert b.commit_sha is None

    def test_branch_default(self):
        b = _make_build()
        assert b.branch == "main"

    def test_source_github_actions(self):
        b = _make_build(source=PipelineSource.GITHUB_ACTIONS)
        assert b.source == PipelineSource.GITHUB_ACTIONS

    def test_in_progress_is_not_success_or_failure(self):
        b = _make_build(status=BuildStatus.IN_PROGRESS)
        assert not b.is_success
        assert not b.is_failure


class TestDORAMetrics:
    def _metrics(self, **kwargs) -> DORAMetrics:
        defaults = dict(
            period_days=30,
            total_builds=100,
            successful_builds=90,
            failed_builds=10,
            deployment_frequency_per_day=3.0,
            deployment_frequency_level=DORALevel.ELITE,
            median_lead_time_hours=0.5,
            lead_time_level=DORALevel.ELITE,
            change_failure_rate=0.1,
            change_failure_rate_level=DORALevel.HIGH,
            median_mttr_hours=0.8,
            mttr_level=DORALevel.ELITE,
            overall_level=DORALevel.ELITE,
        )
        defaults.update(kwargs)
        return DORAMetrics(**defaults)

    def test_construction(self):
        m = self._metrics()
        assert m.total_builds == 100

    def test_cfr_stored_as_fraction(self):
        m = self._metrics(change_failure_rate=0.05)
        assert m.change_failure_rate == 0.05

    def test_overall_level_low(self):
        m = self._metrics(overall_level=DORALevel.LOW)
        assert m.overall_level == DORALevel.LOW


class TestWeeklyTrend:
    def test_construction(self):
        t = WeeklyTrend(
            week_start=_TS,
            deployments=5,
            failures=1,
            avg_duration_hours=0.8,
            failure_rate=0.17,
        )
        assert t.deployments == 5
        assert t.failure_rate == 0.17
