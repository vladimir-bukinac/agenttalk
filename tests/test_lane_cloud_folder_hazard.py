"""#972: the removal check walks into cloud-synced folders, and never into links.

Before a lane's checkout is removed, `_lane_checkout_hazard` walks it for an agenttalk store (or a link the removal
could follow). It treated every Windows reparse point as a link and never went inside one, but a cloud-synced folder
(OneDrive files on demand, for example) is a reparse point too, and an ordinary folder: a store kept below it was not
seen, and the removal deleted it. The walk now decides "link" by #790/#893's rule (a symbolic link, or a reparse point
whose tag names another place), walks every other folder read-only, and never lists a folder whose contents are only
online (listing it would download them): the removal then keeps the checkout and says why.

No real cloud provider is needed: a seam wraps the directory listing (`os.scandir`) so that one folder's own entry,
read without following links, reports what Windows reports for a cloud placeholder (the directory and reparse
attributes and the cloud-files tag 0x9000001A). The seam also records every folder that was listed. The fake entries
carry only the fields Windows supplies (`st_mode`, `st_file_attributes`, `st_reparse_tag`). Real junctions are used
where the test is about them (Windows only)."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from types import SimpleNamespace

import pytest

from agenttalk import cli, lanes
from agenttalk.store import Store
from test_lane_checkout_paths import _assert_untouched, _link_directory

DIRECTORY, REPARSE = 0x10, 0x400
RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS = 0x00040000, 0x00400000
CLOUD_TAG = 0x9000001A  # IO_REPARSE_TAG_CLOUD_6: high bit set, no name-surrogate bit
JUNCTION_TAG, SYMLINK_TAG, UNKNOWN_SURROGATE_TAG = 0xA0000003, 0xA000000C, 0xA0000FFF
NOT_LOCAL = "contents are not on this computer"


def _entry(tag: int, *, extra: int = 0) -> SimpleNamespace:
    """A folder's own entry as Windows reports it for a reparse folder with `tag` (read without following links)."""
    return SimpleNamespace(
        st_mode=stat.S_IFDIR | 0o777, st_file_attributes=DIRECTORY | REPARSE | extra, st_reparse_tag=tag
    )


class _SeamEntry:
    def __init__(self, real, info):
        self._real, self._info = real, info
        self.name, self.path = real.name, real.path

    def stat(self, *, follow_symlinks=True):
        if self._info is not None and not follow_symlinks:
            return self._info
        return self._real.stat(follow_symlinks=follow_symlinks)

    def __getattr__(self, name):
        return getattr(self._real, name)


def _seam(monkeypatch, fakes: dict[Path, SimpleNamespace]) -> list[str]:
    """Wrap the directory listing: the entries named in `fakes` report the given entry; every folder listed is
    recorded (normalised), and returned, so a test can show a folder was never listed."""
    real_scandir = os.scandir
    by_path = {os.path.normcase(str(path)): info for path, info in fakes.items()}
    listed: list[str] = []

    class _Listing:
        def __init__(self, where):
            if not isinstance(where, int):  # a descriptor (other code may list one) names no path to record
                listed.append(os.path.normcase(os.fspath(where)))
            self._it = real_scandir(where)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._it.close()

        def close(self):
            self._it.close()

        def __iter__(self):
            for entry in self._it:
                yield _SeamEntry(entry, by_path.get(os.path.normcase(entry.path)))

    monkeypatch.setattr(os, "scandir", lambda where=".": _Listing(where))
    return listed


def _checkout(tmp_path: Path) -> Path:
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    (checkout / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")  # a linked checkout's own `.git` file
    return checkout


# ------------------------------------------------------------------ 1-3: a cloud folder is an ordinary folder


def test_a_store_two_levels_below_a_cloud_folder_is_found(tmp_path, monkeypatch):
    checkout = _checkout(tmp_path)
    store = checkout / "cloud-synced" / "sub" / ".agenttalk"
    store.mkdir(parents=True)
    _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG)})

    assert cli._lane_checkout_hazard(str(checkout)) == ("store", str(store))


