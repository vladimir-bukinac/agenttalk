"""#968: the warning for a capacity reading that cannot be used names the real cause and fitting advice.

Two causes, because they need different help:
- the content is damaged (not text, not JSON, not an object, or nested too deeply): the seat can publish a new
  reading, which replaces the file;
- the file is there but cannot be opened or read (no access, a folder in its place, an I/O error while reading,
  another system error): publishing may fail the same way, so the advice is to check that file, named by its full
  path in the store actually used, and its permissions.
Bytes that are not text belong to the first group: the file opened and was read, and what is inside is damaged.
"""

import json
import re
from pathlib import Path

import pytest

from agenttalk import cli
from agenttalk.store import Store

GOOD_READING = {
    "source_agent": "beta",
    "observed_at": "2026-06-09T08:00:00Z",
    "source": "codex_rollout",
    "primary_used_percent": 12.0,
    "confidence": "observed",
}
FORCED_DEEP = '{"force_recursion": true}'


def _not_json(path, monkeypatch):
    path.write_text("{not json", encoding="utf-8")


def _not_an_object(path, monkeypatch):
    path.write_text("[1, 2]", encoding="utf-8")


def _not_text(path, monkeypatch):
    path.write_bytes(b"\xff\xfe\x00{")


def _nested_too_deeply(path, monkeypatch):
    path.write_text(FORCED_DEEP, encoding="utf-8")
    original = json.loads

    def loads(value, *args, **kwargs):
        if value == FORCED_DEEP:
            raise RecursionError("forced decoder failure")
        return original(value, *args, **kwargs)

    monkeypatch.setattr(json, "loads", loads)


def _a_folder_in_its_place(path, monkeypatch):
    path.mkdir()


def _refused(error):
    def make(path, monkeypatch):
        path.write_text("{}", encoding="utf-8")
        original = Path.read_text

        def read_text(self, *args, **kwargs):
            if self == path:
                raise error
            return original(self, *args, **kwargs)

        monkeypatch.setattr(Path, "read_text", read_text)

    return make


OPENED = []  # the paths whose open succeeded before the read failed (read_fails_after_open)


class _ReadFails:
    """An opened file whose read fails, as a device I/O error does after a successful open."""

    def __init__(self, handle):
        self._handle = handle

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._handle.close()
        return False

    def read(self, *args):
        raise OSError(5, "injected I/O error while reading")


def _read_fails_after_open(path, monkeypatch):
    path.write_text("{}", encoding="utf-8")
    original = Path.open

    def open_(self, *args, **kwargs):
        handle = original(self, *args, **kwargs)  # the real open: it succeeds
        if self == path:
            OPENED.append(self)
            return _ReadFails(handle)
        return handle

    monkeypatch.setattr(Path, "open", open_)


DAMAGED = {
    "not_json": _not_json,
    "not_an_object": _not_an_object,
    "not_text": _not_text,
    "nested_too_deeply": _nested_too_deeply,
}
CANNOT_OPEN_OR_READ = {
    "a_folder_in_its_place": _a_folder_in_its_place,
    "no_access": _refused(PermissionError(13, "injected denial")),
    "another_system_error": _refused(OSError(5, "injected sharing violation")),
    "read_fails_after_open": _read_fails_after_open,
}
CASES = [(name, "damaged", make) for name, make in DAMAGED.items()] + [
    (name, "cannot_open_or_read", make) for name, make in CANNOT_OPEN_OR_READ.items()
]
CASE_IDS = [name for name, _, _ in CASES]


def _store(root, monkeypatch, make, *, with_good_seat=True):
    store = Store(root)
    store.init(["alpha", "beta"] if with_good_seat else ["alpha"])
    if with_good_seat:
        store.write_capacity("beta", GOOD_READING)
    make(store.state_dir / "alpha.capacity.json", monkeypatch)
    return store


def _run(argv, capsys):
    capsys.readouterr()
    assert cli.main(argv) == 0
    output = capsys.readouterr().out
    return "\n".join(json.loads(output)["warnings"]) if "--json" in argv else output


def _status_warnings(root, capsys, as_json, show_personal=False):
    extra = (["--json"] if as_json else []) + (["--show-personal"] if show_personal else [])
    return _run(["--root", str(root), "status"] + extra, capsys)


def _capacity_output(root, capsys):
    return _run(["--root", str(root), "capacity"], capsys)


# `status` hides the project and home folders unless --show-personal is given, so there the file is named from the
# store root it used, written as <root> (or <home>), never from the current folder.
HIDDEN_FILE = re.compile(
    r"check the file <(?:root|home)>(?:[\\/][^\n]*)?[\\/]\.agenttalk[\\/]state[\\/]alpha\.capacity\.json "
    r"and its permissions"
)


