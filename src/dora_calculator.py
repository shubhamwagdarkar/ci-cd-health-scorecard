"""
DORA metrics calculator.

Metrics follow the 2023 State of DevOps Report thresholds:
  Deployment Frequency  — Elite: >1/day | High: >1/week | Medium: >1/month | Low: <1/month
  Lead Time             — Elite: <1 hr  | High: <1 day  | Medium: <1 week  | Low: >1 week
  Change Failure Rate   — Elite: <5%    | High: <10%    | Medium: <15%     | Low: >15%
  MTTR                  — Elite: <1 hr  | High: <1 day  | Medium: <1 week  | Low: >1 week

Note on Lead Time proxy: true commit-to-production lead time requires source-control
integration. Here we use median successful-build duration as a reasonable proxy;
document this clearly in the report.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Sequence

from .models import BuildRecord, BuildStatus, DORALevel, DORAMetrics, WeeklyTrend

# ---------------------------------------------------------------------------
# DORA level thresholds
# ---------------------------------------------------------------------------

# (threshold, level_if_gte) — checked in order, first match wins
_DEPLOY_FREQ_THRESHOLDS: list[tuple[float, DORALevel]] = [
    (1.0,   DORALevel.ELITE),   # ≥ 1 per day
    (1 / 7, DORALevel.HIGH),    # ≥ 1 per week
    (1 / 30, DORALevel.MEDIUM), # ≥ 1 per month
]

# (threshold_hours, level_if_lt) — checked in order, first match wins
_LEAD_TIME_THRESHOLDS: list[tuple[float, DORALevel]] = [
    (1.0,   DORALevel.ELITE),   # < 1 hour
    (24.0,  DORALevel.HIGH),    # < 1 day
    (168.0, DORALevel.MEDIUM),  # < 1 week
]

_CFR_THRESHOLDS: list[tuple[float, DORALevel]] = [
    (0.05,  DORALevel.ELITE),   # ≤ 5%
    (0.10,  DORALevel.HIGH),    # ≤ 10%
    (0.15,  DORALevel.MEDIUM),  # ≤ 15%
]

_MTTR_THRESHOLDS: list[tuple[float, DORALevel]] = [
    (1.0,   DORALevel.ELITE),   # < 1 hour
    (24.0,  DORALevel.HIGH),    # < 1 day
    (168.0, DORALevel.MEDIUM),  # < 1 week
]

_LEVEL_SCORE: dict[DORALevel, int] = {
    DORALevel.ELITE:  4,
    DORALevel.HIGH:   3,
    DORALevel.MEDIUM: 2,
    DORALevel.LOW:    1,
}
_SCORE_TO_LEVEL: dict[int, DORALevel] = {v: k for k, v in _LEVEL_SCORE.items()}


# ---------------------------------------------------------------------------
# Level classifiers
# ---------------------------------------------------------------------------

def classify_deploy_freq(freq_per_day: float) -> DORALevel:
    for threshold, level in _DEPLOY_FREQ_THRESHOLDS:
        if freq_per_day >= threshold:
            return level
    return DORALevel.LOW


def classify_lead_time(hours: float) -> DORALevel:
    for threshold, level in _LEAD_TIME_THRESHOLDS:
        if hours < threshold:
            return level
    return DORALevel.LOW


def classify_cfr(rate: float) -> DORALevel:
    for threshold, level in _CFR_THRESHOLDS:
        if rate <= threshold:
            return level
    return DORALevel.LOW


def classify_mttr(hours: float) -> DORALevel:
    if hours == 0.0:
        return DORALevel.ELITE  # no failures recorded
    for threshold, level in _MTTR_THRESHOLDS:
        if hours < threshold:
            return level
    return DORALevel.LOW


def overall_level(levels: Sequence[DORALevel]) -> DORALevel:
    """Average DORA level score, rounded to nearest integer."""
    avg = sum(_LEVEL_SCORE[l] for l in levels) / len(levels)
    return _SCORE_TO_LEVEL[max(1, min(4, round(avg)))]


# ---------------------------------------------------------------------------
# Main calculator
# ---------------------------------------------------------------------------

class DORACalculator:
    """Computes all four DORA metrics from a list of BuildRecords."""

    def __init__(self, builds: list[BuildRecord], period_days: int = 30):
        self.period_days = period_days
        cutoff = datetime.now(tz=timezone.utc) - timedelta(days=period_days)
        self.recent: list[BuildRecord] = sorted(
            [b for b in builds if b.timestamp >= cutoff],
            key=lambda b: b.timestamp,
        )

    # ------------------------------------------------------------------
    # Individual metrics
    # ------------------------------------------------------------------

    def deployment_frequency(self) -> tuple[float, DORALevel]:
        """Successful deployments per calendar day."""
        successes = sum(1 for b in self.recent if b.is_success)
        freq = successes / self.period_days if self.period_days > 0 else 0.0
        return round(freq, 4), classify_deploy_freq(freq)

    def lead_time(self) -> tuple[float, DORALevel]:
        """Median build duration of successful runs (hours) — proxy for lead time."""
        durations = [b.duration_seconds for b in self.recent if b.is_success]
        if not durations:
            return 0.0, DORALevel.LOW
        median_s = statistics.median(durations)
        hours = median_s / 3600
        return round(hours, 4), classify_lead_time(hours)

    def change_failure_rate(self) -> tuple[float, DORALevel]:
        """Fraction of all builds that failed."""
        total = len(self.recent)
        if total == 0:
            return 0.0, DORALevel.LOW
        failures = sum(1 for b in self.recent if b.is_failure)
        rate = failures / total
        return round(rate, 4), classify_cfr(rate)

    def mttr(self) -> tuple[float, DORALevel]:
        """Median time (hours) from failure to next success on the same pipeline."""
        pipeline_builds: dict[str, list[BuildRecord]] = defaultdict(list)
        for b in self.recent:
            pipeline_builds[b.pipeline].append(b)

        recovery_seconds: list[float] = []
        for builds in pipeline_builds.values():
            sorted_builds = sorted(builds, key=lambda b: b.timestamp)
            i = 0
            while i < len(sorted_builds):
                if sorted_builds[i].is_failure:
                    j = i + 1
                    while j < len(sorted_builds) and not sorted_builds[j].is_success:
                        j += 1
                    if j < len(sorted_builds):
                        delta = (
                            sorted_builds[j].timestamp - sorted_builds[i].timestamp
                        ).total_seconds()
                        recovery_seconds.append(delta)
                    i = j
                else:
                    i += 1

        if not recovery_seconds:
            return 0.0, DORALevel.ELITE
        median_s = statistics.median(recovery_seconds)
        hours = median_s / 3600
        return round(hours, 4), classify_mttr(hours)

    # ------------------------------------------------------------------
    # Weekly trends
    # ------------------------------------------------------------------

    def weekly_trends(self) -> list[WeeklyTrend]:
        """Aggregate builds into calendar weeks (Monday-aligned)."""
        week_buckets: dict[datetime, list[BuildRecord]] = defaultdict(list)
        for b in self.recent:
            week_start = b.timestamp.replace(
                hour=0, minute=0, second=0, microsecond=0
            ) - timedelta(days=b.timestamp.weekday())
            week_buckets[week_start].append(b)

        trends: list[WeeklyTrend] = []
        for week_start in sorted(week_buckets):
            week_builds = week_buckets[week_start]
            total = len(week_builds)
            deployments = sum(1 for b in week_builds if b.is_success)
            failures = sum(1 for b in week_builds if b.is_failure)
            avg_dur = (
                statistics.mean(b.duration_seconds for b in week_builds) / 3600
                if week_builds
                else 0.0
            )
            failure_rate = failures / total if total > 0 else 0.0
            trends.append(
                WeeklyTrend(
                    week_start=week_start,
                    deployments=deployments,
                    failures=failures,
                    avg_duration_hours=round(avg_dur, 3),
                    failure_rate=round(failure_rate, 4),
                )
            )
        return trends

    # ------------------------------------------------------------------
    # Full scorecard
    # ------------------------------------------------------------------

    def calculate(self) -> DORAMetrics:
        freq, freq_level = self.deployment_frequency()
        lt, lt_level = self.lead_time()
        cfr, cfr_level = self.change_failure_rate()
        mttr_val, mttr_level = self.mttr()
        ov = overall_level([freq_level, lt_level, cfr_level, mttr_level])

        successes = sum(1 for b in self.recent if b.is_success)
        fails = sum(1 for b in self.recent if b.is_failure)

        return DORAMetrics(
            period_days=self.period_days,
            total_builds=len(self.recent),
            successful_builds=successes,
            failed_builds=fails,
            deployment_frequency_per_day=freq,
            deployment_frequency_level=freq_level,
            median_lead_time_hours=lt,
            lead_time_level=lt_level,
            change_failure_rate=cfr,
            change_failure_rate_level=cfr_level,
            median_mttr_hours=mttr_val,
            mttr_level=mttr_level,
            overall_level=ov,
        )
