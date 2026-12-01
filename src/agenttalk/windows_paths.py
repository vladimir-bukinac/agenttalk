"""Path-free explanations for confirmed Windows path length failures."""

import errno
import os

WINDOWS_PATH_TOO_LONG = (
    "The path is too long for this Windows setting. Use a shorter store path, "
    "or enable long paths in Windows and Git core.longpaths."
)


def windows_length_diagnostic(*, error=None, git_stderr=None):
    """Return advice only for a confirmed error; never include the failing path."""
    if os.name != "nt":
        return None
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, OSError):
            if getattr(error, "winerror", None) == 206 or error.errno == errno.ENAMETOOLONG:
                return WINDOWS_PATH_TOO_LONG
            break
        error = error.__cause__
    if isinstance(git_stderr, str):
        for line in git_stderr.splitlines():
            if line.strip().lower().endswith((": filename too long", ": file name too long")):
                return WINDOWS_PATH_TOO_LONG
    return None