def _assert_names_the_cause(output, cause, store, *, hidden=False):
    if cause == "damaged":
        assert "the capacity reading for alpha is damaged" in output
        assert "agenttalk capacity refresh --for alpha" in output  # publishing a new reading replaces the file
        assert "could not be opened" not in output and "permissions" not in output
    else:
        assert "the capacity reading for alpha could not be opened or read" in output
        # the file in the store actually used: never a path a reader would take from the current folder
        if hidden:
            assert HIDDEN_FILE.search(output) and str(store.root) not in output
        else:
            assert f"check the file {store.state_dir / 'alpha.capacity.json'} and its permissions" in output
        assert "damaged" not in output
        assert "publish a new one" not in output  # it may fail the same way, so it is not promised


@pytest.mark.parametrize("case,cause,make", CASES, ids=CASE_IDS)
def test_the_checked_reader_keeps_the_cause_and_the_other_readers_are_unchanged(
    tmp_path, monkeypatch, case, cause, make
):
    store = _store(tmp_path, monkeypatch, make)
    assert store.read_capacities_checked() == ({"beta": GOOD_READING}, [("alpha", cause)])
    assert store.read_capacity("alpha") is None
    assert store.read_all_capacities() == {"beta": GOOD_READING}


@pytest.mark.parametrize("show_personal", [False, True], ids=["folders_hidden", "show_personal"])
@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("case,cause,make", CASES, ids=CASE_IDS)
def test_status_names_the_cause_of_an_unusable_capacity_reading(
    tmp_path, monkeypatch, capsys, case, cause, make, as_json, show_personal
):
    store = _store(tmp_path, monkeypatch, make)
    output = _status_warnings(tmp_path, capsys, as_json, show_personal)
    _assert_names_the_cause(output, cause, store, hidden=not show_personal)
    assert "capacity reading for beta" not in output


@pytest.mark.parametrize("with_good_seat", [True, False], ids=["beside_a_good_reading", "the_only_reading"])
@pytest.mark.parametrize("case,cause,make", CASES, ids=CASE_IDS)
def test_capacity_names_the_cause_of_an_unusable_capacity_reading(
    tmp_path, monkeypatch, capsys, case, cause, make, with_good_seat
):
    store = _store(tmp_path, monkeypatch, make, with_good_seat=with_good_seat)
    output = _capacity_output(tmp_path, capsys)
    assert "WARN: the capacity reading for alpha" in output
    _assert_names_the_cause(output, cause, store)


def test_a_read_failure_after_a_successful_open_is_not_called_damaged(tmp_path, monkeypatch, capsys):
    # The file opened; only the read failed. That is not damaged content, so no "publish a new one".
    OPENED.clear()
    store = _store(tmp_path, monkeypatch, _read_fails_after_open)
    assert store.read_capacities_checked()[1] == [("alpha", "cannot_open_or_read")]
    assert OPENED == [store.state_dir / "alpha.capacity.json"]
    _assert_names_the_cause(_status_warnings(tmp_path, capsys, False), "cannot_open_or_read", store, hidden=True)


WAYS_TO_PICK_THE_STORE = ["--root from another folder", "AGENTTALK_ROOT from another folder", "a folder below it"]


@pytest.mark.parametrize(
    "command",
    [["status"], ["status", "--json"], ["status", "--show-personal"], ["capacity"]],
    ids=["status", "status_json", "status_show_personal", "capacity"],
)
@pytest.mark.parametrize("how", WAYS_TO_PICK_THE_STORE)
def test_the_file_to_check_is_the_one_in_the_store_used_not_the_current_folder(
    tmp_path, monkeypatch, capsys, how, command
):
    project = tmp_path / "project"
    project.mkdir()
    store = _store(project, monkeypatch, _refused(PermissionError(13, "injected denial")))
    elsewhere = tmp_path / "elsewhere"
    (elsewhere / ".agenttalk" / "state").mkdir(parents=True)  # a folder where the relative path would be wrong
    below = project / "src" / "deeper"
    below.mkdir(parents=True)
    argv = list(command)
    if how == "--root from another folder":
        monkeypatch.chdir(elsewhere)
        argv = ["--root", str(project)] + argv
    elif how == "AGENTTALK_ROOT from another folder":
        monkeypatch.chdir(elsewhere)
        monkeypatch.setenv("AGENTTALK_ROOT", str(project))
    else:
        monkeypatch.chdir(below)
    output = _run(argv, capsys)
    hidden = command[0] == "status" and "--show-personal" not in command
    _assert_names_the_cause(output, "cannot_open_or_read", store, hidden=hidden)
    assert str(Path.cwd()) not in output.replace(str(project), "")  # the current folder is never the place named


def test_a_seat_name_in_the_cannot_open_advice_is_shown_escaped(tmp_path):
    # The name comes from a file name; the advice repeats it in the file path, so it is escaped there too.
    store = Store(tmp_path)
    lines = cli._unreadable_capacity_warnings(store, [("al‮ha", "cannot_open_or_read"), ("al‮ha", "damaged")])
    assert all("‮" not in line and "al\\u202eha" in line for line in lines)
