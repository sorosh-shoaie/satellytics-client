# satellytics-client

`satellytics-client` is a pure Python HTTP client for the Satellytics API.

The project also ships a Typer-based command-line interface (`satellytics`)
for interacting with the same API without writing Python.

- **Project name:** `satellytics-client`
- **Import package:** `satellytics`
- **CLI entry point:** `satellytics`
- **Default API base URL:** `https://api.satellytics.com/api/v1/`
- **Requires Python:** `>=3.9`

---

## Features

- Automatic bearer-token handling for API keys and login tokens
- Automatic login using email/password credentials when no token is present
- Typed dataclass models for users, API keys, processing requests, and download jobs
- Streaming file downloads
- Download-job polling with configurable interval and timeout
- Built-in CLI with persistent login-token storage
- Consistent exception hierarchy for HTTP and API errors

---

## Installation

### Using uv (recommended)

```bash
git clone <repository-url>
cd <repository>

uv sync --locked --all-extras --dev
```

Then run the CLI with:

```bash
uv run satellytics --help
```

### Using pip

```bash
python -m pip install -e .
satellytics --help
```

---

## Configuration

The client loads environment variables from a `.env` file in the current
working directory using `python-dotenv`.

| Environment variable | Purpose |
| --- | --- |
| `SATELLYTICS_BASE_URL` | API base URL. Defaults to `https://api.satellytics.com/api/v1/` |
| `SATELLYTICS_API_TOKEN` | JWT or API token used as a bearer token |
| `SATELLYTICS_EMAIL` | Account email used for automatic login |
| `SATELLYTICS_PASSWORD` | Account password used for automatic login |

Example `.env` file:

```dotenv
# .env
SATELLYTICS_BASE_URL=https://api.satellytics.com/api/v1/
SATELLYTICS_API_TOKEN=your-token-here
```

Or use email/password authentication:

```dotenv
# .env
SATELLYTICS_EMAIL=you@example.com
SATELLYTICS_PASSWORD=your-password
```

### Precedence

For `base_url`:

1. `base_url=` argument to `SatellyticsClient`
2. `SATELLYTICS_BASE_URL`
3. Production default

For tokens:

1. `token=` argument
2. `api_key=` argument
3. `SATELLYTICS_API_TOKEN`

For credentials:

1. `email=` and `password=` arguments
2. `SATELLYTICS_EMAIL` and `SATELLYTICS_PASSWORD`

If no token is set but email and password are available, the client logs in
automatically on the first request that requires authentication.

---

## Python client

### Initialization

```python
from satellytics import SatellyticsClient

# Load settings from environment variables / .env
client = SatellyticsClient()

# Or configure explicitly
client = SatellyticsClient(
    base_url="https://api.satellytics.com/api/v1/",
    token="jwt-or-api-token",
)

# Or use an API key directly as a bearer token
client = SatellyticsClient(api_key="sat_...")

# Or let the client log in automatically when needed
client = SatellyticsClient(
    email="you@example.com",
    password="your-password",
)
```

The client sends `Authorization: Bearer <token>` on authenticated requests
when a token is available. JSON requests also get
`Content-Type: application/json`.

### Authentication

```python
from satellytics import SatellyticsClient

client = SatellyticsClient()

# Register a new account
client.signup("you@example.com", "your-password")

# Log in; the returned token is stored on the client automatically
client.login("you@example.com", "your-password")

# Email verification
client.verify_email("verification-token")
client.resend_verification("you@example.com")
```

`login()` recognizes token fields named `token`, `access_token`, or
`accessToken` in a JSON response.

### Current user

```python
user = client.get_current_user()
if user is not None:
    print(user.email, user.role, user.total_explorations)

client.update_settings(notify_on_approval=False)
```

### API keys

```python
created = client.create_api_key()
print(created.prefix)
print(created.key)  # full key, only returned on creation

for key in client.list_api_keys():
    print(key.id, key.prefix)

client.revoke_api_key(api_key_id=created.id)
```

### Create a processing request

