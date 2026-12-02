"""#850: a store at the very top of a drive or file system can have lanes.

Two checks compared a folder with the store's folder as text: `root + "/"` in the creation of the worktrees root, and
`root.rstrip(sep) + sep` in the walk up from a checkout. At a root that text is `//` (nothing matches, so every
worktrees root is "outside the store folder"), or the root itself (so the walk reaches the store's own folder and takes
its `.agenttalk` for another store in the way).

These are behaviour tests at the two real callers, `_prepare_worktrees_root` and `_lane_checkout_place`:
- The creation of the worktrees root runs for real on real folders under the test's scratch folder; only the canonical
  tokens are mapped, so the store's folder reads as the token of a root (`c:/` on Windows, `/` elsewhere). #893's
  level-by-level creation and its identity checks compare tokens that all go through that one mapping, so they run
  unchanged, and nothing is written to the real root.
- The walk up from a checkout sees the store's folder as the root of this machine's kind (`c:\\` or `/`), with every
  path taken as already resolved and the store-folder look recorded.
Each machine runs its own kind of root here; the other kind's comparison rule is in test_lane_root_native_names.py."""

import os
import types

import pytest

from agenttalk import cli, lanes
from agenttalk.store import Store
from test_lane_checkout_paths import _link_directory

NT = os.name == "nt"
HOST_ROOT = "c:\\" if NT else "/"
HOST_ROOT_TOKEN = "c:/" if NT else "/"
HOST_SEP = "\\" if NT else "/"


def _under_root(*names: str) -> str:
    return HOST_ROOT + HOST_SEP.join(names)


# ------------------------------------------------------------------- creating the worktrees root at a root


def _simulated_root_store(monkeypatch, tmp_path, places=None):
    """A real store folder (with a `.git` folder) under `tmp_path` whose canonical tokens read as `places`: a map
    from real folders to the token they should read as, the store's folder to the root token by default. A path below
    a mapped folder reads as the mapped token plus its own names."""
    store_dir = tmp_path / "store"
    (store_dir / ".git").mkdir(parents=True)
    real_checked, real_token = lanes.canonical_host_path_checked, lanes._canonical_token
    mapping = [(real_checked(path), token) for path, token in (places or {store_dir: HOST_ROOT_TOKEN}).items()]

    def mapped(token):
        for real, fake in mapping:
            if token == real:
                return fake
            if token.startswith(real + "/"):
                return fake.rstrip("/") + token[len(real) :]
        return token

    monkeypatch.setattr(lanes, "canonical_host_path_checked", lambda value: mapped(real_checked(value)))
    monkeypatch.setattr(lanes, "_canonical_token", lambda resolved, **kw: mapped(real_token(resolved, **kw)))
    return types.SimpleNamespace(root=store_dir), store_dir


def test_a_worktrees_root_inside_a_store_at_a_root_is_made_and_marked(monkeypatch, tmp_path):
    store, store_dir = _simulated_root_store(monkeypatch, tmp_path)
    root = cli._prepare_worktrees_root(store, None)
    assert root == store_dir / lanes.WORKTREE_DEFAULT_DIRNAME
    assert (root / lanes.WORKTREE_MARKER_FILENAME).is_file()


def test_a_deeper_worktrees_root_at_a_root_is_made_one_level_at_a_time(monkeypatch, tmp_path):
    store, store_dir = _simulated_root_store(monkeypatch, tmp_path)
    made = []
    real_mkdir = cli.Path.mkdir
    monkeypatch.setattr(cli.Path, "mkdir", lambda self, *a, **k: made.append(self) or real_mkdir(self, *a, **k))
    root = cli._prepare_worktrees_root(store, os.path.join("lanes", "a", "b"))
    assert root == store_dir / "lanes" / "a" / "b" and (root / lanes.WORKTREE_MARKER_FILENAME).is_file()
    assert made == [store_dir / "lanes", store_dir / "lanes" / "a", root]  # top down, one level each (#893)


@pytest.mark.parametrize("configured", [".", ".git", os.path.join(".git", "hooks")])
def test_the_store_folder_and_its_git_folder_stay_refused_at_a_root(monkeypatch, tmp_path, configured):
    store, store_dir = _simulated_root_store(monkeypatch, tmp_path)
    with pytest.raises(lanes.LaneError, match="the store folder itself or inside its .git folder"):
        cli._prepare_worktrees_root(store, configured)
    assert not (store_dir / ".git" / "hooks").exists()


def test_a_sibling_that_only_shares_the_stores_name_stays_outside(monkeypatch, tmp_path):
    """`/home/me/proj2` is not inside `/home/me/proj` (the text test said so, and so must the new one)."""
    base = "c:/home/me" if NT else "/home/me"
    sibling = tmp_path / "proj2"
    sibling.mkdir()
    store, _ = _simulated_root_store(
        monkeypatch, tmp_path, {tmp_path / "store": base + "/proj", sibling: base + "/proj2"}
    )
    with pytest.raises(lanes.LaneError, match="outside the store folder"):
        cli._prepare_worktrees_root(store, str(sibling / "wt"))
    assert not (sibling / "wt").exists()


