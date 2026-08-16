"""Tests for download-job creation, retrieval, listing, and polling."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
import responses

from satellytics.client import SatellyticsClient
from satellytics.exceptions import SatellyticsError
from satellytics.models import DownloadJob

BASE_URL = "https://example.test/api"


def _json_payload(calls: list[object], index: int = 0) -> dict[str, object]:
    """Return the JSON body sent by the ``index``-th mocked request."""
    return json.loads(calls[index].request.body)  # type: ignore[attr-defined]


def _download_job_payload(**overrides: object) -> dict[str, object]:
    """Return a representative DownloadJob API payload."""
    payload: dict[str, object] = {
        "id": 1,
        "request_id": 42,
        "status": "pending",
        "created_at": "2024-01-15T10:30:00Z",
        "updated_at": "2024-01-15T11:00:00Z",
        "files": [],
    }
    payload.update(overrides)
    return payload


class TestCreateDownloadJob:
    @responses.activate
    def test_create_download_job_defaults_to_empty_payload(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/42/download-jobs",
            json=_download_job_payload(),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.create_download_job(42)

        assert _json_payload(responses.calls) == {}
        assert responses.calls[0].request.method == "POST"
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )
        assert isinstance(result, DownloadJob)
        assert result.id == 1
        assert result.request_id == 42
        assert result.status == "pending"
        assert result.files == []

    @responses.activate
    def test_create_download_job_includes_only_provided_fields(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/42/download-jobs",
            json=_download_job_payload(
                date_from="2024-01-01",
                date_to="2024-12-31",
                filenames=["a.tif", "b.tif"],
            ),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.create_download_job(
            42,
            date_from=date(2024, 1, 1),
            date_to="2024-12-31",
            filenames=["a.tif", "b.tif"],
        )

        assert _json_payload(responses.calls) == {
            "date_from": "2024-01-01",
            "date_to": "2024-12-31",
            "filenames": ["a.tif", "b.tif"],
        }


class TestGetDownloadJob:
    @responses.activate
    def test_get_download_job_parses_response(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download-jobs/7",
            json=_download_job_payload(id=7, status="running"),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.get_download_job(42, 7)

        assert isinstance(result, DownloadJob)
        assert result.id == 7
        assert result.request_id == 42
        assert result.status == "running"
        assert result.created_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
        assert result.updated_at == datetime(2024, 1, 15, 11, 0, tzinfo=timezone.utc)
        assert result.files == []


class TestListDownloadJobs:
    @responses.activate
    def test_list_download_jobs_parses_each_item(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download-jobs",
            json=[
                _download_job_payload(id=1, status="pending"),
                _download_job_payload(id=2, status="completed"),
            ],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_download_jobs(42)

        assert isinstance(result, list)
        assert all(isinstance(job, DownloadJob) for job in result if job is not None)

        jobs = [job for job in result if job is not None]
        assert [job.id for job in jobs] == [1, 2]
        assert [job.status for job in jobs] == ["pending", "completed"]

    @responses.activate
    def test_list_download_jobs_returns_empty_list_for_non_list(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download-jobs",
            json={"error": "unexpected shape"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_download_jobs(42)

        assert result == []


class TestWaitForDownloadJob:
    @pytest.mark.parametrize("status", ["completed", "failed", "completed_with_errors"])
    def test_returns_immediately_for_terminal_status(
        self, monkeypatch: pytest.MonkeyPatch, status: str
    ) -> None:
        monkeypatch.setattr(
            "satellytics.client.time.sleep",
            lambda _: pytest.fail("sleep() should not be called"),
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        job = SimpleNamespace(status=status)
        monkeypatch.setattr(client, "get_download_job", lambda request_id, job_id: job)

        assert client.wait_for_download_job(42, 7, poll_interval=0.01) is job

    def test_polls_until_terminal(self, monkeypatch: pytest.MonkeyPatch) -> None:
        sleep_calls: list[float] = []
        monkeypatch.setattr("satellytics.client.time.sleep", sleep_calls.append)

        pending = SimpleNamespace(status="pending")
        running = SimpleNamespace(status="running")
        completed = SimpleNamespace(status="completed")

        statuses = iter([pending, running, completed])

        def fake_get_job(request_id: int, job_id: int) -> SimpleNamespace:
            return next(statuses, completed)

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        monkeypatch.setattr(client, "get_download_job", fake_get_job)

        result = client.wait_for_download_job(42, 7, poll_interval=0.01)

        assert result is completed
        assert sleep_calls == [0.01, 0.01]

    def test_poll_interval_respected(self, monkeypatch: pytest.MonkeyPatch) -> None:
        pending = SimpleNamespace(status="pending")
        completed = SimpleNamespace(status="completed")
        statuses = iter([pending, completed])

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        monkeypatch.setattr(
            client,
            "get_download_job",
            lambda request_id, job_id: next(statuses, completed),
        )

        sleep_calls: list[float] = []
        monkeypatch.setattr("satellytics.client.time.sleep", sleep_calls.append)

        result = client.wait_for_download_job(42, 7, poll_interval=2.5)

        assert result is completed
        assert sleep_calls == [2.5]

    def test_times_out_when_timeout_reached(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        pending = SimpleNamespace(status="pending")

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        monkeypatch.setattr(
            client, "get_download_job", lambda request_id, job_id: pending
        )

        times = iter([0.0, 5.0])
        monkeypatch.setattr("satellytics.client.time.monotonic", lambda: next(times))
        monkeypatch.setattr("satellytics.client.time.sleep", lambda _: None)

        with pytest.raises(
            SatellyticsError,
            match=r"Timed out waiting for download job 7 to finish",
        ):
            client.wait_for_download_job(42, 7, poll_interval=0.01, timeout=5)

    def test_raises_when_job_not_found(self, monkeypatch: pytest.MonkeyPatch) -> None:
        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        monkeypatch.setattr(client, "get_download_job", lambda request_id, job_id: None)

        with pytest.raises(SatellyticsError, match=r"Download job 7 not found"):
            client.wait_for_download_job(42, 7)
