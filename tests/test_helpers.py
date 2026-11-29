"""Unit tests for pure helper functions in :mod:`satellytics.client`."""

from __future__ import annotations

from datetime import date, datetime, timezone

from satellytics.client import (
    _DATE_FIELDS,
    _DATETIME_FIELDS,
    _ensure_datetime_formatted,
    _from_dict,
    _normalize_iso,
    _parse_date,
    _parse_datetime,
)
from satellytics.models import (
    ApiKey,
    DownloadJob,
    DownloadJobFile,
    ProcessingRequest,
    User,
)

import pytest

# ---------------------------------------------------------------------------
# _normalize_iso
# ---------------------------------------------------------------------------


class TestNormalizeIso:
    def test_datetime(self) -> None:
        value = datetime(2024, 1, 15, 10, 30)
        assert _normalize_iso(value) == "2024-01-15T10:30:00"

    def test_timezone_aware_datetime(self) -> None:
        value = datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
        assert _normalize_iso(value) == "2024-01-15T10:30:00+00:00"

    def test_date(self) -> None:
        assert _normalize_iso(date(2024, 1, 15)) == "2024-01-15"

    def test_string_passthrough(self) -> None:
        assert _normalize_iso("2024-01-15") == "2024-01-15"

    def test_other_types_are_stringified(self) -> None:
        assert _normalize_iso(42) == "42"
        assert _normalize_iso(3.14) == "3.14"


# ---------------------------------------------------------------------------
# _parse_datetime
# ---------------------------------------------------------------------------


class TestParseDatetime:
    def test_iso_string_naive(self) -> None:
        assert _parse_datetime("2024-01-15T10:30:00") == datetime(2024, 1, 15, 10, 30)

    def test_iso_string_with_utc_z_suffix(self) -> None:
        parsed = _parse_datetime("2024-01-15T10:30:00Z")
        assert parsed == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
        assert parsed.tzinfo is not None

    def test_iso_string_with_offset(self) -> None:
        parsed = _parse_datetime("2024-01-15T10:30:00+02:00")
        offset = parsed.utcoffset()
        assert offset is not None
        assert offset.total_seconds() == 7200
        assert parsed.replace(tzinfo=None) == datetime(2024, 1, 15, 10, 30)

    def test_datetime_instance_passthrough(self) -> None:
        value = datetime(2024, 1, 15, 10, 30)
        iso_string = value.isoformat()
        parsed = _parse_datetime(iso_string)
        assert parsed == value

    def test_datetime_object_is_returned_unchanged(self) -> None:
        value = datetime(2024, 1, 15, 10, 30)
        assert _parse_datetime(value) is value


# ---------------------------------------------------------------------------
# _parse_date
# ---------------------------------------------------------------------------


class TestParseDate:
    def test_iso_string(self) -> None:
        assert _parse_date("2024-01-15") == date(2024, 1, 15)

    def test_date_instance_passthrough(self) -> None:
        value = date(2024, 1, 15)
        iso_string = value.isoformat()
        parsed = _parse_datetime(iso_string)
        assert parsed.date() == value

    def test_date_object_is_returned_unchanged(self) -> None:
        value = date(2024, 1, 15)
        assert _parse_date(value) is value

    def test_datetime_instance_raises_value_error(self) -> None:
        # _parse_date deliberately returns date objects unchanged, but a
        # datetime is not a date (and must not be silently converted).
        with pytest.raises(ValueError):
            _parse_date(datetime(2024, 1, 15, 10, 30))


# ---------------------------------------------------------------------------
# _from_dict
# ---------------------------------------------------------------------------


