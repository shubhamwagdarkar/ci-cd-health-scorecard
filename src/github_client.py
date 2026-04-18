"""
GitHub Actions API client — fetches workflow run history.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import requests

from .models import BuildRecord, BuildStatus, PipelineSource

logger = logging.getLogger(__name__)

_CONCLUSION_MAP: dict[Optional[str], BuildStatus] = {
    "success":          BuildStatus.SUCCESS,
    "failure":          BuildStatus.FAILURE,
    "cancelled":        BuildStatus.ABORTED,
    "timed_out":        BuildStatus.FAILURE,
    "action_required":  BuildStatus.FAILURE,
    "neutral":          BuildStatus.SUCCESS,
    "skipped":          BuildStatus.ABORTED,
    "startup_failure":  BuildStatus.FAILURE,
}

_DEPLOY_KEYWORDS = {"deploy", "release", "publish", "prod", "production", "ship"}


class GitHubActionsClient:
    """Thin wrapper around the GitHub REST API v3 for Actions."""

    BASE_URL = "https://api.github.com"

    def __init__(self, token: str, timeout: int = 30):
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(
            {
                "Authorization": f"Bearer {token}",
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            }
        )

    def get_workflows(self, owner: str, repo: str) -> list[dict]:
        """Return all workflow definitions for a repo."""
        resp = self.session.get(
            f"{self.BASE_URL}/repos/{owner}/{repo}/actions/workflows",
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json().get("workflows", [])

    def get_deploy_workflows(self, owner: str, repo: str) -> list[dict]:
        """Filter workflows whose names suggest a deployment pipeline."""
        workflows = self.get_workflows(owner, repo)
        return [
            w for w in workflows
            if any(kw in w.get("name", "").lower() for kw in _DEPLOY_KEYWORDS)
        ]

    def get_workflow_runs(
        self,
        owner: str,
        repo: str,
        workflow_id: int | str,
        branch: str = "main",
        limit: int = 100,
    ) -> list[BuildRecord]:
        """Fetch completed runs for a specific workflow."""
        records: list[BuildRecord] = []
        page = 1

        while len(records) < limit:
            resp = self.session.get(
                f"{self.BASE_URL}/repos/{owner}/{repo}/actions/workflows/{workflow_id}/runs",
                params={
                    "branch": branch,
                    "status": "completed",
                    "per_page": min(100, limit - len(records)),
                    "page": page,
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            runs = resp.json().get("workflow_runs", [])
            if not runs:
                break

            for run in runs:
                conclusion = run.get("conclusion")
                if not conclusion:
                    continue
                status = _CONCLUSION_MAP.get(conclusion, BuildStatus.FAILURE)

                created = _parse_iso(run["created_at"])
                updated = _parse_iso(run["updated_at"])
                duration = max(0, int((updated - created).total_seconds()))

                workflow_name = run.get("name") or str(workflow_id)
                pipeline = f"{owner}/{repo}@{workflow_name}"

                records.append(
                    BuildRecord(
                        id=f"gha-{run['id']}",
                        source=PipelineSource.GITHUB_ACTIONS,
                        pipeline=pipeline,
                        timestamp=created,
                        duration_seconds=duration,
                        status=status,
                        branch=branch,
                        commit_sha=(run.get("head_sha") or "")[:7] or None,
                    )
                )

            if len(runs) < 100:
                break
            page += 1

        return records[:limit]


def _parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))
