"""
Jenkins REST API client — fetches pipeline build history.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

import urllib.parse

import requests
from requests.auth import HTTPBasicAuth

from .models import BuildRecord, BuildStatus, PipelineSource

logger = logging.getLogger(__name__)

_STATUS_MAP: dict[Optional[str], BuildStatus] = {
    "SUCCESS":   BuildStatus.SUCCESS,
    "FAILURE":   BuildStatus.FAILURE,
    "UNSTABLE":  BuildStatus.UNSTABLE,
    "ABORTED":   BuildStatus.ABORTED,
    None:        BuildStatus.IN_PROGRESS,
}


class JenkinsClient:
    """Thin wrapper around the Jenkins JSON API."""

    def __init__(self, url: str, username: str, token: str, timeout: int = 30):
        self.base_url = url.rstrip("/")
        self.timeout = timeout
        self.session = requests.Session()
        self.session.auth = HTTPBasicAuth(username, token)

    def get_pipelines(self) -> list[str]:
        """Return the names of all top-level jobs."""
        resp = self.session.get(
            f"{self.base_url}/api/json?tree=jobs[name]",
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return [j["name"] for j in resp.json().get("jobs", [])]

    def get_builds(self, pipeline: str, limit: int = 100) -> list[BuildRecord]:
        """Fetch the most recent *limit* builds for a pipeline."""
        safe_pipeline = urllib.parse.quote(pipeline, safe="")
        tree = f"builds[number,result,duration,timestamp,actions[lastBuiltRevision[SHA1]]]{{0,{limit}}}"
        resp = self.session.get(
            f"{self.base_url}/job/{safe_pipeline}/api/json?tree={tree}",
            timeout=self.timeout,
        )
        resp.raise_for_status()

        records: list[BuildRecord] = []
        for build in resp.json().get("builds", []):
            result = build.get("result")
            status = _STATUS_MAP.get(result, BuildStatus.IN_PROGRESS)
            if status == BuildStatus.IN_PROGRESS:
                continue  # skip running builds

            # Extract HEAD commit SHA from build actions
            sha: Optional[str] = None
            for action in build.get("actions", []):
                rev = action.get("lastBuiltRevision") or {}
                if rev.get("SHA1"):
                    sha = rev["SHA1"][:7]
                    break

            ts = datetime.fromtimestamp(build["timestamp"] / 1000, tz=timezone.utc)
            records.append(
                BuildRecord(
                    id=f"jenkins-{pipeline}-{build['number']}",
                    source=PipelineSource.JENKINS,
                    pipeline=pipeline,
                    timestamp=ts,
                    duration_seconds=max(0, build.get("duration", 0) // 1000),
                    status=status,
                    commit_sha=sha,
                )
            )
        return records
