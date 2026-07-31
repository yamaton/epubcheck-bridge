"""Expose the resolved official EPUBCheck command."""

from __future__ import annotations

import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from .runner import EpubCheckUnavailable, resolve_epubcheck_command


def main(argv: Sequence[str] | None = None) -> int:
    """Forward arguments and the exit status to the official CLI."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        command = resolve_epubcheck_command(
            excluded_paths=(_invoked_executable(),),
        )
    except EpubCheckUnavailable as exc:
        print(f"epubcheck-bridge: error: {exc}", file=sys.stderr)
        return 2

    try:
        completed = subprocess.run([*command, *arguments], check=False)
    except OSError as exc:
        print(f"epubcheck-bridge: error: cannot run EPUBCheck: {exc}", file=sys.stderr)
        return 126
    return completed.returncode


def _invoked_executable() -> Path:
    invoked = Path(sys.argv[0])
    if invoked.is_absolute() or invoked.parent != Path("."):
        return invoked
    resolved = shutil.which(str(invoked))
    return Path(resolved) if resolved is not None else invoked