```python
from datetime import date

request = client.create_request(
    purpose="Agricultural monitoring",
    area_of_interest=["POLYGON((...))"],
    date_from=date(2024, 1, 1),
    date_to="2024-12-31",
    band=["B02", "B03", "B04", "B08"],
    params={"clip": True},
    gapfilling_model="forward_fill",
    name="my-analysis",
    email="ops@example.com",
)

if request is not None:
    print(request.id, request.status)
```

`area_of_interest` and `band` accept a single value or a list.
Dates accept `datetime`, `date`, `str`, or any stringifiable value.

### Request lifecycle

```python
# List requests
requests_list = client.list_requests()

# Get one request
request = client.get_request(42)

# Update fields
request = client.update_request(42, purpose="Updated purpose")

# Coverage analysis
coverage = client.run_coverage_analysis(42)

# Move through the processing workflow
client.select_for_processing(42)
client.submit_for_processing(42)

# Delete
client.delete_request(42)
```

### Available files and manifests

```python
# Raw API response containing available files
files = client.list_available_files(42)

# Download manifest; defaults to JSON
manifest = client.download_manifest(42, format="json")

# CSV manifests are returned as text when the server sends text/csv
csv = client.download_manifest(42, format="csv")
```

### Download a file

```python
saved_path = client.download_file(
    request_id=42,
    date="2024-03-04",
    output_path="downloads/file.tif",
)
print(saved_path)  # absolute-ish path echoed by the client
```

Parent directories are created automatically. The download is streamed in
8 KiB chunks.

### Get a signed download URL

```python
info = client.get_download_url(42, "2024-03-04")
print(info["url"])
```

### Download jobs

```python
job = client.create_download_job(
    request_id=42,
    date_from="2024-01-01",
    date_to="2024-12-31",
    filenames=["a.tif", "b.tif"],
)

if job is not None:
    print(job.id, job.status)

    # Block until the job is completed, failed, or completed_with_errors
    finished = client.wait_for_download_job(
        request_id=42,
        job_id=job.id,
        poll_interval=5,
        timeout=300,
    )
    print(finished.status, finished.archive_path)
```

Terminal job statuses are `completed`, `failed`, and
`completed_with_errors`.

Other download-job methods:

```python
job = client.get_download_job(42, job_id)
jobs = client.list_download_jobs(42)
```

### Admin methods

These methods require an admin-authenticated token. The client itself does
not enforce authorization; the Satellytics API does.

```python
client.admin_list_requests()
client.admin_get_audit_logs()
client.admin_list_expired_requests()
client.admin_delete_expired_files(42)
client.admin_approve_request(42)
client.admin_update_user_role(user_id=7, role="admin")
```

---

## Data models

Models are dataclasses in `satellytics.models`.

### `User`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | `int` | |
| `email` | `str` | |
| `created_at` | `datetime` | |
| `role` | `str` | Defaults to `"user"` |
| `total_explorations` | `int` | Defaults to `0` |
| `notify_on_approval` | `bool` | Defaults to `True` |

### `ApiKey`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | `int` | |
| `prefix` | `str` | |
| `created_at` | `datetime` | |
| `key` | `str \| None` | Full key, only after creation |

### `ProcessingRequest`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | `int` | |
| `status` | `str` | See request statuses below |
| `purpose` | `str` | |
| `area_of_interest` | `list[str]` | |
| `date_from` | `date` | |
| `date_to` | `date` | |
| `band` | `list[str]` | |
| `params` | `dict` | |
| `gapfilling_model` | `str` | |
| `created_at` | `datetime` | |
| `completed_at` | `datetime \| None` | |

Request statuses:

- `exploration`
- `selected_for_processing`
- `approved_for_processing`
- `processing`
- `completed`
- `expired`

### `DownloadJobFile`

| Field | Type | Notes |
| --- | --- | --- |
| `file_date` | `date` | |
| `filename` | `str` | |
| `size_mb` | `float` | |
| `status` | `str` | `pending`, `running`, `downloaded`, or `failed` |
| `error` | `str \| None` | |

