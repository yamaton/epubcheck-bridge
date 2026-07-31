"""Install and run a pinned official EPUBCheck distribution."""

from .install import (
    EpubCheckInstallError,
    EpubCheckInstallResult,
    install_epubcheck,
    managed_epubcheck_jar,
    managed_epubcheck_root,
)
from .release import EPUBCHECK_VERSION
from .runner import (
    EpubCheckExecutionError,
    EpubCheckResult,
    EpubCheckRunner,
    EpubCheckUnavailable,
    resolve_epubcheck_command,
)

__all__ = [
    "EPUBCHECK_VERSION",
    "EpubCheckExecutionError",
    "EpubCheckInstallError",
    "EpubCheckInstallResult",
    "EpubCheckResult",
    "EpubCheckRunner",
    "EpubCheckUnavailable",
    "install_epubcheck",
    "managed_epubcheck_jar",
    "managed_epubcheck_root",
    "resolve_epubcheck_command",
]
