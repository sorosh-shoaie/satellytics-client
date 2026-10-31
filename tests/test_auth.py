"""Tests for auth and email-verification endpoints."""

from __future__ import annotations

import json

import pytest
import responses
import requests

from satellytics.client import SatellyticsClient, SatellyticsAuthError

BASE_URL = "https://example.test/api"


def _json_payload(calls: list[object], index: int = 0) -> dict[str, object]:
    """Return the JSON body sent by the ``index``-th mocked request."""
    return json.loads(calls[index].request.body)  # type: ignore[attr-defined]


class TestLogin:
    @responses.activate
    def test_login_posts_credentials_and_discards_password(self) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json={"token": "jwt-token"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL)
        data = client.login("user@example.com", "secret")

        assert data == {"token": "jwt-token"}
        assert client._token == "jwt-token"
        assert client._email == "user@example.com"
        # The password is intentionally discarded after login so the client
        # cannot re-authenticate on the user's behalf.
        assert client._password is None
        assert _json_payload(responses.calls) == {
            "email": "user@example.com",
            "password": "secret",
        }

    @pytest.mark.parametrize(
        ("payload"),
        [
            {"token": "abc"},
            {"access_token": "abc"},
            {"accessToken": "abc"},
        ],
    )
    @responses.activate
    def test_login_recognizes_token_field_variants(
        self, payload: dict[str, str]
    ) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json=payload,
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL)
        client.login("user@example.com", "secret")

        assert client._token == "abc"

    @responses.activate
    def test_login_without_token_in_response_keeps_existing_token(
        self,
    ) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json={"message": "ok"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="old-token")
        data = client.login("user@example.com", "secret")

        assert data == {"message": "ok"}
        assert client._token == "old-token"

    @responses.activate
    def test_login_without_token_in_response_leaves_token_none(self) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json={"message": "ok"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL)
        client.login("user@example.com", "secret")

        assert client._token is None

    @responses.activate
    def test_login_with_text_response_returns_raw_text(self) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            body="plain text response",
            content_type="text/plain",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL)
        data = client.login("user@example.com", "secret")

        assert data == "plain text response"
        assert client._token is None
        assert "Authorization" not in responses.calls[0].request.headers


class TestSignup:
    @responses.activate
    def test_signup_posts_credentials(self) -> None:
        responses.post(
            f"{BASE_URL}/users/signup",
            json={"id": 1},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        data = client.signup("user@example.com", "secret", "beswarda")

        assert data == {"id": 1}
        assert _json_payload(responses.calls) == {
            "email": "user@example.com",
            "password": "secret",
            "name": "beswarda",
        }
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )

    @responses.activate
    def test_signup_without_token_auto_logs_in_first(self) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json={"token": "auto-token"},
            status=200,
        )
        responses.post(
            f"{BASE_URL}/users/signup",
            json={"id": 1},
            status=200,
        )

        client = SatellyticsClient(
            base_url=BASE_URL,
            email="user@example.com",
            password="secret",
        )
        data = client.signup("user@example.com", "secret", "beswarda")

        assert data == {"id": 1}
        assert client._token == "auto-token"
        assert len(responses.calls) == 2
        assert (
            responses.calls[1].request.headers["Authorization"] == "Bearer auto-token"
        )


class TestEmailVerification:
    @responses.activate
    def test_verify_email_posts_token(self) -> None:
        responses.post(
            f"{BASE_URL}/users/verify-email",
            json={"ok": True},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        data = client.verify_email("verification-token")

        assert data == {"ok": True}
        assert _json_payload(responses.calls) == {"token": "verification-token"}

    @responses.activate
    def test_resend_verification_posts_email(self) -> None:
        responses.post(
            f"{BASE_URL}/users/resend-verification",
            json={"ok": True},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        data = client.resend_verification("user@example.com")

        assert data == {"ok": True}
        assert _json_payload(responses.calls) == {"email": "user@example.com"}


class TestRawRequestHeaders:
    @responses.activate
    def test_authorization_header_added_when_token_present(self) -> None:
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
        client.get_current_user()

        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )

    @responses.activate
    def test_no_authorization_header_without_token(self) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json={"token": "token"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL)
        client.login("user@example.com", "secret")

        assert "Authorization" not in responses.calls[0].request.headers

    @responses.activate
    def test_content_type_header_added_for_json_payload(self) -> None:
        responses.post(
            f"{BASE_URL}/users/resend-verification",
            json={"ok": True},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.resend_verification("user@example.com")

        assert responses.calls[0].request.headers["Content-Type"] == "application/json"


class TestParseResponse:
    def test_json_content_type_returns_dict(self) -> None:
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        response._content = b'{"ok": true}'

        assert SatellyticsClient._parse_response(response) == {"ok": True}

    def test_non_json_content_type_returns_text(self) -> None:
        response = requests.Response()
        response.status_code = 200
        response.headers["Content-Type"] = "text/plain"
        response._content = b"plain text"

        assert SatellyticsClient._parse_response(response) == "plain text"

    def test_missing_content_type_returns_text(self) -> None:
        response = requests.Response()
        response.status_code = 200
        response._content = b"no content type"

        assert SatellyticsClient._parse_response(response) == "no content type"

    @responses.activate
    def test_login_propagates_error_response(self) -> None:
        responses.post(
            f"{BASE_URL}/auth/login",
            json={
                "error": {
                    "code": "invalid_credentials",
                    "message": "Wrong password",
                }
            },
            status=401,
        )

        client = SatellyticsClient(base_url=BASE_URL)

        with pytest.raises(SatellyticsAuthError) as excinfo:
            client.login("user@example.com", "wrong")

        assert client._token is None
        assert excinfo.value.code == "invalid_credentials"
        assert excinfo.value.message == "Wrong password"
        assert excinfo.value.status_code == 401