@pytest.mark.skipif(not NT, reason="another drive is a Windows case")
def test_a_worktrees_root_on_another_drive_is_outside_a_store_at_a_drive_root(monkeypatch, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    store, _ = _simulated_root_store(monkeypatch, tmp_path, {tmp_path / "store": "c:/", other: "d:/"})
    with pytest.raises(lanes.LaneError, match="outside the store folder"):
        cli._prepare_worktrees_root(store, str(other / "wt"))
    assert not (other / "wt").exists()


def test_an_ordinary_store_still_gets_its_worktrees_root(tmp_path):
    store_dir = tmp_path / "store"
    (store_dir / ".git").mkdir(parents=True)
    root = cli._prepare_worktrees_root(types.SimpleNamespace(root=store_dir), None)
    assert (root / lanes.WORKTREE_MARKER_FILENAME).is_file()


# ------------------------------------------------------------------- the walk up from a checkout to its store


def _simulated_walk(monkeypatch, root, *, stores=(), unreadable=(), cap=50):
    """Make `_lane_checkout_place` see `root` as the store's folder and every path as already resolved. `stores` are
    folders that hold a store of their own, `unreadable` ones that cannot be listed. Returns the folders looked at. The
    walk is capped, so a walk that never ends fails the test instead of hanging it."""
    looked: list[str] = []

    def has_store(directory):
        looked.append(directory)
        assert len(looked) <= cap, "the walk did not stop"
        if os.path.normcase(directory) in {os.path.normcase(p) for p in unreadable}:
            raise PermissionError(5, "access denied", directory)
        return os.path.normcase(directory) in {os.path.normcase(p) for p in stores}

    monkeypatch.setattr(cli, "_strict_real", lambda path, *, missing_tail_ok=False: os.path.normcase(os.fspath(path)))
    monkeypatch.setattr(cli, "_lane_dir_has_store_folder", has_store)
    return looked, types.SimpleNamespace(root=root)


@pytest.mark.parametrize(
    "names",
    [("lane-1",), (".worktrees", "lane-1"), ("a", "b", "lane-1")],
    ids=["direct child", "one folder between", "two folders between"],
)
def test_a_checkout_under_a_store_at_a_root_is_its_own_and_the_root_is_not_looked_at(monkeypatch, names):
    looked, store = _simulated_walk(monkeypatch, HOST_ROOT, stores={HOST_ROOT})  # the root holds the owning store
    assert cli._lane_checkout_place(store, _under_root(*names)) is None
    assert os.path.normcase(HOST_ROOT) not in {os.path.normcase(p) for p in looked}
    assert len(looked) == len(names) - 1  # only the folders between the root and the checkout


def test_the_root_of_the_store_is_not_looked_at_even_when_it_cannot_be_read(monkeypatch):
    """The owning folder is not inspected: it is not a store in between, readable or not."""
    looked, store = _simulated_walk(monkeypatch, HOST_ROOT, unreadable={HOST_ROOT})
    assert cli._lane_checkout_place(store, _under_root(".worktrees", "lane-1")) is None
    assert looked == [_under_root(".worktrees")]


def test_a_store_between_the_root_and_the_checkout_still_blocks(monkeypatch):
    mid = _under_root("mid")
    _looked, store = _simulated_walk(monkeypatch, HOST_ROOT, stores={HOST_ROOT, mid})
    place = cli._lane_checkout_place(store, os.path.join(mid, "lane-1"))
    assert place is not None and place[0] == "outside"
    assert cli._lane_checkout_outside_store(store, os.path.join(mid, "lane-1")) is not None


def test_an_unreadable_folder_between_is_not_proven_and_the_walk_says_so(monkeypatch):
    mid = _under_root("mid")
    _looked, store = _simulated_walk(monkeypatch, HOST_ROOT, unreadable={mid})
    place = cli._lane_checkout_place(store, os.path.join(mid, "lane-1"))
    assert place is not None and place[0] == "unknown"


@pytest.mark.parametrize("folder", [HOST_ROOT, _under_root("..", "x")], ids=["the root itself", "dot-dot"])
def test_the_root_itself_and_an_unresolved_path_are_not_inside(monkeypatch, folder):
    _looked, store = _simulated_walk(monkeypatch, HOST_ROOT, stores={HOST_ROOT})
    place = cli._lane_checkout_place(store, folder)
    assert place is not None and place[0] == "outside"


@pytest.mark.skipif(not NT, reason="another drive is a Windows case")
def test_a_checkout_on_another_drive_is_not_inside_a_drive_root_store(monkeypatch):
    _looked, store = _simulated_walk(monkeypatch, "c:\\")
    place = cli._lane_checkout_place(store, "d:\\lane-1")
    assert place is not None and place[0] == "outside"


# --------------------------------------------------------------------- the same walk on real folders (controls)


def test_a_real_store_between_the_owner_and_a_checkout_blocks_and_a_direct_child_does_not(tmp_path):
    owner = tmp_path / "owner"
    (owner / ".agenttalk").mkdir(parents=True)
    (owner / "inner" / ".agenttalk").mkdir(parents=True)  # a real store of its own between
    (owner / "inner" / "checkout").mkdir()
    (owner / ".worktrees" / "plain").mkdir(parents=True)
    (owner / "checkout").mkdir()
    store = Store(owner)
    assert cli._lane_checkout_outside_store(store, str(owner / "inner" / "checkout")) is not None
    assert cli._lane_checkout_outside_store(store, str(owner / ".worktrees" / "plain")) is None
    assert cli._lane_checkout_outside_store(store, str(owner / "checkout")) is None


def test_a_sibling_folder_that_shares_the_stores_name_is_not_inside_it(tmp_path):
    owner = tmp_path / "proj"
    (owner / ".agenttalk").mkdir(parents=True)
    sibling = tmp_path / "proj2" / "checkout"
    sibling.mkdir(parents=True)
    assert cli._lane_checkout_outside_store(Store(owner), str(sibling)) is not None


def test_a_link_that_resolves_outside_the_store_is_not_inside_it(tmp_path):
    owner = tmp_path / "owner"
    (owner / ".agenttalk").mkdir(parents=True)
    (owner / ".worktrees").mkdir()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = owner / ".worktrees" / "out"
    _link_directory(link, elsewhere)
    assert cli._lane_checkout_outside_store(Store(owner), str(link)) is not None
