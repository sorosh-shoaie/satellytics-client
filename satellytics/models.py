"""Data models for the Satellytics API client."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime


@dataclass
class User:
    """A Satellytics user."""

    id: int
    email: str
    created_at: datetime
    role: str = "user"
    total_explorations: int = 0
    notify_on_approval: bool = True


@dataclass
class ApiKey:
    """A Satellytics API key."""

    id: int
    name: str
    key_prefix: str
    created_at: datetime
    api_key: str | None = None  # only present after creation
    last_used_at: datetime | None = None
    expires_at: datetime | None = None


@dataclass
class ProcessingRequest:
    """A processing request for the Satellytics API."""

    id: int
    status: str  # exploration | selected_for_processing | approved_for_processing | processing | completed | expired
    purpose: str
    area_of_interest: list[str]
    date_from: date
    date_to: date
    band: list[str]
    params: dict = field(default_factory=dict)
    gapfilling_model: str | None = "forward_fill"
    reprocess_count: int = 0
    created_at: datetime | None = None
    completed_at: datetime | None = None


@dataclass
class DownloadJobFile:
    """A file in a download job."""

    file_date: date
    filename: str
    size_mb: float
    status: str  # pending | running | downloaded | failed
    error: str | None = None


@dataclass
class DownloadJob:
    """A download job for the Satellytics API."""

    id: int
    request_id: int
    status: str  # pending | running | downloaded | failed | completed | completed_with_errors
    created_at: datetime
    updated_at: datetime
    files: list[DownloadJobFile]
    date_from: date | None = None
    date_to: date | None = None
    filenames: list[str] | None = None
    archive_path: str | None = None
    error: str | None = None
