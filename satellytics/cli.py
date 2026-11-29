"""Typer CLI for the Satellytics API."""

from __future__ import annotations

import json
import os
import dataclasses
from dataclasses import asdict, is_dataclass
from typing import Any
from datetime import datetime, date
from dotenv import load_dotenv

import threading
import typer
import sys
from rich.console import Console, Group
from rich.live import Live
from rich.progress import (
    BarColumn,
    DownloadColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

from .client import SatellyticsClient
from .exceptions import SatellyticsError
from .auth import save_token, load_token

load_dotenv()
app = typer.Typer()
api_keys_app = typer.Typer(help="Manage API keys.")
requests_app = typer.Typer(help="Manage processing requests.")
downloads_app = typer.Typer(help="Download files and manifests.")
download_jobs_app = typer.Typer(help="Manage download jobs.")
admin_app = typer.Typer(help="Admin operations (admin role required).")
app.add_typer(api_keys_app, name="api-keys")
app.add_typer(requests_app, name="requests")
app.add_typer(downloads_app, name="download")
app.add_typer(download_jobs_app, name="download-jobs")
app.add_typer(admin_app, name="admin")


def _resolve_password(password: str | None, password_stdin: bool) -> str:
    # Guard against non-str / non-bool values: when a Typer command is called
    # directly in tests, unpassed options arrive as OptionInfo instances.
    if password_stdin is True:
        return sys.stdin.readline().rstrip("\n")
    if isinstance(password, str) and password:
        return password
    env = os.getenv("SATELLYTICS_PASSWORD")
    if env:
        return env
    raise typer.BadParameter(
        "Provide --password-stdin, --password, or SATELLYTICS_PASSWORD"
    )


def get_client() -> SatellyticsClient:
    """Build a client from environment variables or the persisted config."""
    token = os.getenv("SATELLYTICS_API_TOKEN")
    email = os.getenv("SATELLYTICS_EMAIL")
    password = os.getenv("SATELLYTICS_PASSWORD")

    if token:
        return SatellyticsClient(token=token)
    if email and password:
        return SatellyticsClient(email=email, password=password)

    config_token = load_token()
    if config_token:
        return SatellyticsClient(token=config_token)

    return SatellyticsClient()


def json_print(obj: Any) -> None:
    """Print an object as indented JSON."""

    def default_handler(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()  # ISO 8601 format
        if dataclasses.is_dataclass(o):
            return dataclasses.asdict(o)
        raise TypeError(f"Object of type {type(o)} is not JSON serializable")

    # If it's a dict with only a "message" key, print just the message
    if isinstance(obj, dict) and "message" in obj:
        print(obj["message"])
    else:
        output = json.dumps(obj, indent=2, default=default_handler, ensure_ascii=False)
        print(output)


def _as_json(value: Any) -> Any:
    """Recursively convert dataclass instances to JSON-friendly dicts."""
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    if isinstance(value, list):
        return [_as_json(item) for item in value]
    if isinstance(value, dict):
        return {key: _as_json(item) for key, item in value.items()}
    return value


def _run_and_print(func: Any) -> None:
    """
    Run a command body and print its result, handling client errors.

    Notes:
    -----
    Using this exception will be the CLI's final safety net. Even if something slips
    through the client, users see clean JSON instead of a full traceback.
    """
    try:
        result = func()
        json_print(result)
    except SatellyticsError as e:
        json_print(
            {
                "error": {
                    "code": e.code,
                    "message": e.message,
                }
            }
        )
        raise typer.Exit(code=1)
    except Exception:
        json_print(
            {
                "error": {
                    "code": "internal_error",
                    "message": "An unexpected error occurred",
                }
            }
        )
        raise typer.Exit(code=1)


@app.command()
def login(
    email: str = typer.Option(..., "--email", help="Account email"),
    password: str | None = typer.Option(
        None,
        "--password",
        help="Deprecated: prefer --password-stdin or SATELLYTICS_PASSWORD",
    ),
    password_stdin: bool = typer.Option(
        False, "--password-stdin", help="Read the password from stdin"
    ),
) -> None:
    """Log in and store the returned token."""
    resolved_password = _resolve_password(password, password_stdin)

    def _run() -> Any:
        client = SatellyticsClient(email=email, password=resolved_password)
        data = client.login(email, resolved_password)

        token = getattr(client, "token", None) or getattr(client, "_token", None)
        if token:
            save_token(token)  # single write path -> 0600 enforced
        return data

    _run_and_print(_run)


@app.command()
def signup(
    name: str = typer.Option(..., "--name", help="Full name"),
    email: str = typer.Option(..., "--email", help="Account email"),
    password: str | None = typer.Option(
        None,
        "--password",
        help="Deprecated: prefer --password-stdin or SATELLYTICS_PASSWORD",
    ),
    password_stdin: bool = typer.Option(
        False, "--password-stdin", help="Read the password from stdin"
    ),
) -> None:
    """Register a new user."""
    resolved_password = _resolve_password(password, password_stdin)

    def _run() -> Any:
        client = SatellyticsClient()
        return client.signup(email=email, password=resolved_password, name=name)

    _run_and_print(_run)


@app.command()
def verify_email(
    token: str = typer.Option(..., "--token", help="Verification token"),
) -> None:
    """Verify a user email with a verification token."""

    def _run() -> Any:
        client = SatellyticsClient()
        return client.verify_email(token)

    _run_and_print(_run)


@app.command()
def resend_verification(
    email: str = typer.Option(..., "--email", help="Account email"),
) -> None:
    """Request a new verification email."""

    def _run() -> Any:
        client = SatellyticsClient()
        return client.resend_verification(email)

    _run_and_print(_run)


@app.command()
def me() -> None:
    """Show the current authenticated user."""

    def _run() -> Any:
        client = get_client()
        user = client.get_current_user()
        if user is None:
            raise SatellyticsError("Not authenticated")
        return asdict(user)

    _run_and_print(_run)


@app.command()
def update_settings(
    notify_on_approval: bool = typer.Option(
        ..., "--notify-on-approval", help="Enable approval notifications"
    ),
) -> None:
    """Update the current user's notification settings."""

    def _run() -> Any:
        client = get_client()
        return client.update_settings(notify_on_approval)

    _run_and_print(_run)


# ---------------------------------------------------------------------------
# API keys
# ---------------------------------------------------------------------------
@api_keys_app.command()
def create() -> None:  # noqa: F811, type: ignore[no-redef]
    """Create a new API key."""

    def _run() -> Any:
        client = get_client()
        return client.create_api_key()

    _run_and_print(_run)


@api_keys_app.command("list")
def list_api_keys() -> None:
    """List API keys for the current user."""

    def _run() -> Any:
        client = get_client()
        return client.list_api_keys()

    _run_and_print(_run)


@api_keys_app.command()
def revoke(
    id: int = typer.Option(..., "--id", help="API key ID to revoke"),
) -> None:
    """Revoke an API key by ID."""

    def _run() -> Any:
        client = get_client()
        client.revoke_api_key(id)
        return {"success": True}

    _run_and_print(_run)


# ---------------------------------------------------------------------------
# Requests
# ---------------------------------------------------------------------------
@requests_app.command()
def create(  # noqa: F811, type: ignore[no-redef]
    purpose: str = typer.Option(..., "--purpose", help="Request purpose"),
    tile: str = typer.Option(..., "--tile", help="Area of interest tile"),
    date_from: str = typer.Option(..., "--date-from", help="Start date"),
    date_to: str = typer.Option(..., "--date-to", help="End date"),
    band: str = typer.Option(..., "--band", help="Band to request"),
) -> None:
    """Create a new processing request."""

    def _run() -> Any:
        client = get_client()
        return client.create_request(
            purpose=purpose,
            area_of_interest=[tile],
            date_from=date_from,
            date_to=date_to,
            band=[band],
        )

    _run_and_print(_run)


@requests_app.command("list")
def list_requests() -> None:
    """List processing requests for the current user."""

    def _run() -> Any:
        client = get_client()
        return client.list_requests()

    _run_and_print(_run)


@requests_app.command()
def get(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """Get a processing request by ID."""

    def _run() -> Any:
        client = get_client()
        return client.get_request(id)

    _run_and_print(_run)


@requests_app.command()
def update(
    id: int = typer.Option(..., "--id", help="Request ID"),
    purpose: str | None = typer.Option(
        None, "--purpose", help="New purpose for the request"
    ),
) -> None:
    """Update a processing request."""

    def _run() -> Any:
        client = get_client()
        if purpose is not None:
            return client.update_request(id, purpose=purpose)
        return client.update_request(id)

    _run_and_print(_run)


@requests_app.command()
def delete(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """Delete a processing request."""

    def _run() -> Any:
        client = get_client()
        client.delete_request(id)
        return {"success": True}

    _run_and_print(_run)


@requests_app.command()
def coverage(
    id: int = typer.Option(..., "--id", help="Request ID"),
    timeout: int = typer.Option(
        300, "--timeout", help="Read timeout in seconds (default 300)"
    ),
) -> None:
    """Run a coverage analysis for a request."""

    def _run() -> Any:
        client = get_client()
        return client.run_coverage_analysis(id, timeout=(10, timeout))

    _run_and_print(_run)


@requests_app.command()
def select(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """Select a request for processing."""

    def _run() -> Any:
        client = get_client()
        return client.select_for_processing(id)

    _run_and_print(_run)


@requests_app.command()
def process(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """Submit a request for processing."""

    def _run() -> Any:
        client = get_client()
        return client.submit_for_processing(id)

    _run_and_print(_run)


# ---------------------------------------------------------------------------
# Downloads
# ---------------------------------------------------------------------------
@downloads_app.command("manifest")
def download_manifest(
    id: int = typer.Option(..., "--id", help="Request ID"),
    format: str = typer.Option("json", "--format", help="Manifest format"),
) -> None:
    """Return a download manifest for a request."""

    def _run() -> Any:
        client = get_client()
        return client.download_manifest(id, format=format)

    _run_and_print(_run)


@downloads_app.command("file")
def download_file(
    id: int = typer.Option(..., "--id", help="Request ID"),
    date: str = typer.Option(..., "--date", help="File date (ISO format)"),
    output: str = typer.Option(..., "--output", help="Output file path or directory"),
    skip_existing: bool = typer.Option(
        True,
        "--skip-existing/--no-skip-existing",
        help="Skip download if the file already exists on disk",
    ),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress progress bar"),
) -> None:
    """Download a request file to a local path (file or directory)."""

    def _run() -> Any:
        client = get_client()

        if quiet:
            result = client.download_file(
                id, date, output_path=output, skip_existing=skip_existing
            )
            return {"downloaded": result}

        stderr = Console(stderr=True)
        from pathlib import Path as _Path

        filename = f"gapfilled_{date}.tif"
        dest = (
            _Path(output) / filename
            if (_Path(output).is_dir() or output.endswith("/"))
            else _Path(output)
        )
        already_exists = (
            dest.exists() and not dest.with_name(dest.name + ".part").exists()
        )

        if skip_existing and already_exists:
            stderr.print(f"[yellow]skipped[/yellow] {dest.name} (already exists)")
            return {"downloaded": str(dest)}

        with Progress(
            TextColumn("[bold]{task.description}"),
            BarColumn(),
            DownloadColumn(),
            TransferSpeedColumn(),
            TimeRemainingColumn(),
            console=stderr,
        ) as progress:
            task = progress.add_task(filename, total=None)

            def _on_progress(received: int, total: int | None) -> None:
                progress.update(task, completed=received, total=total)

            result = client.download_file(
                id,
                date,
                output_path=output,
                on_progress=_on_progress,
                skip_existing=skip_existing,
            )

        return {"downloaded": result}

    _run_and_print(_run)


@downloads_app.command("all")
def download_all(
    id: int = typer.Option(..., "--id", help="Request ID"),
    output_dir: str = typer.Option(..., "--output-dir", help="Directory to save files"),
    workers: int = typer.Option(4, "--workers", help="Parallel download workers"),
    skip_existing: bool = typer.Option(
        True,
        "--skip-existing/--no-skip-existing",
        help="Skip files that already exist on disk",
    ),
    quiet: bool = typer.Option(False, "--quiet", help="Suppress progress bar"),
) -> None:
    """Download all files for a request from the manifest in parallel."""

    def _run() -> Any:
        client = get_client()

        if quiet:
            result = client.download_all(
                id, output_dir=output_dir, workers=workers, skip_existing=skip_existing
            )
            return {"downloaded": result}

        stderr = Console(stderr=True)

        per_file_progress = Progress(
            TextColumn("[bold]{task.description}"),
            BarColumn(),
            DownloadColumn(),
            TransferSpeedColumn(),
            TimeRemainingColumn(),
        )
        overall_progress = Progress(
            TextColumn("[bold]Overall[/bold]"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeRemainingColumn(),
        )
        overall_task = overall_progress.add_task("", total=None)
        group = Group(per_file_progress, overall_progress)

        file_tasks: dict[str, Any] = {}
        _lock = threading.Lock()

        def _on_file_start(filename: str, total_bytes: int | None) -> Any:
            task = per_file_progress.add_task(filename, total=total_bytes)
            with _lock:
                file_tasks[filename] = task

            def _bytes_cb(received: int, total: int | None) -> None:
                per_file_progress.update(task, completed=received, total=total)

            return _bytes_cb

        def _on_progress(
            filename: str, completed: int, total: int, skipped: bool
        ) -> None:
            overall_progress.update(overall_task, completed=completed, total=total)
            with _lock:
                task = file_tasks.pop(filename, None)
            if task is not None:
                per_file_progress.update(task, visible=False)
            if skipped:
                stderr.print(f"[yellow]skipped[/yellow]    {filename} (already exists)")
            else:
                stderr.print(f"[green]downloaded[/green]  {filename}")

        with Live(group, console=stderr, refresh_per_second=10):
            result = client.download_all(
                id,
                output_dir=output_dir,
                workers=workers,
                skip_existing=skip_existing,
                on_progress=_on_progress,
                on_file_start=_on_file_start,
            )

        return {"downloaded": result}

    _run_and_print(_run)


@downloads_app.command("url")
def download_url(
    id: int = typer.Option(..., "--id", help="Request ID"),
    date: str = typer.Option(..., "--date", help="File date (ISO format)"),
) -> None:
    """Return a signed download URL for a request file."""

    def _run() -> Any:
        client = get_client()
        return client.get_download_url(id, date)

    _run_and_print(_run)


# ---------------------------------------------------------------------------
# Download Jobs
# ---------------------------------------------------------------------------
@download_jobs_app.command()
def create(  # noqa: F811, type: ignore[no-redef]
    id: int = typer.Option(..., "--id", help="Request ID"),
    date_from: str = typer.Option(..., "--date-from", help="Start date"),
    date_to: str = typer.Option(..., "--date-to", help="End date"),
) -> None:
    """Create a download job for a request."""

    def _run() -> Any:
        client = get_client()
        return client.create_download_job(id, date_from=date_from, date_to=date_to)

    _run_and_print(_run)


@download_jobs_app.command()
def status(
    id: int = typer.Option(..., "--id", help="Request ID"),
    job_id: int = typer.Option(..., "--job-id", help="Download job ID"),
) -> None:
    """Get a download job by ID."""

    def _run() -> Any:
        client = get_client()
        return client.get_download_job(id, job_id)

    _run_and_print(_run)


@download_jobs_app.command("list")
def list_download_jobs(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """List download jobs for a request."""

    def _run() -> Any:
        client = get_client()
        return client.list_download_jobs(id)

    _run_and_print(_run)


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------
@admin_app.command("list-requests")
def admin_list_requests() -> None:
    """List all requests (admin only)."""

    def _run() -> Any:
        client = get_client()
        return client.admin_list_requests()

    _run_and_print(_run)


@admin_app.command("audit-logs")
def admin_get_audit_logs() -> None:
    """Retrieve audit logs (admin only)."""

    def _run() -> Any:
        client = get_client()
        return client.admin_get_audit_logs()

    _run_and_print(_run)


@admin_app.command("expired-requests")
def admin_list_expired_requests() -> None:
    """List expired processing requests (admin only)."""

    def _run() -> Any:
        client = get_client()
        return client.admin_list_expired_requests()

    _run_and_print(_run)


@admin_app.command("delete-expired-files")
def admin_delete_expired_files(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """Delete expired files for a request (admin only)."""

    def _run() -> Any:
        client = get_client()
        return client.admin_delete_expired_files(id)

    _run_and_print(_run)


@admin_app.command("approve")
def admin_approve_request(
    id: int = typer.Option(..., "--id", help="Request ID"),
) -> None:
    """Approve a request for processing (admin only)."""

    def _run() -> Any:
        client = get_client()
        return client.admin_approve_request(id)

    _run_and_print(_run)


@admin_app.command("reprocess")
def admin_reprocess_request(
    id: int = typer.Option(..., "--id", help="Request ID to reprocess"),
    confirm: bool = typer.Option(
        False,
        "--confirm",
        help="Actually apply the reset. Omit to see a dry-run preview first.",
    ),
) -> None:
    """Reprocess a completed or failed request (admin only).

    Without --confirm, prints a preview of what would change and exits.
    Pass --confirm to reset the request to approved_for_processing.
    """

    def _run() -> Any:
        client = get_client()
        return client.admin_reprocess_request(id, confirm_overwrite=confirm)

    _run_and_print(_run)


@admin_app.command("update-user-role")
def admin_update_user_role(
    user_id: int = typer.Option(..., "--user-id", help="User ID"),
    role: str = typer.Option(..., "--role", help="New role: 'user' or 'admin'"),
) -> None:
    """Update a user's role (admin only)."""

    def _run() -> Any:
        client = get_client()
        return client.admin_update_user_role(user_id, role)

    _run_and_print(_run)


if __name__ == "__main__":
    app()
