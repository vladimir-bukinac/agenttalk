"""#968: the warning for a capacity reading that cannot be used names the real cause and fitting advice.

Two causes, because they need different help:
- the content is damaged (not text, not JSON, not an object, or nested too deeply): the seat can publish a new
  reading, which replaces the file;
- the file is there but cannot be opened (no access, a folder in its place, another system error): publishing may
  fail the same way, so the advice is to check the file and its permissions.
Bytes that are not text belong to the first group: the file opened, and what is inside is damaged.
"""

import json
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


DAMAGED = {
    "not_json": _not_json,
    "not_an_object": _not_an_object,
    "not_text": _not_text,
    "nested_too_deeply": _nested_too_deeply,
}
CANNOT_OPEN = {
    "a_folder_in_its_place": _a_folder_in_its_place,
    "no_access": _refused(PermissionError(13, "injected denial")),
    "another_system_error": _refused(OSError(5, "injected sharing violation")),
}
CASES = [(name, "damaged", make) for name, make in DAMAGED.items()] + [
    (name, "cannot_open", make) for name, make in CANNOT_OPEN.items()
]
CASE_IDS = [name for name, _, _ in CASES]


def _store(tmp_path, monkeypatch, make, *, with_good_seat=True):
    store = Store(tmp_path)
    store.init(["alpha", "beta"] if with_good_seat else ["alpha"])
    if with_good_seat:
        store.write_capacity("beta", GOOD_READING)
    make(store.state_dir / "alpha.capacity.json", monkeypatch)
    return store


def _status_warnings(tmp_path, capsys, as_json):
    capsys.readouterr()
    assert cli.main(["--root", str(tmp_path), "status"] + (["--json"] if as_json else [])) == 0
    output = capsys.readouterr().out
    return "\n".join(json.loads(output)["warnings"]) if as_json else output


def _capacity_output(tmp_path, capsys):
    capsys.readouterr()
    assert cli.main(["--root", str(tmp_path), "capacity"]) == 0
    return capsys.readouterr().out


def _assert_names_the_cause(output, cause):
    if cause == "damaged":
        assert "the capacity reading for alpha is damaged" in output
        assert "agenttalk capacity refresh --for alpha" in output  # publishing a new reading replaces the file
        assert "could not be opened" not in output and "permissions" not in output
    else:
        assert "the capacity reading for alpha could not be opened" in output
        assert ".agenttalk/state/alpha.capacity.json" in output and "permissions" in output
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


@pytest.mark.parametrize("as_json", [False, True], ids=["plain", "json"])
@pytest.mark.parametrize("case,cause,make", CASES, ids=CASE_IDS)
def test_status_names_the_cause_of_an_unusable_capacity_reading(
    tmp_path, monkeypatch, capsys, case, cause, make, as_json
):
    _store(tmp_path, monkeypatch, make)
    output = _status_warnings(tmp_path, capsys, as_json)
    _assert_names_the_cause(output, cause)
    assert "capacity reading for beta" not in output


@pytest.mark.parametrize("with_good_seat", [True, False], ids=["beside_a_good_reading", "the_only_reading"])
@pytest.mark.parametrize("case,cause,make", CASES, ids=CASE_IDS)
def test_capacity_names_the_cause_of_an_unusable_capacity_reading(
    tmp_path, monkeypatch, capsys, case, cause, make, with_good_seat
):
    _store(tmp_path, monkeypatch, make, with_good_seat=with_good_seat)
    output = _capacity_output(tmp_path, capsys)
    assert "WARN: the capacity reading for alpha" in output
    _assert_names_the_cause(output, cause)


def test_a_seat_name_in_the_cannot_open_advice_is_shown_escaped(tmp_path, monkeypatch):
    # The name comes from a file name; the advice repeats it in the file path, so it is escaped there too.
    lines = cli._unreadable_capacity_warnings([("al‮ha", "cannot_open"), ("al‮ha", "damaged")])
    assert all("‮" not in line and "al\\u202eha" in line for line in lines)
