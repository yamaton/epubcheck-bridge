"""Install the pinned EPUBCheck release into the active environment."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from .install import EpubCheckInstallError, install_epubcheck
from .release import EPUBCHECK_VERSION


def main(argv: Sequence[str] | None = None) -> int:
    """Install or refresh the managed EPUBCheck distribution."""
    parser = argparse.ArgumentParser(
        description="Download and verify the pinned official EPUBCheck distribution.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Replace an existing managed EPUBCheck installation.",
    )
    args = parser.parse_args(argv)

    if sys.prefix == sys.base_prefix:
        print(
            "epubcheck-bridge: error: run this installer from a virtual "
            "environment, for example `uv run epubcheck-install`.",
            file=sys.stderr,
        )
        return 2

    print(
        f"Ensuring official EPUBCheck {EPUBCHECK_VERSION} is installed...",
        flush=True,
    )
    try:
        result = install_epubcheck(force=args.force)
    except EpubCheckInstallError as exc:
        print(f"epubcheck-bridge: error: {exc}", file=sys.stderr)
        return 1

    status = "Installed" if result.installed else "Already installed"
    print(f"{status} EPUBCheck {EPUBCHECK_VERSION}: {result.jar_path}")
    return 0