### `DownloadJob`

| Field | Type | Notes |
| --- | --- | --- |
| `id` | `int` | |
| `request_id` | `int` | |
| `status` | `str` | See download-job statuses below |
| `created_at` | `datetime` | |
| `updated_at` | `datetime` | |
| `files` | `list[DownloadJobFile]` | |
| `date_from` | `date \| None` | |
| `date_to` | `date \| None` | |
| `filenames` | `list[str] \| None` | |
| `archive_path` | `str \| None` | |
| `error` | `str \| None` | |

Download-job statuses:

- `pending`
- `running`
- `downloaded`
- `failed`
- `completed`
- `completed_with_errors`

---

## Errors

All client errors derive from `SatellyticsError`.

| Exception | HTTP status |
| --- | --- |
| `SatellyticsAuthError` | `401` |
| `SatellyticsRateLimitError` | `429` |
| `SatellyticsNotFoundError` | `404` |
| `SatellyticsValidationError` | `400`, `422` |
| `SatellyticsServerError` | `500`-`599` |
| `SatellyticsError` | Any other 4xx/5xx status |

Each exception exposes:

- `message: str`
- `code: str | None`
- `status_code: int | None`

When `code` is present, `str(exc)` produces `[code] message`.

Example:

```python
from satellytics import SatellyticsClient
from satellytics.exceptions import SatellyticsAuthError, SatellyticsValidationError

client = SatellyticsClient(token="bad-token")

try:
    client.get_request(42)
except SatellyticsAuthError as exc:
    print("Authentication failed:", exc.message)
    print("Error code:", exc.code)
    print("HTTP status:", exc.status_code)
except SatellyticsValidationError as exc:
    print("Invalid request:", exc.message)
```

---

## CLI

The CLI entry point is `satellytics`. Install the package to make it
available globally, or use `uv run satellytics`.

```bash
satellytics --help
```

### Root commands

| Command | Description |
| --- | --- |
| `login` | Log in and store the returned token |
| `signup` | Register a new user |
| `verify-email` | Verify an email with a verification token |
| `resend-verification` | Request a new verification email |
| `me` | Show the current authenticated user |
| `update-settings` | Update notification settings |

Subcommand groups:

- `api-keys`
- `requests`
- `download`
- `download-jobs`

### Authentication commands

```bash
satellytics signup \
  --email you@example.com \
  --password "your-password"

satellytics login \
  --email you@example.com \
  --password "your-password"

satellytics verify-email --token "verification-token"
satellytics resend-verification --email you@example.com
satellytics me
satellytics update-settings --no-notify-on-approval
```

`login` persists the token in:

```text
~/.satellytics/config.json
```

The CLI uses this token on future commands when `SATELLYTICS_API_TOKEN`
is not set.

### API-key commands

```bash
satellytics api-keys create
satellytics api-keys list
satellytics api-keys revoke --id 7
```

### Request commands

Create a request:

```bash
satellytics requests create \
  --purpose "Agricultural monitoring" \
  --tile "POLYGON((...))" \
  --date-from "2024-01-01" \
  --date-to "2024-12-31" \
  --band "B02"
```

Other request commands:

```bash
satellytics requests list
satellytics requests get --id 42
satellytics requests update --id 42 --purpose "Updated purpose"
satellytics requests delete --id 42
satellytics requests coverage --id 42
satellytics requests select --id 42
satellytics requests process --id 42
```

### Download commands

```bash
satellytics download manifest --id 42 --format json
satellytics download file --id 42 --date "2024-03-04" --output "file.tif"
satellytics download url --id 42 --date "2024-03-04"
```

### Download-job commands

```bash
satellytics download-jobs create \
  --id 42 \
  --date-from "2024-01-01" \
  --date-to "2024-12-31"

satellytics download-jobs status --id 42 --job-id 7
satellytics download-jobs list --id 42
```

CLI output is indented JSON. Errors are printed as JSON with an `error`
object and the command exits with status `1`.

---

## Method reference