def test_a_store_named_cloud_folder_is_a_store_not_a_link(tmp_path, monkeypatch):
    checkout = _checkout(tmp_path)
    (checkout / "sub" / ".agenttalk").mkdir(parents=True)
    _seam(monkeypatch, {checkout / "sub" / ".agenttalk": _entry(CLOUD_TAG)})

    assert cli._lane_checkout_hazard(str(checkout)) == ("store", str(checkout / "sub" / ".agenttalk"))


def test_a_cloud_folder_with_no_store_is_walked_and_gives_none(tmp_path, monkeypatch):
    checkout = _checkout(tmp_path)
    (checkout / "cloud-synced" / "sub").mkdir(parents=True)
    (checkout / "cloud-synced" / "sub" / "notes.txt").write_text("synced\n", encoding="utf-8")
    listed = _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG)})

    assert cli._lane_checkout_hazard(str(checkout)) is None
    assert os.path.normcase(str(checkout / "cloud-synced" / "sub")) in listed  # it really was walked


# ------------------------------------------------------------------ 4: contents only online: never listed


@pytest.mark.parametrize("recall", [RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS], ids=["recall-on-open", "recall-on-access"])
def test_a_cloud_folder_whose_contents_are_only_online_is_never_listed(tmp_path, monkeypatch, recall):
    checkout = _checkout(tmp_path)
    (checkout / "cloud-synced" / "sub" / ".agenttalk").mkdir(parents=True)
    listed = _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG, extra=recall)})

    with pytest.raises(OSError, match=NOT_LOCAL) as caught:
        cli._lane_checkout_hazard(str(checkout))

    assert "cloud-synced" in str(caught.value)
    assert os.path.normcase(str(checkout / "cloud-synced")) not in listed  # listing it would download it


@pytest.mark.parametrize("recall", [RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS], ids=["recall-on-open", "recall-on-access"])
def test_the_removal_adapter_keeps_a_checkout_with_an_online_only_folder_and_says_why(tmp_path, monkeypatch, recall):
    from test_lanes import _assign_worktree, _repo

    root, base = _repo(tmp_path)
    checkout = Path(_assign_worktree(root, base, "cloudy")["worktree_path"])
    (checkout / "cloud-synced" / "sub").mkdir(parents=True)
    Store(checkout / "cloud-synced" / "sub").init(["lead"])
    kept = checkout / "cloud-synced" / "sub" / ".agenttalk" / "independent-data.txt"
    kept.write_text("independent store data\n", encoding="utf-8")
    _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG, extra=recall)})

    rc, _out, reason = cli._git_write(root, ["worktree", "remove", "--", str(checkout)])

    assert rc == 1 and NOT_LOCAL in reason and "the worktree was not removed" in reason
    assert kept.read_text(encoding="utf-8") == "independent store data\n"
    _assert_untouched(checkout)


# ------------------------------------------------------------------ 5: name surrogates are never walked into


@pytest.mark.parametrize(
    "tag", [JUNCTION_TAG, SYMLINK_TAG, UNKNOWN_SURROGATE_TAG], ids=["junction", "symbolic-link", "unknown-surrogate"]
)
def test_a_name_surrogate_is_never_walked_into(tmp_path, monkeypatch, tag):
    checkout = _checkout(tmp_path)
    (checkout / "linked" / "sub" / ".agenttalk").mkdir(parents=True)
    listed = _seam(monkeypatch, {checkout / "linked": _entry(tag)})

    hazard = cli._lane_checkout_hazard(str(checkout))

    assert hazard != ("store", str(checkout / "linked" / "sub" / ".agenttalk"))  # never reached through the link
    assert os.path.normcase(str(checkout / "linked")) not in listed


