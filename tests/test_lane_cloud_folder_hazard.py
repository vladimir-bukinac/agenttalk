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


def _seam(monkeypatch, fakes: dict[Path, SimpleNamespace], *, after: dict[Path, object] | None = None) -> list[str]:
    """Wrap the directory listing: the entries named in `fakes` report the given entry; every folder listed is
    recorded (normalised), and returned, so a test can show a folder was never listed. `after` maps a folder to a
    callable run once when that folder's listing is closed (a change made between reading a queued folder's entry in
    its parent and listing that folder itself)."""
    real_scandir = os.scandir
    by_path = {os.path.normcase(str(path)): info for path, info in fakes.items()}
    pending_after = {os.path.normcase(str(path)): action for path, action in (after or {}).items()}
    listed: list[str] = []

    class _Listing:
        def __init__(self, where):
            self._where = None if isinstance(where, int) else os.path.normcase(os.fspath(where))
            if self._where is not None:  # a descriptor (other code may list one) names no path to record
                listed.append(self._where)
            self._it = real_scandir(where)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            self._it.close()
            action = pending_after.pop(self._where, None)
            if action is not None:
                action()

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
    root, checkout = _cloud_store_lane(tmp_path)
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
    root, checkout = _cloud_store_lane(tmp_path)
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
    root, checkout = _cloud_store_lane(tmp_path)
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


# ------------------------------------------------------------------ fix round 1: a queued folder is read again first
#
# The maintainers' reader: a folder the walk has queued (a cloud folder, or an ordinary one) can be replaced by a
# junction between reading its entry in its parent and listing it, and the walk then listed the junction's target.
# Just before a queued folder is listed, its own entry is read again without following links: if it is now a link,
# no longer a folder, online only, or a different folder (#893's identity: device and file ID), nothing is listed and
# the checkout is kept with a reason.


CHANGED = "changed while the checkout was being checked"
ADVICE_SYNC = "let that folder sync to this computer"


def _swap_for_a_junction(folder: Path, outside: Path, moved: Path):
    """The swap: `folder` is moved away and a junction to `outside` takes its name."""

    def swap():
        folder.rename(moved)
        _link_directory(folder, outside)

    return swap


@pytest.mark.skipif(os.name != "nt", reason="the swap uses a real junction (Windows only)")
@pytest.mark.parametrize("kind", ["cloud", "ordinary"])
def test_r1_a_queued_folder_swapped_for_a_junction_before_it_is_listed_is_refused(tmp_path, monkeypatch, kind):
    checkout = _checkout(tmp_path)
    queued = checkout / "synced"
    queued.mkdir()
    outside = tmp_path / "outside"
    (outside / ".agenttalk").mkdir(parents=True)  # what the junction leads to: another store
    (outside / ".agenttalk" / "marker.txt").write_text("outside\n", encoding="utf-8")
    fakes = {queued: _entry(CLOUD_TAG)} if kind == "cloud" else {}
    listed = _seam(monkeypatch, fakes, after={checkout: _swap_for_a_junction(queued, outside, tmp_path / "moved")})

    with pytest.raises(OSError, match=CHANGED) as caught:
        cli._lane_checkout_hazard(str(checkout))

    assert "synced" in str(caught.value)
    assert os.path.normcase(str(queued)) not in listed  # the junction was never listed
    assert os.path.normcase(str(outside)) not in listed and os.path.normcase(str(outside / ".agenttalk")) not in listed
    assert (outside / ".agenttalk" / "marker.txt").read_text(encoding="utf-8") == "outside\n"


@pytest.mark.parametrize("kind", ["cloud", "ordinary"])
def test_r1_a_queued_folder_replaced_by_another_real_folder_is_refused(tmp_path, monkeypatch, kind):
    """Not a link at all: another folder under the same name is a different folder (its identity changed)."""
    checkout = _checkout(tmp_path)
    queued = checkout / "synced"
    queued.mkdir()

    def replace():
        queued.rename(tmp_path / "moved")
        (queued / ".agenttalk").mkdir(parents=True)  # a new folder, with a store in it

    fakes = {queued: _entry(CLOUD_TAG)} if kind == "cloud" else {}
    listed = _seam(monkeypatch, fakes, after={checkout: replace})

    with pytest.raises(OSError, match=CHANGED):
        cli._lane_checkout_hazard(str(checkout))

    assert os.path.normcase(str(queued)) not in listed


