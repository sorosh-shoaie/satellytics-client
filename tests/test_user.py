"""Tests for user-related endpoints."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
import responses

from satellytics.client import SatellyticsClient
from satellytics.exceptions import SatellyticsAuthError
from satellytics.models import User

BASE_URL = "https://example.test/api"


def _json_payload(calls: list[object], index: int = 0) -> dict[str, object]:
    """Return the JSON body sent by the ``index``-th mocked request."""
    return json.loads(calls[index].request.body)  # type: ignore[attr-defined]


def _user_payload(**overrides: object) -> dict[str, object]:
    """Return a representative User API payload."""
    payload: dict[str, object] = {
        "id": 1,
        "email": "user@example.com",
        "created_at": "2024-01-15T10:30:00Z",
        "role": "user",
        "total_explorations": 5,
        "notify_on_approval": True,
    }
    payload.update(overrides)
    return payload


class TestGetCurrentUser:
    @responses.activate
    def test_parses_user_dataclass(self) -> None:
        responses.get(
            f"{BASE_URL}/users/me",
            json=_user_payload(),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.get_current_user()

        assert isinstance(result, User)
        assert result.id == 1
        assert result.email == "user@example.com"
        assert result.role == "user"
        assert result.total_explorations == 5
        assert result.notify_on_approval is True
        assert result.created_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )

    @responses.activate
    def test_parses_user_with_only_required_fields(self) -> None:
        responses.get(
            f"{BASE_URL}/users/me",
            json={
                "id": 1,
                "email": "user@example.com",
                "created_at": "2024-01-15T10:30:00Z",
            },
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.get_current_user()

        assert isinstance(result, User)
        assert result.role == "user"  # default
        assert result.total_explorations == 0  # default
        assert result.notify_on_approval is True  # default

    @responses.activate
    def test_get_current_user_without_credentials_raises_auth_error(self) -> None:
        responses.get(
            f"{BASE_URL}/users/me",
            json={
                "error": {
                    "code": "unauthorized",
                    "message": "Login required",
                }
            },
            status=401,
        )

        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsAuthError) as excinfo:
            client.get_current_user()

        assert excinfo.value.code == "unauthorized"
        assert excinfo.value.message == "Login required"
        assert excinfo.value.status_code == 401


class TestUpdateSettings:
    @responses.activate
    def test_update_settings_patches_with_boolean_body(self) -> None:
        responses.patch(
            f"{BASE_URL}/users/me/settings",
            json={"ok": True},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.update_settings(True)

        assert result == {"ok": True}
        assert responses.calls[0].request.method == "PATCH"
        assert _json_payload(responses.calls) == {
            "notify_on_approval": True,
        }
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )

    @responses.activate
    def test_update_settings_accepts_false(self) -> None:
        responses.patch(
            f"{BASE_URL}/users/me/settings",
            json={"ok": True},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.update_settings(False)

        assert _json_payload(responses.calls) == {
            "notify_on_approval": False,
        }

    @responses.activate
    def test_update_settings_returns_text_for_non_json(self) -> None:
        responses.patch(
            f"{BASE_URL}/users/me/settings",
            body="ok",
            content_type="text/plain",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.update_settings(True)

        assert result == "ok"
