"""Install the pinned official EPUBCheck distribution."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import shutil
import stat
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from .release import (
    EPUBCHECK_ARCHIVE_ROOT,
    EPUBCHECK_ARCHIVE_SHA256,
    EPUBCHECK_ARCHIVE_SIZE,
    EPUBCHECK_ARCHIVE_URL,
    EPUBCHECK_VERSION,
)

_INSTALL_MARKER = ".epubcheck-bridge-install.json"
_DOWNLOAD_BLOCK_SIZE = 1024 * 1024
_MAX_ARCHIVE_ENTRIES = 1_000
_MAX_EXPANDED_SIZE = 256 * 1024 * 1024
_MAX_COMPRESSION_RATIO = 1_000


class EpubCheckInstallError(RuntimeError):
    """Raised when the pinned EPUBCheck distribution cannot be installed."""


@dataclass(frozen=True)
class EpubCheckInstallResult:
    """Outcome of ensuring that the managed distribution is installed."""

    jar_path: Path
    installed: bool


def managed_epubcheck_root(prefix: str | Path | None = None) -> Path:
    """Return the versioned installation root in a Python environment."""
    environment = Path(prefix) if prefix is not None else Path(sys.prefix)
    return environment / "share" / "epubcheck-bridge" / EPUBCHECK_ARCHIVE_ROOT


def managed_epubcheck_jar(prefix: str | Path | None = None) -> Path:
    """Return the expected path of the managed EPUBCheck JAR."""
    return managed_epubcheck_root(prefix) / "epubcheck.jar"


def install_epubcheck(
    *,
    prefix: str | Path | None = None,
    force: bool = False,
    source_url: str = EPUBCHECK_ARCHIVE_URL,
    expected_sha256: str = EPUBCHECK_ARCHIVE_SHA256,
    expected_size: int = EPUBCHECK_ARCHIVE_SIZE,
    opener: Callable | None = None,
) -> EpubCheckInstallResult:
    """Download, verify, and publish the pinned official distribution."""
    expected_sha256 = expected_sha256.lower()
    _validate_release_expectations(expected_sha256, expected_size)

    target = managed_epubcheck_root(prefix)
    jar = target / "epubcheck.jar"
    if not force and _installation_is_ready(target, expected_sha256):
        return EpubCheckInstallResult(jar_path=jar, installed=False)

    parent = target.parent
    parent.mkdir(parents=True, exist_ok=True)
    open_url = opener or urllib.request.urlopen
    try:
        with tempfile.TemporaryDirectory(
            prefix=f".{EPUBCHECK_ARCHIVE_ROOT}.install-",
            dir=parent,
        ) as temporary_name:
            temporary = Path(temporary_name)
            archive_path = temporary / f"{EPUBCHECK_ARCHIVE_ROOT}.zip"
            _download_archive(
                source_url,
                archive_path,
                expected_sha256=expected_sha256,
                expected_size=expected_size,
                opener=open_url,
            )
            extracted = temporary / "extracted"
            candidate = _extract_archive(archive_path, extracted)
            _validate_candidate(candidate)
            _write_install_marker(candidate, expected_sha256, source_url)
            _replace_installation(candidate, target)
    except EpubCheckInstallError:
        raise
    except (
        OSError,
        RuntimeError,
        TypeError,
        ValueError,
        NotImplementedError,
        zipfile.BadZipFile,
    ) as exc:
        raise EpubCheckInstallError(f"Cannot install EPUBCheck: {exc}") from exc

    return EpubCheckInstallResult(jar_path=jar, installed=True)


def _validate_release_expectations(expected_sha256: str, expected_size: int) -> None:
    if len(expected_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in expected_sha256
    ):
        raise EpubCheckInstallError("Expected EPUBCheck SHA-256 is not valid")
    if expected_size <= 0:
        raise EpubCheckInstallError("Expected EPUBCheck archive size must be positive")


def _download_archive(
    source_url: str,
    destination: Path,
    *,
    expected_sha256: str,
    expected_size: int,
    opener: Callable,
) -> None:
    request = urllib.request.Request(
        source_url,
        headers={"User-Agent": "epubcheck-bridge"},
    )
    digest = hashlib.sha256()
    downloaded = 0
    try:
        with opener(request, timeout=60) as response:
            with destination.open("wb") as output:
                while block := response.read(_DOWNLOAD_BLOCK_SIZE):
                    downloaded += len(block)
                    if downloaded > expected_size:
                        raise EpubCheckInstallError(
                            "EPUBCheck archive is larger than the pinned release "
                            f"({downloaded} > {expected_size} bytes)"
                        )
                    digest.update(block)
                    output.write(block)
    except EpubCheckInstallError:
        raise
    except (OSError, urllib.error.URLError, ValueError) as exc:
        raise EpubCheckInstallError(
            f"Cannot download EPUBCheck from {source_url}: {exc}"
        ) from exc

    if downloaded != expected_size:
        raise EpubCheckInstallError(
            "EPUBCheck archive size does not match the pinned release "
            f"({downloaded} != {expected_size} bytes)"
        )
    actual_sha256 = digest.hexdigest()
    if actual_sha256 != expected_sha256:
        raise EpubCheckInstallError(
            f"EPUBCheck archive SHA-256 mismatch ({actual_sha256} != {expected_sha256})"
        )


def _extract_archive(archive_path: Path, destination: Path) -> Path:
    with zipfile.ZipFile(archive_path) as archive:
        infos = archive.infolist()
        _validate_zip_entries(infos)
        for info in infos:
            relative = PurePosixPath(info.filename)
            output_path = destination.joinpath(*relative.parts)
            if info.is_dir():
                output_path.mkdir(parents=True, exist_ok=True)
                continue
            output_path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, output_path.open("xb") as output:
                shutil.copyfileobj(source, output, length=_DOWNLOAD_BLOCK_SIZE)
    return destination / EPUBCHECK_ARCHIVE_ROOT


def _validate_zip_entries(infos: list[zipfile.ZipInfo]) -> None:
    if len(infos) > _MAX_ARCHIVE_ENTRIES:
        raise EpubCheckInstallError(
            f"EPUBCheck archive has too many entries ({len(infos)})"
        )
    if sum(info.file_size for info in infos) > _MAX_EXPANDED_SIZE:
        raise EpubCheckInstallError("EPUBCheck archive expands beyond the safety limit")

    seen: set[str] = set()
    for info in infos:
        name = info.filename
        trimmed = name[:-1] if name.endswith("/") else name
        raw_parts = trimmed.split("/")
        path = PurePosixPath(name)
        if (
            not trimmed
            or "\\" in name
            or path.is_absolute()
            or any(part in {"", ".", ".."} for part in raw_parts)
            or not path.parts
            or path.parts[0] != EPUBCHECK_ARCHIVE_ROOT
        ):
            raise EpubCheckInstallError(f"Unsafe path in EPUBCheck archive: {name!r}")

        normalized = path.as_posix().rstrip("/")
        if normalized in seen:
            raise EpubCheckInstallError(f"Duplicate path in EPUBCheck archive: {name}")
        seen.add(normalized)

        if info.flag_bits & 0x1:
            raise EpubCheckInstallError(f"Encrypted entry in EPUBCheck archive: {name}")
        mode = info.external_attr >> 16
        file_type = stat.S_IFMT(mode)
        expected_types = {0, stat.S_IFDIR} if info.is_dir() else {0, stat.S_IFREG}
        if file_type not in expected_types:
            raise EpubCheckInstallError(
                f"Unsupported entry type in EPUBCheck archive: {name}"
            )
        if info.file_size:
            ratio = info.file_size / max(1, info.compress_size)
            if ratio > _MAX_COMPRESSION_RATIO:
                raise EpubCheckInstallError(
                    f"Suspicious compression ratio in EPUBCheck archive: {name}"
                )


def _validate_candidate(candidate: Path) -> None:
    jar = candidate / "epubcheck.jar"
    library_dir = candidate / "lib"
    license_path = candidate / "LICENSE.txt"
    if not jar.is_file():
        raise EpubCheckInstallError("Official archive is missing epubcheck.jar")
    if not library_dir.is_dir() or not any(library_dir.glob("*.jar")):
        raise EpubCheckInstallError("Official archive is missing JAR dependencies")
    if not license_path.is_file():
        raise EpubCheckInstallError("Official archive is missing LICENSE.txt")


def _write_install_marker(
    candidate: Path,
    archive_sha256: str,
    source_url: str,
) -> None:
    payload = {
        "archive_sha256": archive_sha256,
        "archive_url": source_url,
        "version": EPUBCHECK_VERSION,
    }
    (candidate / _INSTALL_MARKER).write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _installation_is_ready(target: Path, archive_sha256: str) -> bool:
    try:
        payload = json.loads((target / _INSTALL_MARKER).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return (
        payload.get("version") == EPUBCHECK_VERSION
        and payload.get("archive_sha256") == archive_sha256
        and (target / "epubcheck.jar").is_file()
        and (target / "lib").is_dir()
        and any((target / "lib").glob("*.jar"))
        and (target / "LICENSE.txt").is_file()
    )


def _replace_installation(candidate: Path, target: Path) -> None:
    backup: Path | None = None
    if target.exists():
        backup = target.with_name(f".{target.name}.backup-{secrets.token_hex(8)}")
        os.replace(target, backup)
    try:
        os.replace(candidate, target)
    except BaseException:
        if backup is not None and backup.exists() and not target.exists():
            os.replace(backup, target)
        raise
    if backup is not None:
        shutil.rmtree(backup, ignore_errors=True)
