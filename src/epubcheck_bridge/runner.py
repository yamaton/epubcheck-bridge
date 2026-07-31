"""Resolve and run the official EPUBCheck command."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .install import managed_epubcheck_jar


class EpubCheckUnavailable(RuntimeError):
    """Raised when no usable EPUBCheck installation can be located."""


class EpubCheckExecutionError(RuntimeError):
    """Raised when EPUBCheck cannot produce a readable report."""


@dataclass(frozen=True)
class EpubCheckResult:
    """Structured summary of one EPUBCheck invocation."""

    path: Path
    report_path: Path
    version: str
    fatals: int
    errors: int
    warnings: int
    returncode: int
    messages: tuple[dict[str, object], ...]

    @property
    def passed(self) -> bool:
        """Return whether EPUBCheck completed without fatal or error messages."""
        return self.fatals == 0 and self.errors == 0 and self.returncode == 0


class EpubCheckRunner:
    """Resolve EPUBCheck and expose its JSON report as Python data."""

    def __init__(
        self,
        command_path: str | Path | None = None,
        *,
        timeout_seconds: int = 300,
    ):
        self.command = resolve_epubcheck_command(command_path)
        self.timeout_seconds = timeout_seconds

    def validate(
        self,
        epub_path: str | Path,
        report_path: str | Path | None = None,
        *,
        fail_on_warnings: bool = False,
    ) -> EpubCheckResult:
        """Validate one publication and return the parsed JSON summary."""
        epub = Path(epub_path)
        temporary_report = report_path is None
        if report_path is None:
            handle = tempfile.NamedTemporaryFile(
                prefix="epubcheck-",
                suffix=".json",
                delete=False,
            )
            handle.close()
            report = Path(handle.name)
        else:
            report = Path(report_path)
            report.parent.mkdir(parents=True, exist_ok=True)
            report.unlink(missing_ok=True)

        args = [*self.command, "--json", str(report)]
        if fail_on_warnings:
            args.append("--failonwarnings")
        args.append(str(epub))

        try:
            try:
                completed = subprocess.run(
                    args,
                    capture_output=True,
                    text=True,
                    check=False,
                    timeout=self.timeout_seconds,
                )
            except subprocess.TimeoutExpired as exc:
                raise EpubCheckExecutionError(
                    f"EPUBCheck timed out after {self.timeout_seconds}s: {epub}"
                ) from exc
            except OSError as exc:
                raise EpubCheckExecutionError(
                    f"Cannot run EPUBCheck for {epub}: {exc}"
                ) from exc

            payload = _read_report(report, completed)
            checker = payload.get("checker")
            messages = payload.get("messages")
            if not isinstance(checker, dict) or not isinstance(messages, list):
                raise EpubCheckExecutionError(
                    "EPUBCheck JSON report has an unexpected structure"
                )
            if not all(isinstance(message, dict) for message in messages):
                raise EpubCheckExecutionError(
                    "EPUBCheck JSON report contains an invalid message"
                )
            return EpubCheckResult(
                path=epub,
                report_path=report,
                version=str(checker.get("checkerVersion", "")),
                fatals=_report_count(checker, "nFatal"),
                errors=_report_count(checker, "nError"),
                warnings=_report_count(checker, "nWarning"),
                returncode=completed.returncode,
                messages=tuple(messages),
            )
        finally:
            if temporary_report:
                report.unlink(missing_ok=True)


def _read_report(
    report: Path,
    completed: subprocess.CompletedProcess[str],
) -> dict[str, object]:
    try:
        payload = json.loads(report.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        details = (completed.stdout + "\n" + completed.stderr).strip()
        suffix = f": {details}" if details else ""
        raise EpubCheckExecutionError(
            f"EPUBCheck did not produce a readable JSON report{suffix}"
        ) from exc
    if not isinstance(payload, dict):
        raise EpubCheckExecutionError("EPUBCheck JSON report is not an object")
    return payload


def _report_count(checker: dict[str, object], key: str) -> int:
    value = checker.get(key, 0)
    try:
        return int(value)
    except (TypeError, ValueError) as exc:
        raise EpubCheckExecutionError(
            f"EPUBCheck JSON report has an invalid {key} count"
        ) from exc


def resolve_epubcheck_command(
    command_path: str | Path | None = None,
    *,
    excluded_paths: Iterable[str | Path] = (),
) -> tuple[str, ...]:
    """Resolve a managed JAR, explicit override, or external command."""
    excluded = tuple(Path(path).expanduser() for path in excluded_paths)
    candidate: Path | None = None
    if command_path is not None:
        candidate = Path(command_path)
    elif os.environ.get("EPUBCHECK"):
        candidate = Path(os.environ["EPUBCHECK"])
    elif os.environ.get("EPUBCHECK_JAR"):
        candidate = Path(os.environ["EPUBCHECK_JAR"])
    else:
        managed_jar = managed_epubcheck_jar()
        if managed_jar.is_file():
            candidate = managed_jar
        elif executable := _which_excluding("epubcheck", excluded):
            candidate = executable
        elif Path("/usr/share/java/epubcheck.jar").is_file():
            candidate = Path("/usr/share/java/epubcheck.jar")

    if candidate is None:
        raise EpubCheckUnavailable(
            "EPUBCheck was not found. Run `uv run epubcheck-install` "
            "or set EPUBCHECK_JAR."
        )

    resolved = candidate.expanduser().resolve()
    if any(_same_file(resolved, path) for path in excluded):
        raise EpubCheckUnavailable(
            f"EPUBCheck resolves to the calling executable itself: {resolved}"
        )
    if not resolved.is_file():
        raise EpubCheckUnavailable(f"EPUBCheck not found: {candidate}")
    if resolved.suffix.lower() == ".jar":
        java = shutil.which("java")
        if not java:
            raise EpubCheckUnavailable("Java is required to run the EPUBCheck JAR")
        return (java, "-jar", str(resolved))
    if not os.access(resolved, os.X_OK):
        raise EpubCheckUnavailable(f"EPUBCheck is not executable: {resolved}")
    return (str(resolved),)


def _which_excluding(command: str, excluded_paths: tuple[Path, ...]) -> Path | None:
    seen: set[Path] = set()
    for directory in os.get_exec_path():
        executable = shutil.which(command, path=directory)
        if executable is None:
            continue
        candidate = Path(executable).expanduser().resolve()
        if candidate in seen:
            continue
        seen.add(candidate)
        if not any(_same_file(candidate, excluded) for excluded in excluded_paths):
            return candidate
    return None


def _same_file(left: Path, right: Path) -> bool:
    try:
        return left.samefile(right)
    except (FileNotFoundError, OSError):
        return left.resolve() == right.resolve()
