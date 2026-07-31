from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from epubcheck_bridge import install_cli
from epubcheck_bridge.install import EpubCheckInstallError, EpubCheckInstallResult


def test_install_cli_requires_virtual_environment(monkeypatch, capsys):
    monkeypatch.setattr(install_cli.sys, "prefix", "/usr")
    monkeypatch.setattr(install_cli.sys, "base_prefix", "/usr")

    assert install_cli.main([]) == 2
    assert "virtual environment" in capsys.readouterr().err


def test_install_cli_reports_installed_path(monkeypatch, capsys):
    monkeypatch.setattr(install_cli.sys, "prefix", "/project/.venv")
    monkeypatch.setattr(install_cli.sys, "base_prefix", "/usr")
    install = MagicMock(
        return_value=EpubCheckInstallResult(
            jar_path=Path("/project/.venv/share/epubcheck.jar"),
            installed=True,
        )
    )
    monkeypatch.setattr(install_cli, "install_epubcheck", install)

    assert install_cli.main(["--force"]) == 0
    install.assert_called_once_with(force=True)
    assert "Installed EPUBCheck" in capsys.readouterr().out


def test_install_cli_reports_install_failure(monkeypatch, capsys):
    monkeypatch.setattr(install_cli.sys, "prefix", "/project/.venv")
    monkeypatch.setattr(install_cli.sys, "base_prefix", "/usr")
    monkeypatch.setattr(
        install_cli,
        "install_epubcheck",
        MagicMock(side_effect=EpubCheckInstallError("checksum mismatch")),
    )

    assert install_cli.main([]) == 1
    assert "checksum mismatch" in capsys.readouterr().err
