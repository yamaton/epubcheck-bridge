from __future__ import annotations

import json
import os
import subprocess
from unittest.mock import MagicMock

import pytest

from epubcheck_bridge import runner
from epubcheck_bridge.runner import (
    EpubCheckExecutionError,
    EpubCheckRunner,
    EpubCheckUnavailable,
)


def test_resolver_prefers_managed_installation_over_path(monkeypatch, tmp_path):
    jar = tmp_path / "managed" / "epubcheck.jar"
    jar.parent.mkdir()
    jar.write_bytes(b"jar")
    monkeypatch.delenv("EPUBCHECK", raising=False)
    monkeypatch.delenv("EPUBCHECK_JAR", raising=False)
    monkeypatch.setattr(runner, "managed_epubcheck_jar", lambda: jar)
    monkeypatch.setattr(
        runner.shutil,
        "which",
        lambda command, **_kwargs: (
            "/opt/java/bin/java" if command == "java" else "/usr/local/bin/epubcheck"
        ),
    )

    assert runner.resolve_epubcheck_command() == (
        "/opt/java/bin/java",
        "-jar",
        str(jar.resolve()),
    )


def test_resolver_honors_explicit_jar_environment(monkeypatch, tmp_path):
    jar = tmp_path / "epubcheck.jar"
    jar.write_bytes(b"jar")
    monkeypatch.delenv("EPUBCHECK", raising=False)
    monkeypatch.setenv("EPUBCHECK_JAR", str(jar))
    monkeypatch.setattr(
        runner.shutil,
        "which",
        lambda command, **_kwargs: "/usr/bin/java" if command == "java" else None,
    )

    assert runner.resolve_epubcheck_command() == (
        "/usr/bin/java",
        "-jar",
        str(jar.resolve()),
    )


def test_resolver_skips_calling_wrapper_and_finds_next_path_entry(
    monkeypatch,
    tmp_path,
):
    wrapper_dir = tmp_path / "wrapper"
    external_dir = tmp_path / "external"
    wrapper_dir.mkdir()
    external_dir.mkdir()
    wrapper = wrapper_dir / "epubcheck"
    external = external_dir / "epubcheck"
    wrapper.write_text("#!/bin/sh\n", encoding="utf-8")
    external.write_text("#!/bin/sh\n", encoding="utf-8")
    wrapper.chmod(0o755)
    external.chmod(0o755)
    monkeypatch.delenv("EPUBCHECK", raising=False)
    monkeypatch.delenv("EPUBCHECK_JAR", raising=False)
    monkeypatch.setenv("PATH", f"{wrapper_dir}{os.pathsep}{external_dir}")
    monkeypatch.setattr(
        runner,
        "managed_epubcheck_jar",
        lambda: tmp_path / "missing" / "epubcheck.jar",
    )

    assert runner.resolve_epubcheck_command(
        excluded_paths=(wrapper,),
    ) == (str(external.resolve()),)


def test_resolver_reports_install_command_when_unavailable(monkeypatch, tmp_path):
    monkeypatch.delenv("EPUBCHECK", raising=False)
    monkeypatch.delenv("EPUBCHECK_JAR", raising=False)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setattr(
        runner,
        "managed_epubcheck_jar",
        lambda: tmp_path / "missing.jar",
    )
    original_is_file = runner.Path.is_file

    def no_system_jar(path):
        if str(path) == "/usr/share/java/epubcheck.jar":
            return False
        return original_is_file(path)

    monkeypatch.setattr(runner.Path, "is_file", no_system_jar)

    with pytest.raises(EpubCheckUnavailable, match="epubcheck-install"):
        runner.resolve_epubcheck_command()


def test_runner_parses_json_report(monkeypatch, tmp_path):
    epub = tmp_path / "book.epub"
    epub.write_bytes(b"epub")
    command = tmp_path / "epubcheck"
    command.write_text("#!/bin/sh\n", encoding="utf-8")
    command.chmod(0o755)

    def run(args, **kwargs):
        assert kwargs["timeout"] == 42
        report = args[args.index("--json") + 1]
        with open(report, "w", encoding="utf-8") as output:
            json.dump(
                {
                    "checker": {
                        "checkerVersion": "5.3.0",
                        "nFatal": 0,
                        "nError": 0,
                        "nWarning": 1,
                    },
                    "messages": [{"ID": "CSS-001"}],
                },
                output,
            )
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(runner.subprocess, "run", run)

    result = EpubCheckRunner(command, timeout_seconds=42).validate(epub)

    assert result.passed is True
    assert result.version == "5.3.0"
    assert result.warnings == 1
    assert result.messages == ({"ID": "CSS-001"},)
    assert not result.report_path.exists()


def test_runner_removes_stale_explicit_report(monkeypatch, tmp_path):
    epub = tmp_path / "book.epub"
    report = tmp_path / "report.json"
    report.write_text('{"stale": true}', encoding="utf-8")
    command = tmp_path / "epubcheck"
    command.write_text("#!/bin/sh\n", encoding="utf-8")
    command.chmod(0o755)
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        MagicMock(
            return_value=subprocess.CompletedProcess(
                [],
                1,
                stdout="",
                stderr="failed",
            )
        ),
    )

    with pytest.raises(EpubCheckExecutionError, match="failed"):
        EpubCheckRunner(command).validate(epub, report)

    assert not report.exists()


def test_runner_reports_timeout(monkeypatch, tmp_path):
    command = tmp_path / "epubcheck"
    command.write_text("#!/bin/sh\n", encoding="utf-8")
    command.chmod(0o755)
    monkeypatch.setattr(
        runner.subprocess,
        "run",
        MagicMock(side_effect=subprocess.TimeoutExpired([], 1)),
    )

    with pytest.raises(EpubCheckExecutionError, match="timed out"):
        EpubCheckRunner(command, timeout_seconds=1).validate(tmp_path / "book.epub")