# ------------------------------------------------------------------ 6: real junctions (Windows)


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows only")
def test_a_real_junction_out_of_the_checkout_is_a_link(tmp_path):
    checkout = _checkout(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    _link_directory(checkout / "out", outside)

    assert cli._lane_checkout_hazard(str(checkout)) == ("link", str(checkout / "out"))


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows only")
def test_a_real_junction_inside_is_passed_over_and_its_target_is_walked_at_its_own_place(tmp_path, monkeypatch):
    checkout = _checkout(tmp_path)
    (checkout / "target" / ".agenttalk").mkdir(parents=True)
    _link_directory(checkout / "inner-link", checkout / "target")
    listed = _seam(monkeypatch, {})

    assert cli._lane_checkout_hazard(str(checkout)) == ("store", str(checkout / "target" / ".agenttalk"))
    assert os.path.normcase(str(checkout / "inner-link")) not in listed  # the link itself is never listed
    os.rmdir(checkout / "inner-link")  # removing the junction removes only the link
    assert (checkout / "target" / ".agenttalk").is_dir()


# ------------------------------------------------------------------ 7: end to end, through lane abandon


def test_lane_abandon_keeps_a_checkout_with_a_store_below_a_cloud_folder(tmp_path, monkeypatch, capsys):
    from test_lanes import _assign_worktree, _repo

    root, base = _repo(tmp_path)
    checkout = Path(_assign_worktree(root, base, "cloudy")["worktree_path"])
    (checkout / "cloud-synced" / "sub").mkdir(parents=True)
    Store(checkout / "cloud-synced" / "sub").init(["lead"])
    kept = checkout / "cloud-synced" / "sub" / ".agenttalk" / "independent-data.txt"
    kept.write_text("independent store data\n", encoding="utf-8")
    _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG)})
    capsys.readouterr()

    cli.main(["--root", str(root), "lane", "abandon", "--id", "cloudy"])

    said = capsys.readouterr()
    assert kept.read_text(encoding="utf-8") == "independent store data\n"  # the store, not only the exit code
    _assert_untouched(checkout)
    assert "holds a store of its own" in said.err + said.out
    assert lanes.load_lanes(Store(root))["lanes"]["cloudy"]["worktree_state"] != lanes.STATUS_ABANDONED


@pytest.mark.parametrize("recall", [RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS], ids=["recall-on-open", "recall-on-access"])
def test_lane_abandon_keeps_a_checkout_with_an_online_only_cloud_folder_and_says_why(
    tmp_path, monkeypatch, capsys, recall
):
    from test_lanes import _assign_worktree, _repo

    root, base = _repo(tmp_path)
    checkout = Path(_assign_worktree(root, base, "cloudy")["worktree_path"])
    (checkout / "cloud-synced" / "sub").mkdir(parents=True)
    Store(checkout / "cloud-synced" / "sub").init(["lead"])
    kept = checkout / "cloud-synced" / "sub" / ".agenttalk" / "independent-data.txt"
    kept.write_text("independent store data\n", encoding="utf-8")
    listed = _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG, extra=recall)})
    capsys.readouterr()

    cli.main(["--root", str(root), "lane", "abandon", "--id", "cloudy"])

    said = capsys.readouterr()
    assert kept.read_text(encoding="utf-8") == "independent store data\n"
    _assert_untouched(checkout)
    assert NOT_LOCAL in said.err + said.out
    assert os.path.normcase(str(checkout / "cloud-synced")) not in listed


# ------------------------------------------------------------------ controls: ordinary folders, as before


def test_an_ordinary_store_and_an_ordinary_empty_checkout_are_judged_as_before(tmp_path, monkeypatch):
    checkout = _checkout(tmp_path)
    (checkout / "plain" / "deeper").mkdir(parents=True)
    _seam(monkeypatch, {})
    assert cli._lane_checkout_hazard(str(checkout)) is None
    (checkout / "plain" / "deeper" / ".agenttalk").mkdir()
    assert cli._lane_checkout_hazard(str(checkout)) == ("store", str(checkout / "plain" / "deeper" / ".agenttalk"))
