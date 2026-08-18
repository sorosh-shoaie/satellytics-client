"""Exception hierarchy for the Satellytics API client."""


class SatellyticsError(Exception):
    """Base exception for all Satellytics client errors."""

    def __init__(
        self, message: str, *, code: str | None = None, status_code: int | None = None
    ):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)

    def __str__(self) -> str:
        if self.code:
            return f"[{self.code}] {self.message}"
        return self.message


class SatellyticsAuthError(SatellyticsError):
    """Raised when authentication fails (HTTP 401)."""


class SatellyticsRateLimitError(SatellyticsError):
    """Raised when the API rate limit is exceeded (HTTP 429)."""


class SatellyticsNotFoundError(SatellyticsError):
    """Raised when a resource is not found (HTTP 404)."""


class SatellyticsValidationError(SatellyticsError):
    """Raised when a request is invalid (HTTP 400/422)."""


class SatellyticsServerError(SatellyticsError):
    """Raised when the API returns a 5xx error."""


class SatellyticsConnectionError(SatellyticsError):
    """Raised when the API cannot be reached or the connection fails."""
