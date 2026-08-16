"""Tests for admin-only endpoints."""

from __future__ import annotations

import json

import responses

from satellytics.client import SatellyticsClient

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