def test_r1_a_queued_folder_that_becomes_online_only_is_not_listed(tmp_path, monkeypatch):
    """The no-download rule holds at the second read too."""
    checkout = _checkout(tmp_path)
    queued = checkout / "synced"
    queued.mkdir()
    real_lstat = os.lstat
    state = {"online_only": False}

    def lstat(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        if state["online_only"] and os.path.normcase(os.fspath(path)) == os.path.normcase(str(queued)):
            return SimpleNamespace(
                st_mode=info.st_mode,
                st_dev=info.st_dev,
                st_ino=info.st_ino,
                st_file_attributes=DIRECTORY | REPARSE | RECALL_ON_DATA_ACCESS,
                st_reparse_tag=CLOUD_TAG,
            )
        return info

    monkeypatch.setattr(os, "lstat", lstat)
    listed = _seam(monkeypatch, {}, after={checkout: lambda: state.update(online_only=True)})

    with pytest.raises(OSError, match=NOT_LOCAL):
        cli._lane_checkout_hazard(str(checkout))

    assert os.path.normcase(str(queued)) not in listed


def test_r1_an_unchanged_queued_folder_is_still_walked(tmp_path, monkeypatch):
    """The control: the second read finds the same folder, and the store below it is found as before."""
    checkout = _checkout(tmp_path)
    (checkout / "synced" / "deeper" / ".agenttalk").mkdir(parents=True)
    listed = _seam(monkeypatch, {checkout / "synced": _entry(CLOUD_TAG)})

    assert cli._lane_checkout_hazard(str(checkout)) == ("store", str(checkout / "synced" / "deeper" / ".agenttalk"))
    assert os.path.normcase(str(checkout / "synced" / "deeper")) in listed


@pytest.mark.skipif(os.name != "nt", reason="the swap uses a real junction (Windows only)")
def test_r1_lane_abandon_keeps_a_checkout_whose_folder_is_swapped_for_a_junction_and_says_why(
    tmp_path, monkeypatch, capsys
):
    from test_lanes import _assign_worktree, _repo

    root, base = _repo(tmp_path)
    checkout = Path(_assign_worktree(root, base, "swapped")["worktree_path"])
    queued = checkout / "synced"
    queued.mkdir()
    outside = tmp_path / "outside"
    (outside / "keep.txt").parent.mkdir(parents=True)
    (outside / "keep.txt").write_text("outside data\n", encoding="utf-8")
    _seam(
        monkeypatch,
        {queued: _entry(CLOUD_TAG)},
        after={checkout: _swap_for_a_junction(queued, outside, tmp_path / "moved")},
    )
    capsys.readouterr()

    cli.main(["--root", str(root), "lane", "abandon", "--id", "swapped"])

    said = capsys.readouterr()
    _assert_untouched(checkout)
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "outside data\n"
    assert CHANGED in said.err + said.out


# ------------------------------------------------------------------ fix round 1: the advice from both stop points


def test_r1_lane_abandon_prints_the_sync_advice_when_the_first_check_stops(tmp_path, monkeypatch, capsys):
    """`lane abandon` stops in the verification before the removal (`_verify_lane_worktree`): the advice is there."""
    from test_lanes import _assign_worktree, _repo

    root, base = _repo(tmp_path)
    checkout = Path(_assign_worktree(root, base, "cloudy")["worktree_path"])
    (checkout / "cloud-synced").mkdir()
    _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG, extra=RECALL_ON_OPEN)})
    capsys.readouterr()

    cli.main(["--root", str(root), "lane", "abandon", "--id", "cloudy"])

    said = capsys.readouterr()
    _assert_untouched(checkout)
    text = said.err + said.out
    assert NOT_LOCAL in text and ADVICE_SYNC in text and "move what you need out of the checkout" in text
    assert "run the command again" in text


