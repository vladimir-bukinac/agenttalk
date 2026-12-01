"""Per-seat scratch root resolution (#148).

Every piece of temporary work a seat creates (pytest base-temps, review
worktrees, service data directories, reply-draft probes) should live under
one predictable root instead of sprawling into the repository root, the OS
temp dir, or `.worktrees/`. This module resolves that root; `janitor.py`
cleans it (and the legacy locations) up.

Config (optional, `.agenttalk/config.json`, key `"scratch"`):

    {"scratch": "D:/custom/scratch/root"}

or the long form (any key may be omitted; unset keys take the default):

    {"scratch": {"root": "D:/custom/scratch/root", "keep_days": 3}}

No config, or no `"scratch"` key: use the default (a sibling `atk-scratch`
directory). An unreadable or malformed config stops settings-dependent work.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

DEFAULT_KEEP_DAYS = 3

# A resolved agent/task path segment is used to build a filesystem path -
# reject anything that could escape the scratch root (path separators,
# `..`, empty) rather than silently sanitizing it into something else.
_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


class ScratchSettingsReadError(OSError):
    """Scratch settings could not be read or parsed safely."""


def _read_scratch_config(project_root: Path) -> dict:
    """Read scratch settings, using defaults only when the file is proven missing."""
    config_path = project_root / ".agenttalk" / "config.json"
    try:
        text = config_path.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        try:
            config_path.lstat()
        except FileNotFoundError:
            try:
                config_path.parent.lstat()
            except FileNotFoundError:
                if project_root.is_dir():
                    return {}
            except OSError:
                pass
            else:
                if config_path.parent.is_dir():
                    return {}
        except OSError:
            pass
        raise ScratchSettingsReadError("could not read scratch settings (file location is uncertain)") from exc
    except (OSError, UnicodeError) as exc:
        raise ScratchSettingsReadError(f"could not read scratch settings ({type(exc).__name__})") from exc
    try:
        raw = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ScratchSettingsReadError("could not read scratch settings (invalid JSON)") from exc
    if not isinstance(raw, dict):
        raise ScratchSettingsReadError("could not read scratch settings (settings are not an object)")
    scratch = raw.get("scratch", {})
    if isinstance(scratch, str) and scratch:
        return {"root": scratch}
    if isinstance(scratch, dict):
        return scratch
    raise ScratchSettingsReadError("could not read scratch settings (scratch has the wrong type)")


def default_scratch_root(project_root: Path) -> Path:
    """The sibling `atk-scratch` directory next to the project root."""
    return project_root.parent / "atk-scratch"


def resolve_scratch_root(project_root: Path) -> Path:
    """Resolve the scratch root for a project: configured `"scratch"."root"`,
    else the default sibling directory. Does not create it."""
    project_root = Path(project_root).resolve()
    cfg = _read_scratch_config(project_root)
    root = cfg.get("root")
    if isinstance(root, str) and root.strip():
        return Path(root).resolve()
    return default_scratch_root(project_root)


def resolve_keep_days(project_root: Path) -> int:
    cfg = _read_scratch_config(project_root)
    keep_days = cfg.get("keep_days")
    if isinstance(keep_days, int) and keep_days >= 0:
        return keep_days
    return DEFAULT_KEEP_DAYS


def validate_segment(name: str, *, label: str) -> str:
    if not _SAFE_SEGMENT.match(name):
        raise ValueError(
            f"{label} {name!r} is not a safe scratch path segment "
            f"(letters/digits/-._ only, must not start with one of -._)"
        )
    return name


def agent_scratch_dir(project_root: Path, agent: str, *, create: bool = True) -> Path:
    """`<scratch_root>/<agent>/`."""
    validate_segment(agent, label="agent name")
    path = resolve_scratch_root(project_root) / agent
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path


def task_scratch_dir(
    project_root: Path, agent: str, task: str | None, *, create: bool = True
) -> Path:
    """`<scratch_root>/<agent>/<task>` (task defaults to `"default"`)."""
    task = task if task else "default"
    validate_segment(task, label="task id")
    path = agent_scratch_dir(project_root, agent, create=create) / task
    if create:
        path.mkdir(parents=True, exist_ok=True)
    return path