### Auth and user

| Method | HTTP endpoint |
| --- | --- |
| `signup(email, password)` | `POST /users/signup` |
| `login(email, password)` | `POST /auth/login` |
| `verify_email(token)` | `POST /users/verify-email` |
| `resend_verification(email)` | `POST /users/resend-verification` |
| `get_current_user()` | `GET /users/me` |
| `update_settings(notify_on_approval)` | `PATCH /users/me/settings` |

### API keys

| Method | HTTP endpoint |
| --- | --- |
| `create_api_key()` | `POST /api-keys/` |
| `list_api_keys()` | `GET /api-keys/` |
| `revoke_api_key(api_key_id)` | `DELETE /api-keys/{id}` |

### Processing requests

| Method | HTTP endpoint |
| --- | --- |
| `create_request(...)` | `POST /requests/` |
| `list_requests()` | `GET /requests/` |
| `get_request(request_id)` | `GET /requests/{id}` |
| `update_request(request_id, **updates)` | `PUT /requests/{id}` |
| `delete_request(request_id)` | `DELETE /requests/{id}` |
| `run_coverage_analysis(request_id)` | `GET /requests/{id}/coverage-analysis` |
| `select_for_processing(request_id)` | `POST /requests/{id}/select-for-processing` |
| `submit_for_processing(request_id)` | `POST /requests/{id}/process` |

### Downloads and download jobs

| Method | HTTP endpoint |
| --- | --- |
| `list_available_files(request_id)` | `GET /requests/{id}/available-files` |
| `download_manifest(request_id, format="json")` | `GET /requests/{id}/download` |
| `download_file(request_id, date, output_path)` | `GET /requests/{id}/download/{date}` |
| `get_download_url(request_id, date)` | `GET /requests/{id}/download-url/{date}` |
| `create_download_job(request_id, ...)` | `POST /requests/{id}/download-jobs` |
| `get_download_job(request_id, job_id)` | `GET /requests/{id}/download-jobs/{job_id}` |
| `list_download_jobs(request_id)` | `GET /requests/{id}/download-jobs` |

`wait_for_download_job(request_id, job_id, poll_interval=5, timeout=None)`
polls `get_download_job()` until the job reaches a terminal status.

### Admin

| Method | HTTP endpoint |
| --- | --- |
| `admin_list_requests()` | `GET /admin/` |
| `admin_get_audit_logs()` | `GET /admin/audit-logs` |
| `admin_list_expired_requests()` | `GET /admin/requests/expired` |
| `admin_delete_expired_files(request_id)` | `DELETE /admin/requests/{id}/expired-files` |
| `admin_approve_request(request_id)` | `POST /admin/{id}/approve` |
| `admin_update_user_role(user_id, role)` | `PATCH /admin/users/{id}/role` |

---

## Development

### Install dependencies

```bash
uv sync --locked --all-extras --dev
```

### Run tests

```bash
uv run pytest
```

With coverage:

```bash
uv run pytest tests --cov=satellytics --cov-report=term-missing
```

### Run pre-commit hooks

```bash
uv run pre-commit run --all-files --show-diff-on-failure
```

The project uses:

- `ruff` for linting and formatting
- `mypy` for type checking
- `pre-commit` for local and CI hooks
- `pytest` with `responses` for tests

GitHub Actions runs linting, type checking, and tests on every push and
pull request. The workflow is defined in `.github/workflows/ci.yml`.

---

## Repository layout

```text
.
├── main.py                  # Small entry-point placeholder
├── pyproject.toml           # Project metadata and tooling configuration
├── uv.lock                  # Locked dependency graph for uv
├── satellytics/
│   ├── __init__.py          # Package marker (currently no re-exports)
│   ├── auth.py              # CLI token storage helpers
│   ├── cli.py               # Typer CLI application
│   ├── client.py            # HTTP client
│   ├── exceptions.py        # Exception hierarchy
│   └── models.py            # Dataclass models
├── tests/                   # Test suite
└── .github/workflows/ci.yml # Continuous integration
```