def test_r1_lane_abandon_prints_the_sync_advice_when_the_removal_itself_stops(tmp_path, monkeypatch, capsys):
    """The folder goes online-only after the verification passed: the removal adapter (`_git_write`) stops, and the
    real command shows its advice."""
    from test_lanes import _assign_worktree, _repo

    root, base = _repo(tmp_path)
    checkout = Path(_assign_worktree(root, base, "cloudy")["worktree_path"])
    (checkout / "cloud-synced").mkdir()
    fakes: dict = {}
    _seam(monkeypatch, fakes)
    real_hazard, walks = cli._lane_checkout_hazard, []

    def hazard(folder):
        walks.append(folder)
        if len(walks) == 2:  # the removal's own walk: the folder's contents are now only online
            _seam(monkeypatch, {checkout / "cloud-synced": _entry(CLOUD_TAG, extra=RECALL_ON_OPEN)})
        return real_hazard(folder)

    monkeypatch.setattr(cli, "_lane_checkout_hazard", hazard)
    capsys.readouterr()

    cli.main(["--root", str(root), "lane", "abandon", "--id", "cloudy"])

    said = capsys.readouterr()
    _assert_untouched(checkout)
    assert len(walks) == 2
    text = said.err + said.out  # the console alone (fix round 3): nothing saved is read
    assert NOT_LOCAL in text and ADVICE_SYNC in text and "run the command again" in text


# ------------------------------------------------------------------ fix round 3: the steps reach the console, whole
#
# The maintainers' reader: delivery saved the reason and the steps but printed only "cleanup pending"; and a lane keeps
# the first 500 characters of a clean-up reason, so with a long checkout path the steps were cut ("run the command
# agai"). The real `lane abandon` and `lane deliver` now print the reason and the full steps, from both stop points
# (the first check and the removal itself), whatever the path's length. Console output only: nothing saved is read.


_STEPS = (ADVICE_SYNC, "move what you need out of the checkout", "then run the command again")
# The path budget (fix round 4). The checkouts' folder sits inside the store folder, as lane assign requires, and is
# padded only as far as needed to take the checkout path just over 160 characters, whatever the test root's length.
# Every path Git itself writes for the checkout must also fit, or Git refuses before the behaviour is tested:
# - Git refuses a checkout whose own <checkout>/.git is longer than its PATH_MAX less 40 ("'$GIT_DIR' too big"):
#   measured with Git 2.56 for Windows, a 215-character checkout was accepted and 216 refused (215 + len("\.git") =
#   220 = 260 - 40), whatever the main repository's length.
# - Inside the checkout: its .git file, the fixture's files (_repo) and the tests' own folder; the longest is below.
# - In the main repository: .git/worktrees/<folder name>/ and its entries (gitdir, commondir, HEAD, ORIG_HEAD,
#   logs/HEAD, index, index.lock); the longest is below.
# - Every one within the path limit: Windows' 260 characters (259 plus the terminating null) without long paths;
#   POSIX PATH_MAX 4096 (NAME_MAX 255 per name is never reached: the padding is one name of at most 160 characters).
# - The test root itself (agenttalk's own limits, before this change; measured on Windows):
#   delivery runs `git diff <base>..<head>` from the store folder, and Git also tries the 82-character range as a
#   file name there, so <root>\<range> must fit (a 181-character root made delivery HOLD: "could not compute the
#   diff"); and delivery saves <root>\.agenttalk\lane-deliveries\.prepared\<lane>-<32 hex>.prepared.json (a
#   176-character root made that write fail).
# When the test root alone is too long for all of this, the test is skipped and says why; it never passes silently.
# The budget is taken before the store is made, so a root too long for the store's own files skips, not errors.
_OVER = 160
_PATH_MAX = 260 if os.name == "nt" else 4096
_GIT_CHECKOUT_LIMIT = _PATH_MAX - 40 - len(os.sep + ".git")
_PATH_LIMIT = _PATH_MAX - 1
_LONGEST_IN_CHECKOUT = max(
    len(os.sep + entry) for entry in (".git", os.path.join("src", "other", "b.py"), "cloud-synced")
)
_GIT_ADMIN_ENTRIES = ("gitdir", "commondir", "HEAD", "ORIG_HEAD", os.path.join("logs", "HEAD"), "index", "index.lock")
_LONGEST_IN_GIT_ADMIN = max(len(os.sep + entry) for entry in _GIT_ADMIN_ENTRIES)
_REVISION_RANGE = len(os.sep + "0" * 40 + ".." + "0" * 40)
# The longest path the store writes while it is made or written (#983, measured on Windows): its temporary
# <store>\.agenttalk\..acceptance-write.lock.<32 hex>.prepare. Store.init worked in a 183-character folder and failed
# in a 184-character one (183 + 76 = 259).
_STORE_WRITE = len(os.sep + os.path.join(".agenttalk", "..acceptance-write.lock." + "0" * 32 + ".prepare"))


