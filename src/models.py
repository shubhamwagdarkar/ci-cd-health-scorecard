"""
Data models for CI/CD Health Scorecard.
"""
from __future__ import annotations

import statistics
from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field, computed_field


class DORALevel(str, Enum):
    ELITE = "Elite"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class BuildStatus(str, Enum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    UNSTABLE = "UNSTABLE"
    ABORTED = "ABORTED"
    IN_PROGRESS = "IN_PROGRESS"


class PipelineSource(str, Enum):
    JENKINS = "jenkins"
    GITHUB_ACTIONS = "github_actions"


class BuildRecord(BaseModel):
    id: str
    source: PipelineSource
    pipeline: str
    timestamp: datetime
    duration_seconds: int
    status: BuildStatus
    branch: str = "main"
    commit_sha: Optional[str] = None

    @property
    def is_success(self) -> bool:
        return self.status == BuildStatus.SUCCESS

    @property
    def is_failure(self) -> bool:
        return self.status in (BuildStatus.FAILURE, BuildStatus.UNSTABLE)


class DORAMetrics(BaseModel):
    period_days: int
    total_builds: int
    successful_builds: int
    failed_builds: int

    # Deployment Frequency
    deployment_frequency_per_day: float
    deployment_frequency_level: DORALevel

    # Lead Time (build duration as proxy; real lead time requires commit-to-deploy tracking)
    median_lead_time_hours: float
    lead_time_level: DORALevel

    # Change Failure Rate
    change_failure_rate: float  # 0.0 to 1.0
    change_failure_rate_level: DORALevel

    # Mean Time to Recovery
    median_mttr_hours: float
    mttr_level: DORALevel

    # Overall
    overall_level: DORALevel


class WeeklyTrend(BaseModel):
    week_start: datetime
    deployments: int
    failures: int
    avg_duration_hours: float
    failure_rate: float


class ScorecardReport(BaseModel):
    generated_at: datetime
    metrics: DORAMetrics
    weekly_trends: list[WeeklyTrend]
    pipelines_analyzed: list[str]
    period_days: int
