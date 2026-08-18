"""Public package interface for the Satellytics API client."""

from .client import SatellyticsClient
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

__all__ = [
    "SatellyticsClient",
    "SatellyticsAuthError",
    "SatellyticsError",
    "SatellyticsNotFoundError",
    "SatellyticsRateLimitError",
    "SatellyticsServerError",
    "SatellyticsValidationError",
    "SatellyticsConnectionError",
    "ApiKey",
    "DownloadJob",
    "DownloadJobFile",
    "ProcessingRequest",
    "User",
]
