"""Tests for ReportGenerator."""
import os
import tempfile
import pytest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from src.models import (
    DORALevel,
    DORAMetrics,
    ScorecardReport,
    WeeklyTrend,
)
from src.report_generator import (
    ReportGenerator,
    deployment_activity_chart,
    failure_rate_chart,
    duration_chart,
    LEVEL_COLOR,
)

_TS = datetime(2024, 3, 1, 12, 0, 0, tzinfo=timezone.utc)


def _make_metrics(**kwargs) -> DORAMetrics:
    defaults = dict(
        period_days=30,
        total_builds=50,
        successful_builds=45,
        failed_builds=5,
        deployment_frequency_per_day=1.5,
        deployment_frequency_level=DORALevel.ELITE,
        median_lead_time_hours=0.5,
        lead_time_level=DORALevel.ELITE,
        change_failure_rate=0.10,
        change_failure_rate_level=DORALevel.HIGH,
        median_mttr_hours=2.0,
        mttr_level=DORALevel.HIGH,
        overall_level=DORALevel.ELITE,
    )
    defaults.update(kwargs)
    return DORAMetrics(**defaults)


def _make_trends(n: int = 4) -> list[WeeklyTrend]:
    return [
        WeeklyTrend(
            week_start=_TS,
            deployments=5 + i,
            failures=1,
            avg_duration_hours=0.8,
            failure_rate=0.10,
        )
        for i in range(n)
    ]


def _make_report(**kwargs) -> ScorecardReport:
    defaults = dict(
        generated_at=_TS,
        metrics=_make_metrics(),
        weekly_trends=_make_trends(),
        pipelines_analyzed=["jenkins:deploy", "gha:org/repo@Deploy"],
        period_days=30,
    )
    defaults.update(kwargs)
    return ScorecardReport(**defaults)


class TestChartBuilders:
    def test_deployment_chart_returns_html(self):
        html = deployment_activity_chart(_make_trends())
        assert "<div" in html
        assert "plotly" in html.lower() or "data" in html

    def test_failure_rate_chart_returns_html(self):
        html = failure_rate_chart(_make_trends())
        assert "<div" in html

    def test_duration_chart_returns_html(self):
        html = duration_chart(_make_trends())
        assert "<div" in html

    def test_deployment_chart_handles_empty_trends(self):
        html = deployment_activity_chart([])
        # Should produce a valid (empty) chart, not raise
        assert isinstance(html, str)

    def test_failure_rate_chart_handles_empty(self):
        html = failure_rate_chart([])
        assert isinstance(html, str)

    def test_duration_chart_handles_empty(self):
        html = duration_chart([])
        assert isinstance(html, str)


class TestLevelColor:
    def test_elite_is_green(self):
        assert LEVEL_COLOR[DORALevel.ELITE] == "#00C851"

    def test_low_is_red(self):
        assert LEVEL_COLOR[DORALevel.LOW] == "#FF4444"

    def test_all_levels_covered(self):
        for level in DORALevel:
            assert level in LEVEL_COLOR


class TestReportGenerator:
    def test_generates_html_file(self):
        gen = ReportGenerator()
        report = _make_report()
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            path = f.name
        try:
            gen.generate_html(report, path)
            content = Path(path).read_text(encoding="utf-8")
            assert "<!DOCTYPE html>" in content
        finally:
            os.unlink(path)

    def test_html_contains_overall_level(self):
        gen = ReportGenerator()
        report = _make_report(metrics=_make_metrics(overall_level=DORALevel.HIGH))
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            path = f.name
        try:
            gen.generate_html(report, path)
            content = Path(path).read_text(encoding="utf-8")
            assert "High" in content
        finally:
            os.unlink(path)

    def test_html_contains_pipeline_names(self):
        gen = ReportGenerator()
        report = _make_report(pipelines_analyzed=["jenkins:my-pipeline"])
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            path = f.name
        try:
            gen.generate_html(report, path)
            content = Path(path).read_text(encoding="utf-8")
            assert "jenkins:my-pipeline" in content
        finally:
            os.unlink(path)

    def test_html_contains_change_failure_rate(self):
        gen = ReportGenerator()
        report = _make_report(metrics=_make_metrics(change_failure_rate=0.08))
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            path = f.name
        try:
            gen.generate_html(report, path)
            content = Path(path).read_text(encoding="utf-8")
            assert "8.0" in content  # 8.0%
        finally:
            os.unlink(path)

    def test_html_contains_plotly_cdn(self):
        gen = ReportGenerator()
        report = _make_report()
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            path = f.name
        try:
            gen.generate_html(report, path)
            content = Path(path).read_text(encoding="utf-8")
            assert "plotly" in content.lower()
        finally:
            os.unlink(path)

    def test_html_no_trends_no_chart_error(self):
        gen = ReportGenerator()
        report = _make_report(weekly_trends=[])
        with tempfile.NamedTemporaryFile(suffix=".html", delete=False) as f:
            path = f.name
        try:
            gen.generate_html(report, path)
            content = Path(path).read_text(encoding="utf-8")
            assert "CI/CD Health Scorecard" in content
        finally:
            os.unlink(path)
