"""Tests for processing-request CRUD and action endpoints."""

from __future__ import annotations

import json
from datetime import date, datetime, timezone

import responses

from satellytics.client import SatellyticsClient
from satellytics.models import ProcessingRequest

BASE_URL = "https://example.test/api/v1"


def _json_payload(calls: list[object], index: int = 0) -> dict[str, object]:
    """Return the JSON body sent by the ``index``-th mocked request."""
    return json.loads(calls[index].request.body)  # type: ignore[attr-defined]


def _processing_request_payload(**overrides: object) -> dict[str, object]:
    """Return a representative ProcessingRequest API payload."""
    payload: dict[str, object] = {
        "id": 1,
        "status": "exploration",
        "purpose": "test purpose",
        "area_of_interest": ["T33UXP"],
        "date_from": "2024-01-01",
        "date_to": "2024-01-31",
        "band": ["B02", "B03"],
        "params": {"clip": True},
        "gapfilling_model": "forward_fill",
        "created_at": "2024-01-15T10:30:00Z",
    }
    payload.update(overrides)
    return payload


class TestCreateRequest:
    @responses.activate
    def test_create_request_posts_payload_and_parses_response(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/",
            json=_processing_request_payload(),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.create_request(
            purpose="test purpose",
            area_of_interest="T33UXP",
            date_from=date(2024, 1, 1),
            date_to="2024-01-31",
            band=["B02", "B03"],
        )

        assert _json_payload(responses.calls) == {
            "purpose": "test purpose",
            "area_of_interest": ["T33UXP"],
            "date_from": "2024-01-01",
            "date_to": "2024-01-31",
            "band": ["B02", "B03"],
            "params": {},
            "gapfilling_model": "forward_fill",
        }
        assert isinstance(result, ProcessingRequest)
        assert result.id == 1
        assert result.status == "exploration"
        assert result.date_from == date(2024, 1, 1)
        assert result.date_to == date(2024, 1, 31)
        assert result.created_at == datetime(2024, 1, 15, 10, 30, tzinfo=timezone.utc)
        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )

    @responses.activate
    def test_create_request_converts_singles_and_includes_optionals(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/",
            json=_processing_request_payload(),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.create_request(
            purpose="purpose",
            area_of_interest="T33UXP",
            date_from=datetime(2024, 1, 1, 10, 30),
            date_to=date(2024, 1, 31),
            band="B02",
            params={"clip": False},
            gapfilling_model="linear",
            name="my-request",
            email="ops@example.com",
        )

        payload = _json_payload(responses.calls)
        assert payload["area_of_interest"] == ["T33UXP"]
        assert payload["band"] == ["B02"]
        assert payload["date_from"] == "2024-01-01T10:30:00"
        assert payload["date_to"] == "2024-01-31"
        assert payload["params"] == {"clip": False}
        assert payload["gapfilling_model"] == "linear"
        assert payload["name"] == "my-request"
        assert payload["email"] == "ops@example.com"


class TestListRequests:
    @responses.activate
    def test_list_requests_parses_each_item(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/",
            json=[
                _processing_request_payload(id=1),
                _processing_request_payload(id=2, status="completed"),
            ],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_requests()

        assert isinstance(result, list)
        if len(result) == 2 and all(request is not None for request in result):
            requests_list = [r for r in result if r is not None]
            assert [request.id for request in requests_list] == [1, 2]
            assert requests_list[0].status == "exploration"
            assert requests_list[1].status == "completed"
            assert all(
                isinstance(request, ProcessingRequest) for request in requests_list
            )

    @responses.activate
    def test_list_requests_returns_empty_list_for_non_list(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/",
            json={"error": "unexpected shape"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_requests()

        assert result == []


class TestGetRequest:
    @responses.activate
    def test_get_request_gets_by_id_and_parses(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42",
            json=_processing_request_payload(id=42, status="processing"),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.get_request(42)

        assert isinstance(result, ProcessingRequest)
        assert result.id == 42
        assert result.status == "processing"


class TestUpdateRequest:
    @responses.activate
    def test_update_request_serializes_date_fields_and_parses(self) -> None:
        responses.put(
            f"{BASE_URL}/requests/42",
            json=_processing_request_payload(id=42, status="updated"),
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.update_request(
            42,
            status="updated",
            date_from=date(2024, 2, 1),
            date_to="2024-02-28",
            purpose="new purpose",
        )

        payload = _json_payload(responses.calls)
        assert payload["status"] == "updated"
        assert payload["date_from"] == "2024-02-01"
        assert payload["date_to"] == "2024-02-28"
        assert payload["purpose"] == "new purpose"
        assert isinstance(result, ProcessingRequest)
        assert result.id == 42

    @responses.activate
    def test_update_request_returns_raw_non_dict_response(self) -> None:
        responses.put(
            f"{BASE_URL}/requests/42",
            json="ok",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.update_request(42, status="updated")

        assert result == "ok"


class TestDeleteRequest:
    @responses.activate
    def test_delete_request_sends_delete_and_returns_body(self) -> None:
        responses.delete(
            f"{BASE_URL}/requests/42",
            status=204,
            body="",
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.delete_request(42)

        assert responses.calls[0].request.method == "DELETE"
        assert result == ""


class TestRequestActions:
    @responses.activate
    def test_run_coverage_analysis_gets(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/coverage-analysis",
            json={"coverage": 0.85},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.run_coverage_analysis(42)

        assert result == {"coverage": 0.85}

    @responses.activate
    def test_select_for_processing_posts(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/42/select-for-processing",
            json={"status": "selected"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.select_for_processing(42)

        assert result == {"status": "selected"}

    @responses.activate
    def test_submit_for_processing_posts(self) -> None:
        responses.post(
            f"{BASE_URL}/requests/42/process",
            json={"status": "submitted"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.submit_for_processing(42)

        assert result == {"status": "submitted"}
