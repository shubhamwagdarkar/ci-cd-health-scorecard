"""Tests for GitHubActionsClient."""
import pytest
from unittest.mock import MagicMock, patch

from src.github_client import GitHubActionsClient, _DEPLOY_KEYWORDS
from src.models import BuildStatus, PipelineSource


def _make_run(
    run_id=1,
    conclusion="success",
    created="2024-03-01T10:00:00Z",
    updated="2024-03-01T10:05:00Z",
    head_sha="abc12345678",
    name="Deploy Production",
):
    return {
        "id": run_id,
        "name": name,
        "conclusion": conclusion,
        "created_at": created,
        "updated_at": updated,
        "head_sha": head_sha,
    }


@pytest.fixture
def client():
    return GitHubActionsClient(token="ghp_testtoken")


class TestGetWorkflows:
    def test_returns_workflow_list(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflows": [{"id": 1, "name": "Deploy Production"}]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            wfs = client.get_workflows("owner", "repo")
        assert len(wfs) == 1
        assert wfs[0]["name"] == "Deploy Production"

    def test_empty_workflows(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflows": []}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            assert client.get_workflows("owner", "repo") == []


class TestGetDeployWorkflows:
    def test_filters_deploy_workflows(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "workflows": [
                {"id": 1, "name": "deploy-production"},
                {"id": 2, "name": "unit-tests"},
                {"id": 3, "name": "release-pipeline"},
            ]
        }
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            wfs = client.get_deploy_workflows("owner", "repo")
        names = [w["name"] for w in wfs]
        assert "deploy-production" in names
        assert "release-pipeline" in names
        assert "unit-tests" not in names


class TestGetWorkflowRuns:
    def test_success_run_parsed(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": [_make_run(conclusion="success")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert len(runs) == 1
        assert runs[0].status == BuildStatus.SUCCESS
        assert runs[0].source == PipelineSource.GITHUB_ACTIONS

    def test_failure_run_parsed(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": [_make_run(conclusion="failure")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs[0].status == BuildStatus.FAILURE

    def test_cancelled_run_maps_to_aborted(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": [_make_run(conclusion="cancelled")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs[0].status == BuildStatus.ABORTED

    def test_duration_computed_from_timestamps(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "workflow_runs": [
                _make_run(
                    created="2024-03-01T10:00:00Z",
                    updated="2024-03-01T10:05:00Z",
                )
            ]
        }
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs[0].duration_seconds == 300  # 5 minutes

    def test_commit_sha_truncated_to_7(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {
            "workflow_runs": [_make_run(head_sha="abc1234567890")]
        }
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs[0].commit_sha == "abc1234"

    def test_id_format(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": [_make_run(run_id=99)]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs[0].id == "gha-99"

    def test_pipeline_name_format(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": [_make_run(name="Deploy Production")]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("myorg", "myrepo", 1)
        assert runs[0].pipeline == "myorg/myrepo@Deploy Production"

    def test_empty_runs_returns_empty(self, client):
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": []}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs == []

    def test_skips_run_without_conclusion(self, client):
        run = _make_run(conclusion="success")
        run["conclusion"] = None
        mock_resp = MagicMock()
        mock_resp.json.return_value = {"workflow_runs": [run]}
        mock_resp.raise_for_status = MagicMock()
        with patch.object(client.session, "get", return_value=mock_resp):
            runs = client.get_workflow_runs("owner", "repo", 1)
        assert runs == []
