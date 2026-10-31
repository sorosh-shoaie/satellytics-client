"""Tests for :class:`SatellyticsClient` construction and URL building."""

from __future__ import annotations

import pytest
import responses
from satellytics.exceptions import SatellyticsAuthError
from satellytics.client import SATELLYTICS_BASE_URL, SatellyticsClient


@pytest.fixture
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove Satellytics-specific environment variables for a test."""
    for name in (
        "SATELLYTICS_BASE_URL",
        "SATELLYTICS_API_TOKEN",
        "SATELLYTICS_EMAIL",
        "SATELLYTICS_PASSWORD",
    ):
        monkeypatch.delenv(name, raising=False)


class TestBaseUrl:
    """Tests for the base URL resolution logic of SatellyticsClient."""

    def test_SATELLYTICS_BASE_URL_when_no_env(self, clean_env: None) -> None:
        """The default base URL is used when no environment variable is set."""
        client = SatellyticsClient()
        assert client.base_url == SATELLYTICS_BASE_URL.rstrip("/")

    def test_explicit_base_url_wins_over_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SATELLYTICS_BASE_URL", "https://env.example.com/")
        client = SatellyticsClient(base_url="https://explicit.example.com/api/")
        assert client.base_url == "https://explicit.example.com/api"

    def test_env_base_url_is_used_and_trailing_slash_stripped(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(
            "SATELLYTICS_BASE_URL", "https://staging.example.com/api/v1///"
        )
        client = SatellyticsClient()
        assert client.base_url == "https://staging.example.com/api/v1"


class TestTokenResolution:
    def test_explicit_token_wins_over_api_key_and_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SATELLYTICS_API_TOKEN", "env-token")
        client = SatellyticsClient(token="explicit-token", api_key="sat_api_key")
        assert client._token == "explicit-token"

    def test_api_key_is_used_when_no_token(self, clean_env: None) -> None:
        client = SatellyticsClient(api_key="sat_api_key")
        assert client._token == "sat_api_key"

    def test_env_token_is_used_when_no_explicit_credentials(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SATELLYTICS_API_TOKEN", "env-token")
        client = SatellyticsClient()
        assert client._token == "env-token"

    def test_no_token_when_no_credentials(self, clean_env: None) -> None:
        client = SatellyticsClient()
        assert client._token is None


class TestEmailPasswordResolution:
    def test_explicit_email_and_password_win_over_env(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SATELLYTICS_EMAIL", "env@example.com")
        monkeypatch.setenv("SATELLYTICS_PASSWORD", "env-pass")
        client = SatellyticsClient(
            email="explicit@example.com", password="explicit-pass"
        )
        assert client._email == "explicit@example.com"
        assert client._password == "explicit-pass"

    def test_env_email_and_password_are_used(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SATELLYTICS_EMAIL", "env@example.com")
        monkeypatch.setenv("SATELLYTICS_PASSWORD", "env-pass")
        client = SatellyticsClient()
        assert client._email == "env@example.com"
        assert client._password == "env-pass"

    def test_no_email_or_password_by_default(self, clean_env: None) -> None:
        client = SatellyticsClient()
        assert client._email is None
        assert client._password is None


class TestBuildUrl:
    def test_path_with_leading_slash(self, clean_env: None) -> None:
        client = SatellyticsClient(base_url="https://example.com/api")
        assert client._build_url("/requests/") == "https://example.com/api/requests/"

    def test_path_without_leading_slash(self, clean_env: None) -> None:
        client = SatellyticsClient(base_url="https://example.com/api")
        assert client._build_url("requests") == "https://example.com/api/requests"

    def test_empty_path_returns_base_url(self, clean_env: None) -> None:
        client = SatellyticsClient(base_url="https://example.com/api")
        assert client._build_url("") == "https://example.com/api"


class TestEnsureToken:
    def test_does_not_login_when_token_already_set(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = SatellyticsClient(token="existing-token")

        def _fail_login(*args: object, **kwargs: object) -> None:
            raise AssertionError("login() should not be called")

        monkeypatch.setattr(client, "login", _fail_login)
        client._ensure_token()
        assert client._token == "existing-token"

    def test_does_nothing_without_token_or_credentials(self, clean_env: None) -> None:
        client = SatellyticsClient()
        client._ensure_token()
        assert client._token is None
        assert client._email is None
        assert client._password is None

    def test_login_is_called_with_email_and_password(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        client = SatellyticsClient(email="a@example.com", password="secret")

        calls: list[tuple[str, str]] = []

        def _fake_login(email: str, password: str) -> dict[str, str]:
            calls.append((email, password))
            client._token = "token-from-login"
            return {"token": "token-from-login"}

        monkeypatch.setattr(client, "login", _fake_login)
        client._ensure_token()

        assert calls == [("a@example.com", "secret")]
        assert client._token == "token-from-login"


class TestGetCurrentUserWithoutCredentials:
    @responses.activate
    def test_raises_auth_error_for_401(self, clean_env: None) -> None:
        responses.get(
            "https://example.test/api/users/me",
            json={
                "error": {
                    "code": "unauthorized",
                    "message": "Login required",
                }
            },
            status=401,
        )

        client = SatellyticsClient(base_url="https://example.test/api")

        with pytest.raises(SatellyticsAuthError) as excinfo:
            client.get_current_user()

        assert excinfo.value.code == "unauthorized"
        assert excinfo.value.message == "Login required"
        assert excinfo.value.status_code == 401
