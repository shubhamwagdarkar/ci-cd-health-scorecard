"""Tests for JenkinsClient."""
import pytest
from unittest.mock import MagicMock, patch

from src.jenkins_client import JenkinsClient
from src.models import BuildStatus, PipelineSource


def _make_build_json(number=1, result="SUCCESS", duration_ms=60000, timestamp_ms=1_700_000_000_000):
    return {
        "number": number,
        "result": result,
        "duration": duration_ms,
        "timestamp": timestamp_ms,
        "actions": [],
    }


@pytest.fixture
def client():
    return JenkinsClient(url="http://jenkins.example.com", username="admin", token="secret")


class TestJenkinsClientGetPipelines:
    def test_returns_job_names(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"jobs": [{"name": "deploy"}, {"name": "test"}]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            pipelines = client.get_pipelines()
        assert pipelines == ["deploy", "test"]

    def test_empty_jobs_returns_empty_list(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"jobs": []}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            assert client.get_pipelines() == []


class TestJenkinsClientGetBuilds:
    def test_success_build_parsed(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(result="SUCCESS")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert len(builds) == 1
        assert builds[0].status == BuildStatus.SUCCESS
        assert builds[0].source == PipelineSource.JENKINS
        assert builds[0].pipeline == "deploy"

    def test_failure_build_parsed(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(result="FAILURE")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds[0].status == BuildStatus.FAILURE

    def test_in_progress_build_skipped(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(result=None)]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds == []

    def test_duration_converted_from_ms(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(duration_ms=120_000)]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds[0].duration_seconds == 120

    def test_sha_extracted_from_actions(self, client):
        build_json = _make_build_json()
        build_json["actions"] = [{"lastBuiltRevision": {"SHA1": "abc1234567890"}}]
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [build_json]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds[0].commit_sha == "abc1234"

    def test_id_format(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(number=42)]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("my-pipeline")
        assert builds[0].id == "jenkins-my-pipeline-42"

    def test_unstable_build_parsed(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(result="UNSTABLE")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds[0].status == BuildStatus.UNSTABLE

    def test_aborted_build_parsed(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": [_make_build_json(result="ABORTED")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds[0].status == BuildStatus.ABORTED

    def test_empty_builds_list(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"builds": []}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            builds = client.get_builds("deploy")
        assert builds == []
