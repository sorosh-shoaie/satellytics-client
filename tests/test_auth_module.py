"""Tests for the standalone auth.py config/token storage helpers."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import satellytics.auth as auth_module


@pytest.fixture
def isolated_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Point auth.py's config path at an isolated temp directory."""
    config_dir = tmp_path / ".satellytics"
    config_path = config_dir / "config.json"

    # Create the directory so tests can write a config file directly
    # without having to call save_config() first.
    config_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(auth_module, "CONFIG_DIR", config_dir)
    monkeypatch.setattr(auth_module, "CONFIG_PATH", config_path)

    return config_dir, config_path


class TestLoadConfig:
    def test_missing_file_returns_empty_dict(self, isolated_config) -> None:
        assert auth_module.load_config() == {}

    def test_invalid_json_returns_empty_dict(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text("{not valid json", encoding="utf-8")

        assert auth_module.load_config() == {}

    def test_non_dict_json_returns_empty_dict(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text("[1, 2, 3]", encoding="utf-8")

        assert auth_module.load_config() == {}

    def test_valid_json_dict_is_parsed(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text(
            json.dumps({"token": "abc", "email": "a@example.com"}),
            encoding="utf-8",
        )

        assert auth_module.load_config() == {
            "token": "abc",
            "email": "a@example.com",
        }


class TestSaveConfig:
    def test_save_config_creates_directory_and_writes_json(
        self, isolated_config
    ) -> None:
        config_dir, config_path = isolated_config

        auth_module.save_config({"token": "new-token"})

        assert config_dir.is_dir()
        assert config_path.exists()
        assert config_path.read_text(encoding="utf-8") == json.dumps(
            {"token": "new-token"}, indent=2
        )


class TestSaveToken:
    def test_save_token_round_trips_and_preserves_existing_keys(
        self, isolated_config
    ) -> None:
        _, config_path = isolated_config
        config_path.write_text(
            json.dumps({"email": "ops@example.com"}),
            encoding="utf-8",
        )

        auth_module.save_token("abc-123")

        saved = json.loads(config_path.read_text(encoding="utf-8"))
        assert saved == {"email": "ops@example.com", "token": "abc-123"}
        assert auth_module.load_token() == "abc-123"

    def test_save_token_creates_config_if_missing(self, isolated_config) -> None:
        auth_module.save_token("first-token")

        config = auth_module.load_config()
        assert config == {"token": "first-token"}
        assert auth_module.load_token() == "first-token"


class TestLoadToken:
    def test_missing_config_returns_none(self, isolated_config) -> None:
        assert auth_module.load_token() is None

    def test_missing_token_key_returns_none(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text(json.dumps({"email": "a@example.com"}))

        assert auth_module.load_token() is None

    def test_empty_string_token_returns_none(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text(json.dumps({"token": ""}))

        assert auth_module.load_token() is None

    def test_non_string_token_returns_none(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text(json.dumps({"token": 123}))

        assert auth_module.load_token() is None

    def test_valid_token_is_returned(self, isolated_config) -> None:
        _, config_path = isolated_config
        config_path.write_text(json.dumps({"token": "jwt-token"}))

        assert auth_module.load_token() == "jwt-token"
