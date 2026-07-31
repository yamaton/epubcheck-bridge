from __future__ import annotations

import subprocess
import sys
from unittest.mock import MagicMock

from epubcheck_bridge import cli
from epubcheck_bridge.runner import EpubCheckUnavailable


def test_cli_forwards_arguments_and_exit_status(monkeypatch):
    resolver = MagicMock(
        return_value=(
            "/opt/java/bin/java",
            "-jar",
            "/managed/epubcheck.jar",
        )
    )
    run = MagicMock(return_value=subprocess.CompletedProcess([], 7))
    monkeypatch.setattr(cli, "resolve_epubcheck_command", resolver)
    monkeypatch.setattr(cli.subprocess, "run", run)
    monkeypatch.setattr(sys, "argv", ["/project/.venv/bin/epubcheck"])

    result = cli.main(["--version"])

    assert result == 7
    resolver.assert_called_once_with(
        excluded_paths=(cli.Path("/project/.venv/bin/epubcheck"),),
    )
    run.assert_called_once_with(
        [
            "/opt/java/bin/java",
            "-jar",
            "/managed/epubcheck.jar",
            "--version",
        ],
        check=False,
    )


def test_cli_explains_how_to_install_managed_jar(monkeypatch, capsys):
    monkeypatch.setattr(
        cli,
        "resolve_epubcheck_command",
        MagicMock(
            side_effect=EpubCheckUnavailable(
                "EPUBCheck was not found. Run `uv run epubcheck-install`."
            )
        ),
    )

    result = cli.main(["--version"])

    assert result == 2
    assert "epubcheck-install" in capsys.readouterr().err


def test_cli_resolves_bare_argv_zero_from_path(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["epubcheck"])
    monkeypatch.setattr(
        cli.shutil,
        "which",
        MagicMock(return_value="/project/.venv/bin/epubcheck"),
    )

    assert cli._invoked_executable() == cli.Path("/project/.venv/bin/epubcheck")
