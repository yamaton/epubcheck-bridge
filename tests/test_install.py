from __future__ import annotations

import hashlib
import io
import json
import stat
import zipfile

import pytest

from epubcheck_bridge.install import (
    EpubCheckInstallError,
    install_epubcheck,
    managed_epubcheck_root,
)
from epubcheck_bridge.release import EPUBCHECK_ARCHIVE_ROOT, EPUBCHECK_VERSION


def test_installer_verifies_and_reuses_distribution(tmp_path):
    distribution = _distribution()
    digest = hashlib.sha256(distribution).hexdigest()
    calls = 0

    def open_archive(_request, *, timeout):
        nonlocal calls
        calls += 1
        assert timeout == 60
        return io.BytesIO(distribution)

    first = install_epubcheck(
        prefix=tmp_path,
        source_url="https://example.test/epubcheck.zip",
        expected_sha256=digest,
        expected_size=len(distribution),
        opener=open_archive,
    )
    second = install_epubcheck(
        prefix=tmp_path,
        source_url="https://example.test/epubcheck.zip",
        expected_sha256=digest,
        expected_size=len(distribution),
        opener=open_archive,
    )

    assert first.installed is True
    assert second.installed is False
    assert first.jar_path == second.jar_path
    assert first.jar_path.read_bytes() == b"official jar"
    marker = json.loads(
        (first.jar_path.parent / ".epubcheck-bridge-install.json").read_text()
    )
    assert marker == {
        "archive_sha256": digest,
        "archive_url": "https://example.test/epubcheck.zip",
        "version": EPUBCHECK_VERSION,
    }
    assert calls == 1


def test_force_reinstalls_a_ready_distribution(tmp_path):
    first_distribution = _distribution(jar=b"first")
    second_distribution = _distribution(jar=b"second")
    current = first_distribution
    calls = 0

    def open_archive(_request, *, timeout):
        nonlocal calls
        calls += 1
        return io.BytesIO(current)

    first_digest = hashlib.sha256(first_distribution).hexdigest()
    install_epubcheck(
        prefix=tmp_path,
        expected_sha256=first_digest,
        expected_size=len(first_distribution),
        opener=open_archive,
    )
    current = second_distribution
    second_digest = hashlib.sha256(second_distribution).hexdigest()
    result = install_epubcheck(
        prefix=tmp_path,
        force=True,
        expected_sha256=second_digest,
        expected_size=len(second_distribution),
        opener=open_archive,
    )

    assert result.installed is True
    assert result.jar_path.read_bytes() == b"second"
    assert calls == 2


def test_installer_rejects_checksum_mismatch_without_publishing(tmp_path):
    distribution = _distribution()

    with pytest.raises(EpubCheckInstallError, match="SHA-256 mismatch"):
        install_epubcheck(
            prefix=tmp_path,
            expected_sha256="0" * 64,
            expected_size=len(distribution),
            opener=lambda _request, **_kwargs: io.BytesIO(distribution),
        )

    assert not managed_epubcheck_root(tmp_path).exists()


def test_installer_rejects_archive_larger_than_pinned_size(tmp_path):
    distribution = _distribution()

    with pytest.raises(EpubCheckInstallError, match="larger than"):
        install_epubcheck(
            prefix=tmp_path,
            expected_sha256=hashlib.sha256(distribution).hexdigest(),
            expected_size=len(distribution) - 1,
            opener=lambda _request, **_kwargs: io.BytesIO(distribution),
        )


@pytest.mark.parametrize(
    "unsafe_name",
    [
        f"{EPUBCHECK_ARCHIVE_ROOT}/../../outside.txt",
        f"/{EPUBCHECK_ARCHIVE_ROOT}/outside.txt",
        f"{EPUBCHECK_ARCHIVE_ROOT}\\outside.txt",
        f"{EPUBCHECK_ARCHIVE_ROOT}/./outside.txt",
    ],
)
def test_installer_rejects_unsafe_archive_paths(tmp_path, unsafe_name):
    distribution = _distribution(extra_entries={unsafe_name: b"escape"})

    with pytest.raises(EpubCheckInstallError, match="Unsafe path"):
        _install_bytes(tmp_path, distribution)

    assert not (tmp_path / "outside.txt").exists()


def test_installer_rejects_symlink_entries(tmp_path):
    link = zipfile.ZipInfo(f"{EPUBCHECK_ARCHIVE_ROOT}/link")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    distribution = _distribution(extra_infos=[(link, b"../../outside")])

    with pytest.raises(EpubCheckInstallError, match="Unsupported entry type"):
        _install_bytes(tmp_path, distribution)


def test_installer_requires_complete_official_distribution(tmp_path):
    distribution = _distribution(include_license=False)

    with pytest.raises(EpubCheckInstallError, match="LICENSE.txt"):
        _install_bytes(tmp_path, distribution)


def test_invalid_release_expectations_fail_before_download(tmp_path):
    with pytest.raises(EpubCheckInstallError, match="SHA-256"):
        install_epubcheck(
            prefix=tmp_path,
            expected_sha256="not-a-digest",
            expected_size=1,
            opener=lambda *_args, **_kwargs: pytest.fail("downloaded"),
        )


def _install_bytes(tmp_path, distribution: bytes):
    return install_epubcheck(
        prefix=tmp_path,
        expected_sha256=hashlib.sha256(distribution).hexdigest(),
        expected_size=len(distribution),
        opener=lambda _request, **_kwargs: io.BytesIO(distribution),
    )


def _distribution(
    *,
    jar: bytes = b"official jar",
    include_license: bool = True,
    extra_entries: dict[str, bytes] | None = None,
    extra_infos: list[tuple[zipfile.ZipInfo, bytes]] | None = None,
) -> bytes:
    entries = {
        f"{EPUBCHECK_ARCHIVE_ROOT}/epubcheck.jar": jar,
        f"{EPUBCHECK_ARCHIVE_ROOT}/lib/dependency.jar": b"dependency",
    }
    if include_license:
        entries[f"{EPUBCHECK_ARCHIVE_ROOT}/LICENSE.txt"] = b"license"
    entries.update(extra_entries or {})
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
        for info, data in extra_infos or []:
            archive.writestr(info, data)
    return output.getvalue()
