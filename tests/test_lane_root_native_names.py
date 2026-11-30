"""#850: the rule that compares a folder with the store's folder, for both kinds of path, on every machine.

The two real callers (test_lane_root_containment.py) run with this machine's own kind of root. Here the rule itself is
run with `posixpath` and `ntpath`, so a Windows machine also checks the Linux and macOS cases (a store at `/`, and a
backslash that is part of one folder name), and the other way round. Pure: nothing is looked at on disk."""

import itertools
import ntpath
import posixpath

import pytest

from agenttalk import cli

INSIDE = [
    # (mod, path, root, inside)
    (posixpath, "/.worktrees", "/", True),  # a store at the file-system root
    (posixpath, "/.worktrees/lane-1", "/", True),
    (posixpath, "/", "/", False),  # the root is not inside itself
    (posixpath, "/home/me/proj/x", "/home/me/proj", True),
    (posixpath, "/home/me/proj2/x", "/home/me/proj", False),  # shares the text, not the folder
    (posixpath, "/owner/a\\b", "/owner", True),  # one folder named a\b
    (posixpath, "/owner/a\\b", "/owner/a", False),  # ... which is not the folder b inside a
    (posixpath, "/owner/\\.", "/owner", True),  # a folder named \. is a name, not a dot step
    (posixpath, "/owner/\\..", "/owner", True),
    (posixpath, "/owner/./x", "/owner", False),  # a real dot step cannot be compared: refused
    (posixpath, "/owner/../x", "/owner", False),
    (posixpath, "owner/x", "owner", False),  # not a full path
    (ntpath, "c:/.worktrees", "c:/", True),  # a store at the top of a drive (tokens use /)
    (ntpath, "c:\\.worktrees\\lane-1", "c:\\", True),
    (ntpath, "c:/", "c:/", False),
    (ntpath, "d:/.worktrees", "c:/", False),  # another drive
    (ntpath, "C:/Store/Lanes", "c:/store", True),  # case is folded on Windows
    (ntpath, "c:/proj2/x", "c:/proj", False),
    (ntpath, "//server/share/x", "//server/share", True),
    (ntpath, "//server/other/x", "//server/share", False),
    (ntpath, "//?/c:/store/x", "c:/store", True),  # the extended spelling of the same drive
    (ntpath, "//./c:/store/x", "c:/store", False),  # a device spelling is not compared
    (ntpath, "c:store/x", "c:/store", False),  # relative to the drive's current folder
    (ntpath, "c:/store/../x", "c:/store", False),
]


@pytest.mark.parametrize(("mod", "path", "root", "inside"), INSIDE)
def test_inside_compares_whole_folder_names_not_text(mod, path, root, inside):
    assert cli._lane_path_inside(path, root, mod) is inside, (path, root)


@pytest.mark.parametrize(
    ("mod", "path", "root", "inside"),
    [
        (posixpath, "/.git", "/.git", True),
        (posixpath, "/.git/hooks", "/.git", True),
        (posixpath, "/.github", "/.git", False),
        (ntpath, "c:/.git", "c:/.git", True),
        (ntpath, "c:/.git/hooks", "c:/.git", True),
        (ntpath, "c:/.gitx", "c:/.git", False),
    ],
)
def test_the_git_folder_exclusion_keeps_equality_and_whole_names(mod, path, root, inside):
    assert cli._lane_path_inside(path, root, mod, equal_ok=True) is inside


@pytest.mark.parametrize(
    ("mod", "path", "root", "between"),
    [
        (posixpath, "/lane-1", "/", []),
        (posixpath, "/a/b/lane-1", "/", ["/a/b", "/a"]),
        (posixpath, "/home/me/proj/.worktrees/x", "/home/me/proj", ["/home/me/proj/.worktrees"]),
        (ntpath, "c:\\lane-1", "c:\\", []),
        (ntpath, "c:\\a\\b\\lane-1", "c:\\", ["c:\\a\\b", "c:\\a"]),
    ],
)
def test_the_walk_up_stops_before_the_owning_folder(mod, path, root, between):
    assert list(itertools.islice(cli._lane_ancestors_below(path, root, mod), 50)) == between


@pytest.mark.parametrize(
    ("mod", "path", "root"),
    [(posixpath, "/", "/"), (posixpath, "/other/x", "/home"), (ntpath, "d:\\x", "c:\\"), (ntpath, "c:\\", "c:\\")],
)
def test_a_walk_from_a_folder_not_proven_below_the_owner_is_refused(mod, path, root):
    with pytest.raises(ValueError, match="not proven to be inside"):
        list(itertools.islice(cli._lane_ancestors_below(path, root, mod), 50))


def test_a_walk_whose_parent_stops_changing_is_refused_not_looped():
    class Stuck:
        """posixpath, except that the parent of /a/b/c is itself: the walk must not go on for ever."""

        normcase = staticmethod(posixpath.normcase)

        @staticmethod
        def dirname(path):
            return path if path == "/a/b/c" else posixpath.dirname(path)

    with pytest.raises(ValueError, match="never reach"):
        list(itertools.islice(cli._lane_ancestors_below("/a/b/c/x", "/a", Stuck), 100))
