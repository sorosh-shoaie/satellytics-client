"""HTTP client for the Satellytics API."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import fields, is_dataclass
from datetime import datetime, date
from pathlib import Path
from typing import Any, Callable, Type, TypeVar, overload
from urllib.parse import urlparse

import requests

from .exceptions import (
    SatellyticsAuthError,
    SatellyticsError,
    SatellyticsNotFoundError,
    SatellyticsRateLimitError,
    SatellyticsServerError,
    SatellyticsValidationError,
    SatellyticsConnectionError,
)
from .models import ApiKey, DownloadJob, DownloadJobFile, ProcessingRequest, User

T = TypeVar("T")

SATELLYTICS_BASE_URL = "https://api.satellytics.eu/api/v1/"
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}
CHUNK_SIZE = 8192

_DATETIME_FIELDS = {"created_at", "updated_at", "completed_at"}
_DATE_FIELDS = {"date_from", "date_to", "file_date"}


def _validate_base_url(url: str) -> str:
    """Reject anything that would send credentials in cleartext."""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.hostname:
        raise SatellyticsValidationError(f"Invalid base_url: {url!r}")
    host = parsed.hostname.lower()
    if parsed.scheme == "https":
        return url
    if parsed.scheme == "http" and host in _LOCAL_HOSTS:
        return url
    raise SatellyticsValidationError(
        f"base_url must use https:// (got {url!r}). "
        "Plain http:// is only permitted for localhost."
    )


def _normalize_iso(value: Any) -> str:
    """Convert date/datetime objects to their ISO string form."""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def _parse_datetime(value: str | datetime) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def _parse_date(value: str | date) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return date.fromisoformat(str(value))


@overload
def _from_dict(cls: Type[T], value: dict[Any, Any]) -> T: ...
@overload
def _from_dict(cls: Type[T], value: None) -> None: ...
@overload
def _from_dict(cls: Type[T], value: Any) -> Any: ...
def _from_dict(cls: Type[T], value: Any) -> Any:
    """

    Notes:
    -----
    When the API response is missing required model fields, or has unexpected types,
    cls(**kwargs) raises TypeError/ValueError. This converts those into your
    SatellyticsValidationError, so callers only need except SatellyticsError.
    """
    if not is_dataclass(cls):
        raise TypeError(f"{cls.__name__} must be a dataclass, got {cls}")
    if value is None:
        return None
    if not isinstance(value, dict):
        return value

    valid_fields = {f.name for f in fields(cls)}
    kwargs = {k: v for k, v in value.items() if k in valid_fields}
    if "files" in valid_fields:
        kwargs.setdefault("files", [])

    for name in list(kwargs):
        if name in _DATETIME_FIELDS and kwargs[name] is not None:
            kwargs[name] = _parse_datetime(kwargs[name])
        elif name in _DATE_FIELDS and kwargs[name] is not None:
            kwargs[name] = _parse_date(kwargs[name])

    if "files" in kwargs and isinstance(kwargs["files"], list):
        kwargs["files"] = [
            _from_dict(DownloadJobFile, item) if isinstance(item, dict) else item
            for item in kwargs["files"]
        ]

    try:
        return cls(**kwargs)
    except (TypeError, ValueError) as exc:
        raise SatellyticsValidationError(
            f"Failed to parse API response into {cls.__name__}"
        ) from exc


def _ensure_datetime_formatted(payload: dict) -> dict:
    """Convert any date/datetime values in a payload to ISO strings."""
    normalized = {}
    for key, value in payload.items():
        if key in _DATE_FIELDS | _DATETIME_FIELDS and value is not None:
            normalized[key] = _normalize_iso(value)
        elif isinstance(value, date):
            normalized[key] = _normalize_iso(value)
        else:
            normalized[key] = value
    return normalized


class SatellyticsClient:
    """Client for the Satellytics API.

    Parameters
    ----------
    base_url:
        API base URL. Defaults to ``SATELLYTICS_BASE_URL`` or the production URL.
    api_key:
        Permanent API key starting with ``sat_``. Used directly as a Bearer token.
    email / password:
        Credentials used to automatically call :meth:`login` on first request.
    token:
        An existing JWT or API token to use directly.
    """

    def __init__(
        self,
        base_url: str | None = None,
        api_key: str | None = None,
        email: str | None = None,
        password: str | None = None,
        token: str | None = None,
        timeout: float | tuple[float, float] | None = (10, 60),
    ) -> None:
        self.base_url = _validate_base_url(
            (
                base_url or os.getenv("SATELLYTICS_BASE_URL") or SATELLYTICS_BASE_URL
            ).rstrip("/")
        )
        self._token: str | None = token or api_key or os.getenv("SATELLYTICS_API_TOKEN")
        self._email: str | None = email or os.getenv("SATELLYTICS_EMAIL")
        self._password: str | None = password or os.getenv("SATELLYTICS_PASSWORD")
        self.timeout = timeout
        self._refresh_token: str | None = None

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------
    def _build_url(self, path: str) -> str:
        path = path.lstrip("/")
        return f"{self.base_url}/{path}" if path else self.base_url

    def _exception_for_status(self, status_code: int) -> type[SatellyticsError]:
        if status_code == 401:
            return SatellyticsAuthError
        if status_code == 429:
            return SatellyticsRateLimitError
        if status_code == 404:
            return SatellyticsNotFoundError
        if status_code in (400, 422):
            return SatellyticsValidationError
        if 500 <= status_code < 600:
            return SatellyticsServerError
        return SatellyticsError

    def _raise_for_status(self, response: requests.Response) -> None:
        if response.status_code < 400:
            return

        message = response.text or response.reason or "Unknown error"
        code: str | None = None
        try:
            payload = response.json()
            if isinstance(payload, dict):
                error = payload.get("error", {})
                if isinstance(error, dict):
                    code = error.get("code")
                    message = error.get("message", message)
                # FastAPI validation errors: {"detail": [{"msg": "...", ...}, ...]}
                detail = payload.get("detail")
                if detail and not error:
                    if isinstance(detail, list):
                        message = "; ".join(
                            d.get("msg", str(d)).split(":")[0].strip()
                            for d in detail
                            if isinstance(d, dict)
                        )
                    elif isinstance(detail, str):
                        message = detail
        except Exception:
            pass

        exc_cls = self._exception_for_status(response.status_code)
        raise exc_cls(message, code=code, status_code=response.status_code)

    def _raw_request(
        self, method: str, path: str, _retry: bool = True, **kwargs: Any
    ) -> requests.Response:
        """Send a request and return the raw ``requests.Response``.

        Any 4xx/5xx response is converted into the appropriate
        :class:`SatellyticsError` subclass.

        Notes:
        ----------
        Everything raising out of the client derives from SatellyticsError, so
        callers — including your CLI — only need one except SatellyticsError to
        avoid tracebacks.
        """
        url = self._build_url(path)
        headers = kwargs.pop("headers", {})
        kwargs.setdefault("timeout", self.timeout)
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        if kwargs.get("json") is not None:
            headers.setdefault("Content-Type", "application/json")

        try:
            response = requests.request(
                method=method,
                url=url,
                headers=headers,
                **kwargs,
            )
        except requests.exceptions.ConnectionError as exc:
            raise SatellyticsConnectionError(
                f"Could not connect to {self.base_url}"
            ) from exc
        except requests.exceptions.Timeout as exc:
            raise SatellyticsConnectionError(
                f"Request timed out while contacting {self.base_url}"
            ) from exc
        except requests.exceptions.SSLError as exc:
            raise SatellyticsConnectionError(
                f"SSL error while contacting {self.base_url}"
            ) from exc
        except requests.exceptions.RequestException as exc:
            raise SatellyticsConnectionError(
                f"Request failed while contacting {self.base_url}"
            ) from exc

        if response.status_code == 401 and _retry and self._refresh_token:
            # Close only when retrying: a failed refresh must fall through to
            # _raise_for_status(), which reads response.text. On a streamed
            # response that raises ValueError if the body was already closed.
            if self.refresh():
                response.close()
                return self._raw_request(method, path, _retry=False, **kwargs)

        self._raise_for_status(response)
        return response

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Send a request after ensuring we have a token and parse the body."""
        self._ensure_token()
        response = self._raw_request(method, path, **kwargs)
        return self._parse_response(response)

    def _ensure_token(self) -> None:
        if not self._token and self._email and self._password:
            self.login(self._email, self._password)

    @staticmethod
    def _parse_response(response: requests.Response) -> Any:
        """

        Notes:
        ---------
        response.json() raises ValueError on malformed JSON. Returning response.text
        keeps behavior consistent with _raise_for_status() instead of leaking traceback.
        """
        content_type = response.headers.get("content-type", "")
        if "application/json" in content_type:
            try:
                return response.json()
            except ValueError:
                return response.text
        return response.text

    # ------------------------------------------------------------------
    # Auth
    # ------------------------------------------------------------------
    def signup(self, email: str, password: str, name: str) -> Any:
        """Register a new user."""
        return self._request(
            "POST",
            "/users/signup",
            json={
                "email": email,
                "password": password,
                "name": name,
            },
        )

    def login(self, email: str, password: str) -> Any:
        """Log in and store the returned token for subsequent requests."""
        response = self._raw_request(
            "POST", "/auth/login", json={"email": email, "password": password}
        )
        data = self._parse_response(response)
        if isinstance(data, dict):
            token = (
                data.get("token") or data.get("access_token") or data.get("accessToken")
            )
            if token:
                self._token = token
        self._email = email
        # Retain nothing that could re-authenticate on the user's behalf.
        self._password = None
        # Optional: capture a refresh token if the API returns one.
        if isinstance(data, dict):
            refresh = data.get("refresh_token") or data.get("refreshToken")
            if refresh:
                self._refresh_token = refresh
        return data

    def verify_email(self, token: str) -> Any:
        """Verify a user email using a verification token."""
        return self._request("POST", "/users/verify-email", json={"token": token})

    def resend_verification(self, email: str) -> Any:
        """Request a new verification email."""
        return self._request(
            "POST", "/users/resend-verification", json={"email": email}
        )

    def request_password_reset(self, email: str) -> Any:
        """Request a password-reset email for the given address."""
        return self._request(
            "POST", "/auth/request-password-reset", json={"email": email}
        )

    # ------------------------------------------------------------------
    # User
    # ------------------------------------------------------------------
    def get_current_user(self) -> User | None:
        """Return the currently authenticated user."""
        data = self._request("GET", "/users/me")
        return _from_dict(User, data)

    def update_settings(self, notify_on_approval: bool) -> Any:
        """Update notification preference for the current user."""
        return self._request(
            "PATCH",
            "/users/me/settings",
            json={"notify_on_approval": notify_on_approval},
        )

    # ------------------------------------------------------------------
    # API Keys
    # ------------------------------------------------------------------
    def create_api_key(self, name: str) -> ApiKey | None:
        """Create a new API key and return it including the full key."""
        data = self._request("POST", "/api-keys/", json={"name": name})
        return _from_dict(ApiKey, data)

    def list_api_keys(self) -> list[ApiKey | None]:
        """List existing API keys for the current user."""
        data = self._request("GET", "/api-keys/")
        if isinstance(data, list):
            return [_from_dict(ApiKey, item) for item in data]
        return []

    def revoke_api_key(self, api_key_id: int) -> Any:
        """Revoke (delete) an API key by ID."""
        return self._request("DELETE", f"/api-keys/{api_key_id}")

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------
    def create_request(
        self,
        purpose: str,
        area_of_interest: Any,
        date_from: Any,
        date_to: Any,
        band: Any,
        params: dict | None = None,
        gapfilling_model: str = "forward_fill",
        name: str | None = None,
        email: str | None = None,
    ) -> ProcessingRequest | None:
        """Create a new processing request."""

        def _as_list(value: Any) -> list:
            if value is None:
                return []
            return value if isinstance(value, list) else [value]

        payload: dict[str, Any] = {
            "purpose": purpose,
            "area_of_interest": _as_list(area_of_interest),
            "date_from": _normalize_iso(date_from),
            "date_to": _normalize_iso(date_to),
            "band": _as_list(band),
            "params": params if params is not None else {},
            "gapfilling_model": gapfilling_model,
        }
        if name is not None:
            payload["name"] = name
        if email is not None:
            payload["email"] = email

        data = self._request("POST", "/requests/", json=payload)
        return _from_dict(ProcessingRequest, data)

    def list_requests(self) -> list[ProcessingRequest | None]:
        """List all processing requests for the current user."""
        data = self._request("GET", "/requests/")
        if isinstance(data, list):
            return [_from_dict(ProcessingRequest, item) for item in data]
        return []

    def get_request(self, request_id: int) -> ProcessingRequest | None:
        """Get a single processing request by ID."""
        data = self._request("GET", f"/requests/{request_id}")
        return _from_dict(ProcessingRequest, data)

    def update_request(self, request_id: int, **updates: Any) -> Any:
        """Update a processing request."""
        body = _ensure_datetime_formatted(updates)
        data = self._request("PUT", f"/requests/{request_id}", json=body)
        if isinstance(data, dict):
            return _from_dict(ProcessingRequest, data)
        return data

    def delete_request(self, request_id: int) -> Any:
        """Delete a processing request."""
        return self._request("DELETE", f"/requests/{request_id}")

    def run_coverage_analysis(
        self, request_id: int, timeout: float | tuple[float, float] | None = (10, 300)
    ) -> dict:
        """Run a coverage analysis for a request and return the raw result."""
        return self._request(
            "GET", f"/requests/{request_id}/coverage-analysis", timeout=timeout
        )

    def select_for_processing(self, request_id: int) -> Any:
        """Mark a request as selected for processing."""
        return self._request("POST", f"/requests/{request_id}/select-for-processing")

    def submit_for_processing(self, request_id: int) -> Any:
        """Submit a request for processing."""
        return self._request("POST", f"/requests/{request_id}/process")

    # ------------------------------------------------------------------
    # Downloads
    # ------------------------------------------------------------------
    def list_available_files(self, request_id: int) -> Any:
        """Return available files for a processing request."""
        return self._request("GET", f"/requests/{request_id}/available-files")

    def download_manifest(self, request_id: int, format: str = "json") -> Any:
        """Return a download manifest for a request."""
        return self._request(
            "GET",
            f"/requests/{request_id}/download",
            params={"format": format},
        )

    def download_file(
        self,
        request_id: int,
        date: Any,
        output_path: str | os.PathLike[str],
        on_progress: Callable[[int, int | None], None] | None = None,
        skip_existing: bool = True,
    ) -> str:
        """Download a specific file for a request to ``output_path``.

        The body is written to a temporary ``.part`` file and atomically
        renamed on success. If the response declares a ``Content-Length`` and
        fewer bytes arrive (e.g. the connection drops mid-transfer), or an
        exception is raised while streaming, the temporary file is removed and
        the error is propagated, so a truncated file is never left behind.

        Parameters
        ----------
        on_progress:
            Optional callback invoked after each chunk with
            ``(bytes_received, total_bytes_or_None)``.
        """
        date_str = _normalize_iso(date)
        path = f"/requests/{request_id}/download/{date_str}"

        output = Path(output_path)
        if output.is_dir() or str(output_path).endswith(("/", os.sep)):
            output = output / f"gapfilled_{date_str}.tif"

        tmp = output.with_name(output.name + ".part")
        if skip_existing and output.exists() and not tmp.exists():
            return str(output)

        output.parent.mkdir(parents=True, exist_ok=True)
        response = self._raw_request("GET", path, stream=True)

        raw_length = response.headers.get("Content-Length")
        expected = int(raw_length) if raw_length and raw_length.isdigit() else None

        received = 0
        try:
            with tmp.open("wb") as fh:
                for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                    if chunk:
                        fh.write(chunk)
                        received += len(chunk)
                        if on_progress is not None:
                            on_progress(received, expected)
            if expected is not None and received != expected:
                raise SatellyticsConnectionError(
                    f"Incomplete download for {path}: received {received} "
                    f"of {expected} bytes"
                )
            tmp.replace(output)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return str(output)

    def get_download_url(self, request_id: int, date: Any) -> dict:
        """Return a signed download URL for a request file."""
        date_str = _normalize_iso(date)
        return self._request("GET", f"/requests/{request_id}/download-url/{date_str}")

    def download_all(
        self,
        request_id: int,
        output_dir: str | os.PathLike[str],
        workers: int = 2,
        skip_existing: bool = True,
        date_from: str | None = None,
        date_to: str | None = None,
        on_begin: Callable[[int], None] | None = None,
        on_progress: Callable[[str, int, int, bool], None] | None = None,
        on_file_start: Callable[..., Any] | None = None,
    ) -> list[str]:
        """Download all files for a request using presigned URLs from the manifest.

        Fetches the ``url-list`` manifest and downloads each presigned URL in
        parallel to ``output_dir``. Returns a list of local file paths that were
        written (including any that were skipped because they already existed).

        Parameters
        ----------
        skip_existing:
            When ``True`` (default), files that already exist on disk and have no
            accompanying ``.part`` file are skipped without re-downloading.
        date_from:
            Only download files on or after this date (ISO format, e.g. 2024-01-01).
        date_to:
            Only download files on or before this date (ISO format, e.g. 2024-03-31).
        on_progress:
            Optional callback invoked after each file finishes (or is skipped).
            Receives ``(filename, completed, total, skipped)``.
        """
        url_list_text = self.download_manifest(request_id, format="url-list")
        if not isinstance(url_list_text, str):
            raise SatellyticsError("Manifest did not return a url-list string")

        urls = [line.strip() for line in url_list_text.splitlines() if line.strip()]
        if not urls:
            return []

        if date_from or date_to:
            from_date = _parse_date(date_from) if date_from else None
            to_date = _parse_date(date_to) if date_to else None

            def _in_range(url: str) -> bool:
                name = Path(urlparse(url).path).name  # e.g. gapfilled_2024-01-15.tif
                stem = name.split("_", 1)[-1].split(".")[0]  # e.g. 2024-01-15
                try:
                    file_date = _parse_date(stem)
                except ValueError:
                    return True  # can't parse — include it
                if from_date and file_date < from_date:
                    return False
                if to_date and file_date > to_date:
                    return False
                return True

            urls = [u for u in urls if _in_range(u)]
            if not urls:
                return []

        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        total = len(urls)

        if on_begin is not None:
            on_begin(total)

        def _download_one(url: str) -> tuple[str, bool]:
            filename = Path(urlparse(url).path).name
            dest = out / filename
            tmp = dest.with_name(dest.name + ".part")

            if skip_existing and dest.exists() and not tmp.exists():
                return str(dest), True

            try:
                response = requests.get(url, stream=True, timeout=self.timeout)
                response.raise_for_status()
            except requests.exceptions.RequestException as exc:
                raise SatellyticsConnectionError(
                    f"Failed to download {filename}"
                ) from exc

            raw_length = response.headers.get("Content-Length")
            expected = int(raw_length) if raw_length and raw_length.isdigit() else None
            bytes_cb = (
                on_file_start(filename, expected) if on_file_start is not None else None
            )

            received = 0
            try:
                with tmp.open("wb") as fh:
                    for chunk in response.iter_content(chunk_size=CHUNK_SIZE):
                        if chunk:
                            fh.write(chunk)
                            received += len(chunk)
                            if bytes_cb is not None:
                                bytes_cb(received, expected)
                tmp.replace(dest)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
            return str(dest), False

        downloaded: list[str] = []
        completed = 0
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(_download_one, url): url for url in urls}
            for future in as_completed(futures):
                dest_path, skipped = future.result()
                downloaded.append(dest_path)
                completed += 1
                if on_progress is not None:
                    on_progress(Path(dest_path).name, completed, total, skipped)

        return downloaded

    # ------------------------------------------------------------------
    # Download Jobs
    # ------------------------------------------------------------------
    def create_download_job(
        self,
        request_id: int,
        date_from: Any = None,
        date_to: Any = None,
        filenames: list[str] | None = None,
    ) -> DownloadJob | None:
        """Create a download job for a processing request."""
        payload: dict[str, Any] = {}
        if date_from is not None:
            payload["date_from"] = _normalize_iso(date_from)
        if date_to is not None:
            payload["date_to"] = _normalize_iso(date_to)
        if filenames is not None:
            payload["filenames"] = filenames

        data = self._request(
            "POST", f"/requests/{request_id}/download-jobs", json=payload
        )
        return _from_dict(DownloadJob, data)

    def get_download_job(self, request_id: int, job_id: int) -> DownloadJob | None:
        """Get a download job by ID."""
        data = self._request("GET", f"/requests/{request_id}/download-jobs/{job_id}")
        return _from_dict(DownloadJob, data)

    def list_download_jobs(self, request_id: int) -> list[DownloadJob | None]:
        """List download jobs for a processing request."""
        data = self._request("GET", f"/requests/{request_id}/download-jobs")
        if isinstance(data, list):
            return [_from_dict(DownloadJob, item) for item in data]
        return []

    def wait_for_download_job(
        self,
        request_id: int,
        job_id: int,
        poll_interval: float = 5,
        timeout: float | None = None,
    ) -> DownloadJob:
        """Poll a download job until it reaches a terminal status.

        Terminal statuses are ``completed``, ``failed``, and
        ``completed_with_errors``.
        """
        start = time.monotonic()
        while True:
            job = self.get_download_job(request_id, job_id)
            if job is None:
                raise SatellyticsError(f"Download job {job_id} not found")
            if job.status in {"completed", "failed", "completed_with_errors"}:
                return job
            if timeout is not None and time.monotonic() - start >= timeout:
                raise SatellyticsError(
                    f"Timed out waiting for download job {job_id} to finish"
                )
            time.sleep(poll_interval)

    # ------------------------------------------------------------------
    # Admin
    # ------------------------------------------------------------------
    def admin_list_requests(self) -> Any:
        """List all requests (admin only)."""
        return self._request("GET", "/admin/")

    def admin_get_audit_logs(self) -> Any:
        """Retrieve audit logs (admin only)."""
        return self._request("GET", "/admin/audit-logs")

    def admin_list_expired_requests(self) -> Any:
        """List expired processing requests (admin only)."""
        return self._request("GET", "/admin/requests/expired")

    def admin_delete_expired_files(self, request_id: int) -> Any:
        """Delete expired files for a request (admin only)."""
        return self._request("DELETE", f"/admin/requests/{request_id}/expired-files")

    def admin_approve_request(self, request_id: int) -> Any:
        """Approve a request for processing (admin only)."""
        return self._request("POST", f"/admin/{request_id}/approve")

    def admin_reprocess_request(
        self, request_id: int, *, confirm_overwrite: bool = False
    ) -> Any:
        """Requeue a completed or failed request for reprocessing (admin only).

        Call with ``confirm_overwrite=False`` (the default) to get a dry-run
        preview of what would change without touching the database.  Pass
        ``confirm_overwrite=True`` to actually reset the request status to
        ``approved_for_processing`` so the worker picks it up again.

        Parameters
        ----------
        request_id:
            ID of the request to reprocess.
        confirm_overwrite:
            Must be ``True`` to apply changes.  ``False`` returns a preview.
        """
        return self._request(
            "POST",
            f"/admin/{request_id}/reprocess",
            json={"confirm_overwrite": confirm_overwrite},
        )

    def admin_update_user_role(self, user_id: int, role: str) -> Any:
        """Update a user's role to ``user`` or ``admin`` (admin only)."""
        return self._request(
            "PATCH",
            f"/admin/users/{user_id}/role",
            json={"role": role},
        )

    # ------------------------------------------------------------------
    # Auth refresh
    # ------------------------------------------------------------------
    def refresh(self) -> bool:
        """Rotate the refresh token and adopt the new access token.

        Returns ``True`` if a new access token was obtained.
        """
        if not self._refresh_token:
            return False
        try:
            response = requests.post(
                self._build_url("/auth/refresh"),
                json={"refresh_token": self._refresh_token},
                timeout=self.timeout,
            )
        except requests.exceptions.RequestException:
            return False
        if response.status_code >= 400:
            return False
        data = self._parse_response(response)
        if not isinstance(data, dict):
            return False
        token = data.get("token") or data.get("access_token") or data.get("accessToken")
        if not token:
            return False
        self._token = token
        rotated = data.get("refresh_token") or data.get("refreshToken")
        if rotated:
            self._refresh_token = rotated
        return True
