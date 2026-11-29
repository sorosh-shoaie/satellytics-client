"""Tests for admin-only endpoints."""

from __future__ import annotations

import json

import responses
from typer.testing import CliRunner

from satellytics.cli import app
from satellytics.client import SatellyticsClient

_runner = CliRunner()

BASE_URL = "https://example.test/api"


def _json_payload(calls: list[object], index: int = 0) -> dict[str, object]:
    """Return the JSON body sent by the ``index``-th mocked request."""
    return json.loads(calls[index].request.body)  # type: ignore[attr-defined]


class TestAdminListRequests:
    @responses.activate
    def test_admin_list_requests_returns_json_array(self) -> None:
        responses.get(
            f"{BASE_URL}/admin/",
            json=[
                {"id": 1, "status": "completed"},
                {"id": 2, "status": "exploration"},
            ],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_list_requests()

        assert result == [
            {"id": 1, "status": "completed"},
            {"id": 2, "status": "exploration"},
        ]
        assert responses.calls[0].request.method == "GET"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )


class TestAdminGetAuditLogs:
    @responses.activate
    def test_admin_get_audit_logs_returns_json(self) -> None:
        responses.get(
            f"{BASE_URL}/admin/audit-logs",
            json={"events": [{"user": "admin@example.com"}]},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_get_audit_logs()

        assert result == {"events": [{"user": "admin@example.com"}]}
        assert responses.calls[0].request.method == "GET"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )

    @responses.activate
    def test_admin_get_audit_logs_returns_text_for_non_json(self) -> None:
        responses.get(
            f"{BASE_URL}/admin/audit-logs",
            body="audit line 1\naudit line 2\n",
            content_type="text/plain",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_get_audit_logs()

        assert result == "audit line 1\naudit line 2\n"


class TestAdminListExpiredRequests:
    @responses.activate
    def test_admin_list_expired_requests_returns_json(self) -> None:
        responses.get(
            f"{BASE_URL}/admin/requests/expired",
            json=[{"id": 5, "status": "expired"}],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_list_expired_requests()

        assert result == [{"id": 5, "status": "expired"}]
        assert responses.calls[0].request.method == "GET"


class TestAdminDeleteExpiredFiles:
    @responses.activate
    def test_admin_delete_expired_files_sends_delete(self) -> None:
        responses.delete(
            f"{BASE_URL}/admin/requests/42/expired-files",
            json={"deleted": 3},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_delete_expired_files(42)

        assert result == {"deleted": 3}
        assert responses.calls[0].request.method == "DELETE"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )


class TestAdminApproveRequest:
    @responses.activate
    def test_admin_approve_request_posts_and_sends_no_body(self) -> None:
        responses.post(
            f"{BASE_URL}/admin/42/approve",
            json={"status": "approved_for_processing"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_approve_request(42)

        assert result == {"status": "approved_for_processing"}
        assert responses.calls[0].request.method == "POST"
        assert responses.calls[0].request.body in (None, b"", "")


class TestAdminReprocessRequest:
    @responses.activate
    def test_preview_when_confirm_overwrite_false(self) -> None:
        responses.post(
            f"{BASE_URL}/admin/42/reprocess",
            json={
                "action": "preview",
                "request_id": 42,
                "current_status": "completed",
                "completed_at": "2026-11-01T10:00:00",
                "would_reset_to": "approved_for_processing",
                "warning": "Request 42 (currently 'completed') will be reset...",
            },
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_reprocess_request(42)

        assert result["action"] == "preview"
        assert result["request_id"] == 42
        assert result["current_status"] == "completed"
        assert result["would_reset_to"] == "approved_for_processing"
        assert responses.calls[0].request.method == "POST"
        assert _json_payload(responses.calls) == {"confirm_overwrite": False}

    @responses.activate
    def test_requeued_when_confirm_overwrite_true(self) -> None:
        responses.post(
            f"{BASE_URL}/admin/42/reprocess",
            json={
                "action": "requeued",
                "request_id": 42,
                "previous_status": "completed",
                "new_status": "approved_for_processing",
                "reprocess_count": 1,
            },
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_reprocess_request(42, confirm_overwrite=True)

        assert result["action"] == "requeued"
        assert result["new_status"] == "approved_for_processing"
        assert result["reprocess_count"] == 1
        assert _json_payload(responses.calls) == {"confirm_overwrite": True}

    @responses.activate
    def test_sends_bearer_token(self) -> None:
        responses.post(
            f"{BASE_URL}/admin/7/reprocess",
            json={"action": "preview"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="my-token")
        client.admin_reprocess_request(7)

        assert responses.calls[0].request.headers["Authorization"] == "Bearer my-token"

    @responses.activate
    def test_raises_on_invalid_state(self) -> None:
        from satellytics.exceptions import SatellyticsValidationError

        responses.post(
            f"{BASE_URL}/admin/99/reprocess",
            json={"error": {"code": "INVALID_REQUEST_STATE", "message": "Not allowed"}},
            status=409,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        try:
            client.admin_reprocess_request(99, confirm_overwrite=True)
            assert False, "expected exception"
        except SatellyticsValidationError:
            pass
        except Exception as exc:
            # 409 maps to base SatellyticsError — accept either
            from satellytics.exceptions import SatellyticsError

            assert isinstance(exc, SatellyticsError)


class TestAdminUpdateUserRole:
    @responses.activate
    def test_admin_update_user_role_patches_with_role_body(self) -> None:
        responses.patch(
            f"{BASE_URL}/admin/users/7/role",
            json={"id": 7, "role": "admin"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.admin_update_user_role(7, "admin")

        assert result == {"id": 7, "role": "admin"}
        assert responses.calls[0].request.method == "PATCH"
        assert _json_payload(responses.calls) == {"role": "admin"}

    @responses.activate
    def test_admin_update_user_role_accepts_user_role(self) -> None:
        responses.patch(
            f"{BASE_URL}/admin/users/7/role",
            json={"id": 7, "role": "user"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.admin_update_user_role(7, "user")

        assert _json_payload(responses.calls) == {"role": "user"}


# ---------------------------------------------------------------------------
# CLI: admin reprocess
# ---------------------------------------------------------------------------
class TestAdminReprocessCli:
    @responses.activate
    def test_cli_preview_without_confirm(self, monkeypatch) -> None:
        monkeypatch.setenv("SATELLYTICS_API_TOKEN", "test-token")
        responses.post(
            "https://api.satellytics.eu/api/v1/admin/42/reprocess",
            json={
                "action": "preview",
                "request_id": 42,
                "current_status": "completed",
                "completed_at": "2026-11-01T10:00:00",
                "would_reset_to": "approved_for_processing",
                "warning": "Request 42 will be reset...",
            },
            status=200,
        )

        result = _runner.invoke(app, ["admin", "reprocess", "--id", "42"])

        assert result.exit_code == 0
        output = json.loads(result.output)
        assert output["action"] == "preview"
        assert _json_payload(responses.calls) == {"confirm_overwrite": False}

    @responses.activate
    def test_cli_requeue_with_confirm(self, monkeypatch) -> None:
        monkeypatch.setenv("SATELLYTICS_API_TOKEN", "test-token")
        responses.post(
            "https://api.satellytics.eu/api/v1/admin/42/reprocess",
            json={
                "action": "requeued",
                "request_id": 42,
                "previous_status": "completed",
                "new_status": "approved_for_processing",
                "reprocess_count": 2,
            },
            status=200,
        )

        result = _runner.invoke(app, ["admin", "reprocess", "--id", "42", "--confirm"])

        assert result.exit_code == 0
        output = json.loads(result.output)
        assert output["action"] == "requeued"
        assert output["reprocess_count"] == 2
        assert _json_payload(responses.calls) == {"confirm_overwrite": True}

    @responses.activate
    def test_cli_exits_nonzero_on_error(self, monkeypatch) -> None:
        monkeypatch.setenv("SATELLYTICS_API_TOKEN", "test-token")
        responses.post(
            "https://api.satellytics.eu/api/v1/admin/99/reprocess",
            json={"error": {"code": "INVALID_REQUEST_STATE", "message": "Not allowed"}},
            status=409,
        )

        result = _runner.invoke(app, ["admin", "reprocess", "--id", "99", "--confirm"])

        assert result.exit_code == 1
        output = json.loads(result.output)
        assert "error" in output
