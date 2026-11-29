"""Tests for HTTP error mapping and exception construction."""

from __future__ import annotations

import pytest
import requests
import responses

from satellytics.client import SatellyticsClient
from satellytics.exceptions import (
    SatellyticsAuthError,
    SatellyticsError,
    SatellyticsNotFoundError,
    SatellyticsRateLimitError,
    SatellyticsServerError,
    SatellyticsValidationError,
)

BASE_URL = "https://example.test/api"


def _make_response(
    status_code: int,
    body: str | bytes = "",
    reason: str = "",
    content_type: str | None = None,
) -> requests.Response:
    """Build a minimal ``requests.Response`` for unit-testing error paths."""
    response = requests.Response()
    response.status_code = status_code
    response._content = body.encode("utf-8") if isinstance(body, str) else body
    response.reason = reason
    if content_type is not None:
        response.headers["Content-Type"] = content_type
    return response


class TestExceptionForStatus:
    @pytest.mark.parametrize(
        ("status_code", "expected"),
        [
            (401, SatellyticsAuthError),
            (429, SatellyticsRateLimitError),
            (404, SatellyticsNotFoundError),
            (400, SatellyticsValidationError),
            (422, SatellyticsValidationError),
            (500, SatellyticsServerError),
            (503, SatellyticsServerError),
            (599, SatellyticsServerError),
        ],
    )
    def test_maps_known_status_codes(
        self, status_code: int, expected: type[SatellyticsError]
    ) -> None:
        client = SatellyticsClient(base_url=BASE_URL)
        assert client._exception_for_status(status_code) is expected

    @pytest.mark.parametrize("status_code", [200, 201, 204, 301, 302, 418])
    def test_falls_back_to_base_error_for_unknown(self, status_code: int) -> None:
        client = SatellyticsClient(base_url=BASE_URL)
        assert client._exception_for_status(status_code) is SatellyticsError


class TestRaiseForStatus:
    def test_no_raise_for_success(self) -> None:
        response = _make_response(
            200,
            '{"ok": true}',
            content_type="application/json",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        client._raise_for_status(response)

    def test_raises_auth_error_for_401(self) -> None:
        response = _make_response(
            401,
            '{"error": {"code": "invalid_token", "message": "Token expired"}}',
            content_type="application/json",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsAuthError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == "Token expired"
        assert excinfo.value.code == "invalid_token"
        assert excinfo.value.status_code == 401

    def test_extracts_code_and_message_from_error_payload(self) -> None:
        response = _make_response(
            422,
            '{"error": {"code": "validation_failed", "message": "Invalid date_from"}}',
            content_type="application/json",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsValidationError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == "Invalid date_from"
        assert excinfo.value.code == "validation_failed"
        assert excinfo.value.status_code == 422

    def test_falls_back_to_text_when_error_payload_missing(self) -> None:
        response = _make_response(
            404,
            "Not Found",
            reason="Not Found",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsNotFoundError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == "Not Found"
        assert excinfo.value.code is None

    def test_handles_json_without_error_key(self) -> None:
        body = '{"detail": "server exploded"}'
        response = _make_response(
            500,
            body,
            content_type="application/json",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsServerError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == "server exploded"
        assert excinfo.value.code is None

    def test_handles_error_key_not_a_dict(self) -> None:
        body = '{"error": "something went wrong"}'
        response = _make_response(
            422,
            body,
            content_type="application/json",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsValidationError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == body
        assert excinfo.value.code is None

    def test_handles_malformed_json_as_raw_text(self) -> None:
        response = _make_response(
            500,
            "Internal Server Error",
            reason="Internal Server Error",
        )
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsServerError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == "Internal Server Error"
        assert excinfo.value.code is None

    def test_unknown_status_uses_generic_error_with_fallback_message(
        self,
    ) -> None:
        response = _make_response(418)
        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsError) as excinfo:
            client._raise_for_status(response)

        assert excinfo.value.message == "Unknown error"
        assert excinfo.value.code is None
        assert excinfo.value.status_code == 418


class TestSatellyticsErrorStr:
    def test_str_includes_code_when_present(self) -> None:
        error = SatellyticsError("boom", code="E123")
        assert str(error) == "[E123] boom"

    def test_str_without_code(self) -> None:
        error = SatellyticsError("boom")
        assert str(error) == "boom"


class TestRawRequestErrorIntegration:
    @responses.activate
    def test_get_request_raises_auth_error(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/1",
            json={
                "error": {
                    "code": "unauthorized",
                    "message": "Login required",
                }
            },
            status=401,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="bad-token")

        with pytest.raises(SatellyticsAuthError) as excinfo:
            client.get_request(1)

        assert excinfo.value.code == "unauthorized"
        assert excinfo.value.message == "Login required"
        assert excinfo.value.status_code == 401

    @responses.activate
    def test_list_requests_raises_rate_limit_error(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/",
            json={
                "error": {
                    "code": "rate_limited",
                    "message": "Slow down",
                }
            },
            status=429,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")

        with pytest.raises(SatellyticsRateLimitError) as excinfo:
            client.list_requests()

        assert excinfo.value.code == "rate_limited"
        assert excinfo.value.message == "Slow down"
        assert excinfo.value.status_code == 429

    @responses.activate
    def test_create_request_raises_validation_error_for_422(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/",
            json={
                "error": {
                    "code": "invalid_payload",
                    "message": "date_from required",
                }
            },
            status=422,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")

        with pytest.raises(SatellyticsValidationError) as excinfo:
            client.create_request(
                purpose="p",
                area_of_interest=[],
                date_from="2024-01-01",
                date_to="2024-01-02",
                band=[],
            )

        assert excinfo.value.code == "invalid_payload"
        assert excinfo.value.message == "date_from required"
        assert excinfo.value.status_code == 422

    @responses.activate
    def test_raw_request_raises_server_error(self) -> None:
        responses.get(
            f"{BASE_URL}/users/me",
            body="Service unavailable",
            status=503,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")

        with pytest.raises(SatellyticsServerError) as excinfo:
            client.get_current_user()

        assert excinfo.value.code is None
        assert excinfo.value.message == "Service unavailable"
        assert excinfo.value.status_code == 503