def _prepared_delivery_record(lane_id: str) -> int:
    """The longest store path delivery writes below the root: its prepared record."""
    return len(
        os.sep + os.path.join(".agenttalk", "lane-deliveries", ".prepared", f"{lane_id}-{'0' * 32}.prepared.json")
    )


def _checkout_folder_length(lane_id: str) -> int:
    """`_mint_worktree_path` names the checkout <lane id>-<12 hex>-<8 hex>."""
    return len(lane_id) + 1 + 12 + 1 + 8


def _lane_path_budget(root: Path, lane_id: str, worktrees: int, *, what: str, in_checkout: int, in_root: int) -> int:
    """The length of the checkout <root>/<worktrees-long folder>/<lane folder>, after checking every path the test
    will use against the limits above; skips, giving the numbers, when one would not fit. `in_checkout` and `in_root`
    are the longest paths the test (or the store, or Git) writes below the checkout and below the root."""
    name = _checkout_folder_length(lane_id)
    checkout = len(str(root)) + 1 + worktrees + 1 + name
    admin = len(str(root / ".git" / "worktrees")) + 1 + name + _LONGEST_IN_GIT_ADMIN
    longest = max(checkout + in_checkout, admin, len(str(root)) + in_root)
    if checkout > _GIT_CHECKOUT_LIMIT or longest > _PATH_LIMIT:
        pytest.skip(
            f"the test root ({len(str(root))} characters) is too long for {what}: the checkout would be "
            f"{checkout} characters (Git accepts at most {_GIT_CHECKOUT_LIMIT} here) and the longest path Git or the "
            f"store uses {longest} (limit {_PATH_LIMIT}); use a shorter --basetemp"
        )
    return checkout


def _long_lane_budget(root: Path, lane_id: str) -> tuple[int, int]:
    """(padding, checkout length) for a checkout path just over `_OVER` characters; skips when the root is too long."""
    name = _checkout_folder_length(lane_id)
    pad = max(1, _OVER + 1 - (len(str(root)) + 1 + 1 + name))
    in_root = max(_REVISION_RANGE, _prepared_delivery_record(lane_id), _STORE_WRITE)
    checkout = _lane_path_budget(
        root, lane_id, pad, what="a long-path lane", in_checkout=_LONGEST_IN_CHECKOUT, in_root=in_root
    )
    return pad, checkout


# #983: the older tests that make a store of their own inside a checkout, below its cloud folder. They need no
# padding: their checkouts' folder is the shortest name, and the budget checks that the inner store's writes fit below
# the checkout and the outer store's below the root.
_CLOUD_STORE = os.path.join("cloud-synced", "sub")


def _budgeted_lane(tmp_path: Path, lane_id: str, worktrees: int, expected: int) -> tuple[Path, Path]:
    """Assign one lane whose checkouts' folder is `worktrees` characters long, in a store made in `tmp_path` after the
    budget was taken, and check that the budget measured the real checkout path: (root, checkout)."""
    from test_lanes import _branch, _repo, _run_raw

    root, base = _repo(tmp_path)
    assert root == tmp_path
    assert (
        _run_raw(
            [
                "lane",
                "assign",
                "--id",
                lane_id,
                "--from",
                "lead",
                "--assignee",
                "dev",
                "--domain",
                "core",
                "--base",
                base,
                "--target",
                _branch(root),
                "--path",
                "src/core",
                "--worktrees-root",
                str(root / ("w" * worktrees)),
            ],
            root,
        )
        == 0
    )
    checkout = Path(lanes.load_lanes(Store(root))["lanes"][lane_id]["worktree_path"])
    assert len(str(checkout)) == expected, (len(str(checkout)), expected)  # the budget measured the real path
    return root, checkout


