"""Tests for download and manifest endpoints."""

from __future__ import annotations

from datetime import date

import responses

from satellytics.client import SatellyticsClient

BASE_URL = "https://example.test/api"


class TestListAvailableFiles:
    @responses.activate
    def test_list_available_files_returns_raw_data(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/available-files",
            json=[{"file_date": "2024-01-01", "filename": "a.tif"}],
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.list_available_files(42)

        assert result == [{"file_date": "2024-01-01", "filename": "a.tif"}]


class TestDownloadManifest:
    @responses.activate
    def test_download_manifest_defaults_to_json(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download",
            json={"files": []},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.download_manifest(42)

        assert result == {"files": []}
        assert "format=json" in responses.calls[0].request.url

    @responses.activate
    def test_download_manifest_accepts_explicit_format(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download",
            json={"files": []},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.download_manifest(42, format="csv")

        assert "format=csv" in responses.calls[0].request.url

    @responses.activate
    def test_download_manifest_returns_text_for_non_json(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download",
            body="file1,file2\n",
            content_type="text/csv",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.download_manifest(42, format="csv")

        assert result == "file1,file2\n"


class TestDownloadFile:
    @responses.activate
    def test_download_file_writes_binary_content(self, tmp_path) -> None:
        body = b"riff\x00\x01\x02"
        responses.get(
            f"{BASE_URL}/requests/42/download/2024-03-04",
            body=body,
            content_type="application/octet-stream",
            status=200,
        )

        output = tmp_path / "file.tif"
        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.download_file(42, date(2024, 3, 4), output)

        assert result == str(output)
        assert output.read_bytes() == body

    @responses.activate
    def test_download_file_creates_missing_parent_directories(self, tmp_path) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download/2024-03-04",
            body=b"data",
            content_type="application/octet-stream",
            status=200,
        )

        output = tmp_path / "nested" / "sub" / "file.tif"
        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.download_file(42, "2024-03-04", output)

        assert output.exists()
        assert output.read_bytes() == b"data"

    @responses.activate
    def test_download_file_uses_raw_request_with_auth(self, tmp_path) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download/2024-03-04",
            body=b"data",
            content_type="application/octet-stream",
            status=200,
        )

        output = tmp_path / "file.tif"
        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.download_file(42, "2024-03-04", output)

        assert (
            responses.calls[0].request.headers["Authorization"] == "Bearer test-token"
        )


class TestGetDownloadUrl:
    @responses.activate
    def test_get_download_url_normalizes_date_and_returns_json(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download-url/2024-03-04",
            json={"url": "https://signed.example.com/file"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.get_download_url(42, date(2024, 3, 4))

        assert result == {"url": "https://signed.example.com/file"}

    @responses.activate
    def test_get_download_url_accepts_string_date(self) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download-url/2024-03-04",
            json={"url": "https://signed.example.com/file"},
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.get_download_url(42, "2024-03-04")

        assert result == {"url": "https://signed.example.com/file"}


class TestDownloadAll:
    @responses.activate
    def test_download_all_fetches_url_list_and_saves_files(self, tmp_path) -> None:
        url1 = "https://bucket.s3.amazonaws.com/files/2024-01-01.tif?sig=abc"
        url2 = "https://bucket.s3.amazonaws.com/files/2024-01-02.tif?sig=xyz"
        responses.get(
            f"{BASE_URL}/requests/42/download",
            body=f"{url1}\n{url2}\n",
            content_type="text/plain",
            status=200,
        )
        responses.get(url1, body=b"data1", status=200)
        responses.get(url2, body=b"data2", status=200)

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.download_all(42, output_dir=tmp_path, workers=2)

        assert sorted(result) == sorted(
            [str(tmp_path / "2024-01-01.tif"), str(tmp_path / "2024-01-02.tif")]
        )
        assert (tmp_path / "2024-01-01.tif").read_bytes() == b"data1"
        assert (tmp_path / "2024-01-02.tif").read_bytes() == b"data2"

    @responses.activate
    def test_download_all_requests_url_list_format(self, tmp_path) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download",
            body="",
            content_type="text/plain",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.download_all(42, output_dir=tmp_path)

        assert "format=url-list" in responses.calls[0].request.url

    @responses.activate
    def test_download_all_returns_empty_list_for_empty_manifest(self, tmp_path) -> None:
        responses.get(
            f"{BASE_URL}/requests/42/download",
            body="\n\n",
            content_type="text/plain",
            status=200,
        )

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        result = client.download_all(42, output_dir=tmp_path)

        assert result == []

    @responses.activate
    def test_download_all_creates_output_directory(self, tmp_path) -> None:
        url1 = "https://bucket.s3.amazonaws.com/files/file.tif?sig=abc"
        responses.get(
            f"{BASE_URL}/requests/42/download",
            body=url1,
            content_type="text/plain",
            status=200,
        )
        responses.get(url1, body=b"content", status=200)

        out = tmp_path / "new" / "nested"
        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        client.download_all(42, output_dir=out)

        assert out.exists()
        assert (out / "file.tif").read_bytes() == b"content"


class TestDownloadFileChunking:
    def test_download_file_iterates_multiple_chunks(
        self, tmp_path, monkeypatch
    ) -> None:
        class FakeResponse:
            headers: dict[str, str] = {}

            def iter_content(self, chunk_size: int):
                return iter([b"first-chunk", b"-second-", b"third"])

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        monkeypatch.setattr(
            client, "_raw_request", lambda *args, **kwargs: FakeResponse()
        )

        output = tmp_path / "multi.tif"
        result = client.download_file(42, "2024-03-04", output)

        assert result == str(output)
        assert output.read_bytes() == b"first-chunk-second-third"

    def test_download_file_skips_empty_chunks(self, tmp_path, monkeypatch) -> None:
        class FakeResponse:
            headers: dict[str, str] = {}

            def iter_content(self, chunk_size: int):
                return iter([b"before", b"", b"after"])

        client = SatellyticsClient(base_url=BASE_URL, token="test-token")
        monkeypatch.setattr(
            client, "_raw_request", lambda *args, **kwargs: FakeResponse()
        )

        output = tmp_path / "filtered.tif"
        client.download_file(42, "2024-03-04", output)

        assert output.read_bytes() == b"beforeafter"
