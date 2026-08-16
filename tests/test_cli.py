"""Tests for the Typer CLI helpers and command wiring."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest
import responses
import typer

import satellytics.cli as cli
from satellytics.exceptions import SatellyticsError


@pytest.fixture
def isolated_cli_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point the CLI config path at an isolated temp directory."""
    config_dir = tmp_path / ".satellytics"
    config_path = config_dir / "config.json"

    # Create the directory so tests can write a config file directly
    # without having to call save_config() first.
    config_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(cli, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(cli, "CONFIG_PATH", config_path)

    return config_dir, config_path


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


# ---------------------------------------------------------------------------
# json_print
# ---------------------------------------------------------------------------


class TestJsonPrint:
    def test_pretty_prints_with_indent_2(self, capsys) -> None:
        cli.json_print({"a": 1})

        captured = capsys.readouterr()
        assert captured.out == '{\n  "a": 1\n}\n'

    def test_uses_default_str_for_datetimes(self, capsys) -> None:
        cli.json_print({"created_at": datetime(2024, 1, 15, 10, 30)})

        captured = capsys.readouterr()
        assert "2024-01-15T10:30:00" in captured.out


# ---------------------------------------------------------------------------
# _as_json
# ---------------------------------------------------------------------------


class TestAsJson:
    def test_recursively_converts_dataclasses(self) -> None:
        @dataclass
        class Inner:
            value: int

        @dataclass
        class Outer:
            name: str
            inner: Inner
            items: list[Inner]

        value = Outer(
            name="test",
            inner=Inner(1),
            items=[Inner(2), Inner(3)],
        )

        result = cli._as_json(value)

        assert result == {
            "name": "test",
            "inner": {"value": 1},
            "items": [{"value": 2}, {"value": 3}],
        }

    def test_handles_lists_and_dicts(self) -> None:
        @dataclass
        class Point:
            x: int
            y: int

        value = {
            "points": [Point(1, 2), Point(3, 4)],
            "metadata": {"source": "test"},
        }

        result = cli._as_json(value)

        assert result == {
            "points": [{"x": 1, "y": 2}, {"x": 3, "y": 4}],
            "metadata": {"source": "test"},
        }

    def test_passthrough_for_plain_values(self) -> None:
        assert cli._as_json(42) == 42
        assert cli._as_json("hello") == "hello"
        assert cli._as_json([1, 2, 3]) == [1, 2, 3]


# ---------------------------------------------------------------------------
# _run_and_print
# ---------------------------------------------------------------------------


class TestRunAndPrint:
    def test_prints_result_json_on_success(self, capsys) -> None:
        cli._run_and_print(lambda: {"ok": True})

        captured = capsys.readouterr()
        assert json.loads(captured.out) == {"ok": True}

    def test_prints_error_json_and_exits_1_on_error(self, capsys) -> None:
        def _fail() -> None:
            raise SatellyticsError("boom", code="E123")

        with pytest.raises(typer.Exit) as excinfo:
            cli._run_and_print(_fail)

        assert excinfo.value.exit_code == 1

        captured = capsys.readouterr()
        error_payload = json.loads(captured.out)
        assert error_payload == {
            "error": {
                "code": "E123",
                "message": "boom",
            }
        }


# ---------------------------------------------------------------------------
# _get_config
# ---------------------------------------------------------------------------


class TestGetConfig:
    def test_returns_empty_dict_when_file_missing(self, isolated_cli_config) -> None:
        assert cli._get_config() == {}

    def test_returns_empty_dict_on_invalid_json(self, isolated_cli_config) -> None:
        _, config_path = isolated_cli_config
        config_path.write_text("{invalid json", encoding="utf-8")

        assert cli._get_config() == {}

    def test_returns_empty_dict_when_json_not_a_dict(self, isolated_cli_config) -> None:
        _, config_path = isolated_cli_config
        config_path.write_text("[1, 2, 3]", encoding="utf-8")

        assert cli._get_config() == {}

    def test_parses_valid_dict(self, isolated_cli_config) -> None:
        _, config_path = isolated_cli_config
        config_path.write_text(
            json.dumps({"token": "abc", "email": "a@example.com"}),
            encoding="utf-8",
        )

        assert cli._get_config() == {
            "token": "abc",
            "email": "a@example.com",
        }


# ---------------------------------------------------------------------------
# get_client
# ---------------------------------------------------------------------------


class TestGetClient:
    def test_env_token_preferred(self, clean_env, monkeypatch) -> None:
        monkeypatch.setenv("SATELLYTICS_API_TOKEN", "env-token")

        client = cli.get_client()

        assert client._token == "env-token"

    def test_email_password_fallback(self, clean_env, monkeypatch) -> None:
        monkeypatch.setenv("SATELLYTICS_EMAIL", "env@example.com")
        monkeypatch.setenv("SATELLYTICS_PASSWORD", "env-pass")

        client = cli.get_client()

        assert client._token is None
        assert client._email == "env@example.com"
        assert client._password == "env-pass"

    def test_config_token_fallback(
        self,
        clean_env,
        isolated_cli_config,
    ) -> None:
        _, config_path = isolated_cli_config
        config_path.write_text(json.dumps({"token": "config-token"}))

        client = cli.get_client()

        assert client._token == "config-token"

    def test_empty_client_when_nothing_set(
        self,
        clean_env,
        isolated_cli_config,
    ) -> None:
        client = cli.get_client()

        assert client._token is None
        assert client._email is None
        assert client._password is None


# ---------------------------------------------------------------------------
# login command
# ---------------------------------------------------------------------------


class TestLoginCommand:
    @responses.activate
    def test_login_persists_token_to_config(
        self,
        capsys,
        isolated_cli_config,
    ) -> None:
        base_url = "https://example.test/api"
        responses.post(
            f"{base_url}/auth/login",
            json={"token": "jwt-token"},
            status=200,
        )

        # The CLI creates its own SatellyticsClient with the default base
        # URL; we can still mock the login endpoint by matching that URL.
        # To keep the test hermetic, we monkeypatch SatellyticsClient in
        # the cli module to use our base_url.
        import satellytics.client

        real_client = satellytics.client.SatellyticsClient

        def _patched_client(**kwargs):
            return real_client(base_url=base_url, **kwargs)

        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(cli, "SatellyticsClient", _patched_client)

        cli.login(email="user@example.com", password="secret")

        captured = capsys.readouterr()
        # _run_and_print prints the login response JSON
        assert json.loads(captured.out) == {"token": "jwt-token"}

        _, config_path = isolated_cli_config
        saved_config = json.loads(config_path.read_text(encoding="utf-8"))
        assert saved_config == {"token": "jwt-token"}

        monkeypatch.undo()

    @responses.activate
    def test_login_does_not_write_config_when_token_missing(
        self,
        capsys,
        isolated_cli_config,
    ) -> None:
        base_url = "https://example.test/api"
        responses.post(
            f"{base_url}/auth/login",
            json={"message": "ok"},
            status=200,
        )

        import satellytics.client

        real_client = satellytics.client.SatellyticsClient

        def _patched_client(**kwargs):
            return real_client(base_url=base_url, **kwargs)

        monkeypatch = pytest.MonkeyPatch()
        monkeypatch.setattr(cli, "SatellyticsClient", _patched_client)

        cli.login(email="user@example.com", password="secret")

        captured = capsys.readouterr()
        assert json.loads(captured.out) == {"message": "ok"}

        _, config_path = isolated_cli_config
        assert not config_path.exists()

        monkeypatch.undo()