def _cloud_store_lane(tmp_path: Path, lane_id: str = "cloudy") -> tuple[Path, Path]:
    """A store with one lane whose checkout will hold a store of its own at cloud-synced/sub: (root, checkout)."""
    in_checkout = max(_LONGEST_IN_CHECKOUT, len(os.sep + _CLOUD_STORE) + _STORE_WRITE)
    expected = _lane_path_budget(
        tmp_path, lane_id, 1, what="a store inside a checkout", in_checkout=in_checkout, in_root=_STORE_WRITE
    )
    return _budgeted_lane(tmp_path, lane_id, 1, expected)


def _long_lane(tmp_path: Path, lane_id: str) -> tuple[Path, Path]:
    """A store with one lane whose checkout path is over 160 characters, as on many real machines: (root, checkout)."""
    pad, expected = _long_lane_budget(tmp_path, lane_id)
    root, checkout = _budgeted_lane(tmp_path, lane_id, pad, expected)
    assert len(str(checkout)) > _OVER, len(str(checkout))
    return root, checkout


def _online_only_from(monkeypatch, folder: Path, walk: int):
    """From the `walk`-th checkout walk on (1: the first check; 2: the removal itself), `folder` is online only."""
    _seam(monkeypatch, {})
    real_hazard, walks = cli._lane_checkout_hazard, []

    def hazard(where):
        walks.append(where)
        if len(walks) == walk:
            _seam(monkeypatch, {folder: _entry(CLOUD_TAG, extra=RECALL_ON_OPEN)})
        return real_hazard(where)

    monkeypatch.setattr(cli, "_lane_checkout_hazard", hazard)
    return walks


def _assert_steps_on_the_console(said) -> None:
    text = said.err + said.out  # what the person sees; nothing saved is read
    assert NOT_LOCAL in text, text
    for step in _STEPS:
        assert step in text, (step, text)


@pytest.mark.parametrize("stop", [1, 2], ids=["first-check", "removal-itself"])
def test_r3_lane_abandon_prints_the_full_steps_with_a_long_checkout_path(tmp_path, monkeypatch, capsys, stop):
    root, checkout = _long_lane(tmp_path, "cloudy")
    (checkout / "cloud-synced").mkdir()
    walks = _online_only_from(monkeypatch, checkout / "cloud-synced", stop)
    capsys.readouterr()

    cli.main(["--root", str(root), "lane", "abandon", "--id", "cloudy"])

    said = capsys.readouterr()
    _assert_untouched(checkout)
    assert len(walks) == stop
    _assert_steps_on_the_console(said)


@pytest.mark.parametrize("stop", [1, 2], ids=["first-check", "removal-itself"])
def test_r3_lane_deliver_prints_the_full_steps_with_a_long_checkout_path(tmp_path, monkeypatch, capsys, stop):
    """The real delivery: it publishes, then its own clean-up stops at the first check or at the removal itself."""
    from test_lanes import _commit

    root, checkout = _long_lane(tmp_path, "cloudy")
    _commit(checkout, "src/core/a.py", "base\ndelivered\n")
    (checkout / "cloud-synced").mkdir()
    walks = _online_only_from(monkeypatch, checkout / "cloud-synced", stop)
    capsys.readouterr()

    assert cli.main(["--root", str(root), "lane", "deliver", "--id", "cloudy", "--from", "dev"]) == 0

    said = capsys.readouterr()
    _assert_untouched(checkout)
    assert len(walks) == stop
    assert "cleanup is pending" in said.err
    _assert_steps_on_the_console(said)


@pytest.mark.parametrize("refusal", ["not-local", "changed"])
def test_r3_the_steps_fit_in_the_saved_500_characters_whatever_the_folder_name(refusal):
    """Steps first: a lane keeps the first 500 characters of a clean-up reason, and the reason names the folder, whose
    name inside the checkout can be long. However long, every step is inside those 500 characters."""
    folder = "deep/" * 60 + "cloud-synced"  # 312 characters inside the checkout
    exc = cli._LaneFolderNotLocal(folder) if refusal == "not-local" else cli._LaneFolderChanged(folder)
    kept = cli._lane_walk_refusal_text(exc)[:500]
    assert exc.advice in kept and kept.index(exc.advice) < kept.index(folder[:20])
    assert "run the command again" in kept