class TestFromDict:
    def test_none_returns_none(self) -> None:
        assert _from_dict(User, None) is None

    def test_non_dict_passthrough(self) -> None:
        assert _from_dict(User, "hello") == "hello"

    def test_unknown_keys_are_ignored(self) -> None:
        user = _from_dict(
            User,
            {
                "id": 1,
                "email": "a@example.com",
                "created_at": "2024-01-15T10:30:00Z",
                "not_a_real_field": "should be dropped",
            },
        )
        assert user == User(
            id=1,
            email="a@example.com",
            created_at=datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc),
        )
        assert not hasattr(user, "not_a_real_field")

    def test_datetime_fields_are_parsed(self) -> None:
        user = _from_dict(
            User,
            {
                "id": 1,
                "email": "a@example.com",
                "created_at": "2024-01-15T10:30:00Z",
            },
        )
        assert user.created_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)

    def test_none_datetime_field_stays_none(self) -> None:
        api_key = _from_dict(
            ApiKey,
            {
                "id": 1,
                "name": "test-key",
                "key_prefix": "sat_abc",
                "created_at": None,
                "api_key": "full-key",
            },
        )
        assert api_key.created_at is None

    def test_date_fields_are_parsed(self) -> None:
        request = _from_dict(
            ProcessingRequest,
            {
                "id": 1,
                "status": "exploration",
                "purpose": "test",
                "area_of_interest": ["tile1"],
                "date_from": "2024-01-01",
                "date_to": "2024-12-31",
                "band": ["B08"],
                "params": {"scale": 10},
                "gapfilling_model": "forward_fill",
                "created_at": "2024-01-01T00:00:00Z",
                "completed_at": None,
            },
        )
        assert isinstance(request.date_from, date)
        assert request.date_from == date(2024, 1, 1)
        assert request.date_to == date(2024, 12, 31)
        assert request.completed_at is None

    def test_files_defaults_to_empty_list(self) -> None:
        job = _from_dict(
            DownloadJob,
            {
                "id": 1,
                "request_id": 2,
                "status": "pending",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T01:00:00Z",
            },
        )
        assert job.files == []

    def test_nested_files_are_parsed(self) -> None:
        job = _from_dict(
            DownloadJob,
            {
                "id": 1,
                "request_id": 2,
                "status": "completed",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T01:00:00Z",
                "date_from": "2024-01-01",
                "date_to": None,
                "files": [
                    {
                        "file_date": "2024-01-15",
                        "filename": "file.tif",
                        "size_mb": 1.5,
                        "status": "downloaded",
                        "error": None,
                    }
                ],
            },
        )
        assert len(job.files) == 1
        file = job.files[0]
        assert isinstance(file, DownloadJobFile)
        assert file.file_date == date(2024, 1, 15)
        assert file.filename == "file.tif"
        assert file.size_mb == 1.5
        assert file.status == "downloaded"
        assert file.error is None

    def test_non_dict_file_entries_pass_through(self) -> None:
        sentinel = object()
        job = _from_dict(
            DownloadJob,
            {
                "id": 1,
                "request_id": 2,
                "status": "pending",
                "created_at": "2024-01-01T00:00:00Z",
                "updated_at": "2024-01-01T01:00:00Z",
                "files": [sentinel],
            },
        )
        assert job.files == [sentinel]

    def test_non_dataclass_cls_raises_type_error(self) -> None:
        with pytest.raises(TypeError, match="must be a dataclass"):
            _from_dict(int, {"anything": 1})


# ---------------------------------------------------------------------------
# _ensure_datetime_formatted
# ---------------------------------------------------------------------------


class TestEnsureDatetimeFormatted:
    def test_date_fields_are_normalized(self) -> None:
        result = _ensure_datetime_formatted(
            {"date_from": date(2024, 1, 1), "date_to": "2024-12-31"}
        )
        assert result == {"date_from": "2024-01-01", "date_to": "2024-12-31"}

    def test_datetime_fields_are_normalized(self) -> None:
        result = _ensure_datetime_formatted(
            {"created_at": datetime(2024, 1, 15, 10, 30), "unknown": 1}
        )
        assert result["created_at"] == "2024-01-15T10:30:00"
        assert result["unknown"] == 1

    def test_none_date_field_stays_none(self) -> None:
        result = _ensure_datetime_formatted({"date_from": None})
        assert result == {"date_from": None}

    def test_unknown_keys_are_untouched(self) -> None:
        original = {"purpose": "test", "band": ["B08"], "nested": {"a": 1}}
        result = _ensure_datetime_formatted(original)
        assert result == original

    def test_date_valued_unknown_key_is_normalized(self) -> None:
        result = _ensure_datetime_formatted({"picked_at": date(2024, 2, 3)})
        assert result == {"picked_at": "2024-02-03"}

    def test_datetime_valued_unknown_key_is_normalized(self) -> None:
        result = _ensure_datetime_formatted(
            {"picked_at": datetime(2024, 2, 3, 4, 5, 6)}
        )
        assert result == {"picked_at": "2024-02-03T04:05:06"}

    def test_private_set_tests_guard_against_field_drift(self) -> None:
        # If someone renames a field in models.py without updating the
        # client's parsing metadata, these sanity checks will fail.
        assert "created_at" in _DATETIME_FIELDS
        assert "updated_at" in _DATETIME_FIELDS
        assert "completed_at" in _DATETIME_FIELDS
        assert "date_from" in _DATE_FIELDS
        assert "date_to" in _DATE_FIELDS
        assert "file_date" in _DATE_FIELDS

    def test_nested_list_values_are_not_normalized(self) -> None:
        """Document that formatting is shallow — only top-level values."""
        dt = datetime(2024, 2, 3, 4, 5, 6)
        result = _ensure_datetime_formatted({"dates": [dt]})
        assert result == {"dates": [dt]}
        assert result["dates"][0] is dt
