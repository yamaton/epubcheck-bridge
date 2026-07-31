# epubcheck-bridge

`epubcheck-bridge` installs a pinned, checksum-verified copy of the official
[EPUBCheck](https://github.com/w3c/epubcheck) distribution into the active
Python environment and exposes the upstream command as `epubcheck`.

It is a bridge to the official Java implementation, not a reimplementation of
EPUB validation. This project is not affiliated with or endorsed by W3C or the
DAISY Consortium.

## Requirements

- Python 3.10 or newer
- Java available as `java` on `PATH`
- Network access when installing the pinned EPUBCheck distribution

## Installation

Add the package to a project, then explicitly install its pinned EPUBCheck
release:

```console
uv add --dev "epubcheck-bridge @ git+https://github.com/yamaton/epubcheck-bridge.git@v0.1.0"
uv run epubcheck-install
uv run epubcheck --version
```

The installer places the official distribution below the active environment's
`share/epubcheck-bridge/` directory. Re-running it is a no-op when the expected
version and checksum are already installed.

The download is explicit rather than an install hook or a first-run side
effect. This keeps dependency installation predictable and lets offline
validation fail with an actionable message.

## Usage

All arguments and the exit status are forwarded to the official command:

```console
uv run epubcheck book.epub
uv run epubcheck --json report.json book.epub
```

Python callers can request a structured result:

```python
from epubcheck_bridge import EpubCheckRunner

result = EpubCheckRunner().validate("book.epub")
if not result.passed:
    raise SystemExit(
        f"{result.fatals} fatal, {result.errors} error, {result.warnings} warning"
    )
```

Set `EPUBCHECK_JAR` to a JAR path or `EPUBCHECK` to an executable path to
override the managed installation. A separately installed `epubcheck` command
on `PATH` is used as a fallback.

## Release policy

The upstream EPUBCheck version, archive URL, byte size, and SHA-256 digest are
pinned in the package. Updating EPUBCheck requires a reviewed
`epubcheck-bridge` release; runtime commands never resolve a moving "latest"
download.

The EPUBCheck archive is downloaded directly from the upstream W3C GitHub
release and retains its own license files. It is not bundled in this Python
distribution.
