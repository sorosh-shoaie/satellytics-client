"""Tests for API-key management endpoints."""

from __future__ import annotations

from datetime import datetime, timezone

import responses

from satellytics.client import SatellyticsClient
from satellytics.models import ApiKey

BASE_URL = "https://example.test/api"


def _api_key_payload(**overrides: object) -> dict[str, object]:
    """Return a representative ApiKey API payload."""
    payload: dict[str, object] = {
        "id": 1,
        "name": "my-pipeline-key",
        "key_prefix": "sat_abc123",
        "created_at": "2024-01-15T10:30:00Z",
        "api_key": "sat_full_key_value",
    }
    payload.update(overrides)
    return payload


class TestCreateApiKey:
    @responses.activate
    def test_create_api_key_posts_and_parses_response(self) -> None:
        responses.post(
            f"{BASE_URL}/api-keys/",
            json=_api_key_payload(),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.create_api_key(name="my-pipeline-key")

        assert responses.calls[0].request.method == "POST"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )
        assert isinstance(result, ApiKey)
        assert result.id == 1
        assert result.name == "my-pipeline-key"
        assert result.key_prefix == "sat_abc123"
        assert result.created_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
        assert result.api_key == "sat_full_key_value"

    @responses.activate
    def test_create_api_key_sends_name_in_body(self) -> None:
        responses.post(
            f"{BASE_URL}/api-keys/",
            json=_api_key_payload(),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.create_api_key(name="my-pipeline-key")

        import json

        body = json.loads(responses.calls[0].request.body)
        assert body == {"name": "my-pipeline-key"}

    @responses.activate
    def test_create_api_key_handles_missing_api_key_field(self) -> None:
        payload = _api_key_payload()
        del payload["api_key"]
        responses.post(
            f"{BASE_URL}/api-keys/",
            json=payload,
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.create_api_key(name="my-pipeline-key")

        assert isinstance(result, ApiKey)
        assert result.api_key is None
        assert result.key_prefix == "sat_abc123"


class TestListApiKeys:
    @responses.activate
    def test_list_api_keys_parses_each_item(self) -> None:
        responses.get(
            f"{BASE_URL}/api-keys/",
            json=[
                _api_key_payload(id=1, api_key=None),
                _api_key_payload(id=2, key_prefix="sat_def456", api_key=None),
            ],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_api_keys()

        assert isinstance(result, list)
        assert all(isinstance(item, ApiKey) for item in result if item is not None)

        api_keys = [item for item in result if item is not None]
        assert [key.id for key in api_keys] == [1, 2]
        assert [key.key_prefix for key in api_keys] == ["sat_abc123", "sat_def456"]
        assert all(key.api_key is None for key in api_keys)
        assert all(
            key.created_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
            for key in api_keys
        )

    @responses.activate
    def test_list_api_keys_returns_empty_list_for_non_list_response(self) -> None:
        responses.get(
            f"{BASE_URL}/api-keys/",
            json={"error": "unexpected shape"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_api_keys()

        assert result == []

    @responses.activate
    def test_list_api_keys_sends_get_with_auth(self) -> None:
        responses.get(
            f"{BASE_URL}/api-keys/",
            json=[],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.list_api_keys()

        assert responses.calls[0].request.method == "GET"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )


class TestRevokeApiKey:
    @responses.activate
    def test_revoke_api_key_sends_delete_and_returns_body(self) -> None:
        responses.delete(
            f"{BASE_URL}/api-keys/42",
            json={"success": True},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.revoke_api_key(42)

        assert responses.calls[0].request.method == "DELETE"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )
        assert result == {"success": True}

    @responses.activate
    def test_revoke_api_key_returns_text_for_non_json_response(self) -> None:
        responses.delete(
            f"{BASE_URL}/api-keys/7",
            body="",
            content_type="text/plain",
            status=204,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.revoke_api_key(7)

        assert result == ""
