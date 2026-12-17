import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from agenttalk import cli, git_index_safety as safety

REPARSE = 0x400
CLOUD = 0x9000001A
SURROGATE = 0xA0000042
RECALL_FLAGS = (0x00040000, 0x00400000)


def marked(info, *, tag=CLOUD, extra=0):
    return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=REPARSE | extra, st_reparse_tag=tag,
                           st_dev=info.st_dev, st_ino=info.st_ino)


def mark_walk(monkeypatch, marked_path, *, tag=CLOUD, extra=0, forbid=False):
    real = os.scandir
    visited = []

    class Entry:
        def __init__(self, entry):
            self.entry = entry
        def __getattr__(self, name):
            return getattr(self.entry, name)
        def stat(self, *, follow_symlinks=True):
            info = self.entry.stat(follow_symlinks=follow_symlinks)
            return marked(info, tag=tag, extra=extra) if Path(self.entry.path) == marked_path else info

    class Scan:
        def __init__(self, path):
            visited.append(Path(path))
            if forbid and Path(path) == marked_path:
                raise AssertionError('cloud folder was listed')
            self.scan = real(path)
        def __enter__(self):
            return (Entry(e) for e in self.scan.__enter__())
        def __exit__(self, *args):
            return self.scan.__exit__(*args)

    monkeypatch.setattr(os, 'scandir', Scan)
    return visited


def mark_stats(monkeypatch, paths, *, tag=CLOUD, extra=0):
    real = os.lstat
    hits = []
    mark_walk(monkeypatch, next(iter(paths)), tag=tag, extra=extra)
    def lstat(path, *args, **kwargs):
        info = real(path, *args, **kwargs)
        if Path(path) in paths:
            hits.append(Path(path))
            return marked(info, tag=0 if tag == CLOUD else tag, extra=extra)
        return info
    monkeypatch.setattr(os, 'lstat', lstat)
    return hits


def test_cloud_directory_does_not_hide_nested_store(tmp_path, monkeypatch):
    cloud = tmp_path / 'cloud'
    store = cloud / 'nested' / '.agenttalk'
    store.mkdir(parents=True)
    visited = mark_walk(monkeypatch, cloud)
    assert cli._lane_checkout_hazard(str(tmp_path)) == ('store', str(store))
    assert cloud in visited


def test_store_named_cloud_directory_is_a_store(tmp_path, monkeypatch):
    store = tmp_path / '.agenttalk'
    store.mkdir()
    mark_walk(monkeypatch, store)
    assert cli._lane_checkout_hazard(str(tmp_path)) == ('store', str(store))


def test_plain_folder_still_has_no_hazard(tmp_path):
    (tmp_path / 'plain').mkdir()
    assert cli._lane_checkout_hazard(str(tmp_path)) is None


@pytest.mark.parametrize('flag', RECALL_FLAGS)
def test_recall_folder_is_not_listed_by_walk(tmp_path, monkeypatch, flag):
    cloud = tmp_path / 'cloud'
    cloud.mkdir()
    visited = mark_walk(monkeypatch, cloud, extra=flag, forbid=True)
    with pytest.raises(OSError, match='cloud') as exc:
        cli._lane_checkout_hazard(str(tmp_path))
    assert str(cloud) in str(exc.value) and cloud not in visited


@pytest.mark.parametrize('tag', [None, 0, SURROGATE])
def test_unknown_or_surrogate_reparse_is_not_descended(tmp_path, monkeypatch, tag):
    cloud = tmp_path / '.agenttalk'
    cloud.mkdir()
    visited = mark_walk(monkeypatch, cloud, tag=tag, forbid=True)
    if tag is None or tag == 0:
        with pytest.raises(OSError, match='unknown reparse tag'):
            cli._lane_checkout_hazard(str(tmp_path))
    else:
        assert cli._lane_checkout_hazard(str(tmp_path)) == ('link', str(cloud))
    assert cloud not in visited


def staged(path=b'prefix/sub'):
    return [b'160000 ' + b'a' * 40 + b' 0\t' + path]


@pytest.mark.parametrize('which', ['root', 'prefix', 'sub'])
def test_cloud_directory_submodule_checks_match_plain(tmp_path, monkeypatch, which):
    prefix, sub = tmp_path / 'prefix', tmp_path / 'prefix' / 'sub'
    sub.mkdir(parents=True)
    monkeypatch.setattr(safety, '_checkout_root', lambda root, **kw: Path(root))
    monkeypatch.setattr(safety, '_records', lambda *args, **kw: staged())
    path = {'root': tmp_path, 'prefix': prefix, 'sub': sub}[which]
    hits = mark_stats(monkeypatch, {path})
    assert safety.check_materialized_submodules(tmp_path).state == 'safe'
    assert safety.check_close_submodules(tmp_path, _root_verified=True).state == 'safe'
    assert hits
    (sub / 'unsaved').write_text('work')
    assert safety.check_materialized_submodules(tmp_path).state == 'hidden'
    assert safety.check_close_submodules(tmp_path, _root_verified=True).state == 'hidden'


@pytest.mark.parametrize('flag', RECALL_FLAGS)
@pytest.mark.parametrize('which', ['root', 'prefix', 'sub'])
def test_recall_submodule_path_is_unverifiable_without_listing(tmp_path, monkeypatch, flag, which):
    prefix, sub = tmp_path / 'prefix', tmp_path / 'prefix' / 'sub'
    sub.mkdir(parents=True)
    monkeypatch.setattr(safety, '_checkout_root', lambda root, **kw: Path(root))
    monkeypatch.setattr(safety, '_records', lambda *args, **kw: staged())
    path = {'root': tmp_path, 'prefix': prefix, 'sub': sub}[which]
    hits = mark_stats(monkeypatch, {path}, extra=flag)
    real_scan = os.scandir
    def scan(path_arg):
        assert Path(path_arg) != sub
        return real_scan(path_arg)
    monkeypatch.setattr(os, 'scandir', scan)
    assert safety.check_materialized_submodules(tmp_path).state == 'unverifiable'
    assert safety.check_close_submodules(tmp_path, _root_verified=True).state == 'unverifiable'
    assert hits


@pytest.mark.parametrize('tag', [None, 0, SURROGATE, 0xA0000003, 0xA000000C])
def test_uncertain_and_link_tags_never_pass_as_plain_submodule(tmp_path, monkeypatch, tag):
    sub = tmp_path / 'sub'
    sub.mkdir()
    monkeypatch.setattr(safety, '_checkout_root', lambda root, **kw: Path(root))
    monkeypatch.setattr(safety, '_records', lambda *args, **kw: staged(b'sub'))
    mark_stats(monkeypatch, {sub}, tag=tag)
    assert safety.check_materialized_submodules(tmp_path).state != 'safe'
    assert safety.check_close_submodules(tmp_path, _root_verified=True).state != 'safe'


def test_hidden_index_contract_with_cloud_prefix(tmp_path, monkeypatch):
    prefix = tmp_path / 'prefix'
    prefix.mkdir()
    (prefix / 'file').write_text('edited')
    monkeypatch.setattr(safety, '_checkout_root', lambda root, **kw: Path(root))
    monkeypatch.setattr(safety, '_records', lambda *args, **kw: [b'S prefix/file'])
    mark_stats(monkeypatch, {prefix})
    assert safety.check_hidden_index(tmp_path).state == 'hidden'


@pytest.mark.parametrize('flag', RECALL_FLAGS)
def test_removal_adapter_reports_cloud_folder_and_never_runs_git(tmp_path, monkeypatch, flag):
    cloud = tmp_path / 'cloud'
    cloud.mkdir()
    mark_walk(monkeypatch, cloud, extra=flag, forbid=True)
    calls = []
    monkeypatch.setattr(cli, '_git', lambda *args: calls.append(args) or (0, str(tmp_path)))
    monkeypatch.setattr(cli, '_worktree_clean_detail', lambda *args: (True, None))
    monkeypatch.setattr(safety, 'check_materialized_submodules', lambda *args: safety.Inspection('safe'))
    called = []
    monkeypatch.setattr(cli.subprocess, 'run', lambda *a, **kw: called.append(True))
    code, _, reason = cli._git_write(str(tmp_path), ['worktree', 'remove', '--', str(tmp_path)])
    assert code == 1 and str(cloud) in reason and 'recall' in reason and not called and not calls and cloud.exists()


def test_verifier_reports_recall_before_git(tmp_path, monkeypatch):
    mark_stats(monkeypatch, {tmp_path}, extra=RECALL_FLAGS[0])
    monkeypatch.setattr(cli.lane_mod, 'require_checkout_paths', lambda *a, **kw: None)
    monkeypatch.setattr(cli.lane_mod, 'require_row_identity', lambda *a: None)
    calls = []
    monkeypatch.setattr(cli, '_git_read_one', lambda *a: calls.append(a))
    with pytest.raises(cli.lane_mod.LaneError, match='recall') as exc:
        cli._verify_lane_worktree(SimpleNamespace(root=tmp_path), {'worktree_path': str(tmp_path)},
                                  lane_id='one', for_removal=True)
    assert str(tmp_path) in str(exc.value) and not calls


@pytest.mark.parametrize('flag', RECALL_FLAGS)
def test_root_recall_avoids_git_reads_for_index_checks(tmp_path, monkeypatch, flag):
    mark_stats(monkeypatch, {tmp_path}, extra=flag)
    calls = []
    monkeypatch.setattr(safety, '_checkout_root', lambda *a, **kw: calls.append(a))
    assert safety.check_hidden_index(tmp_path).state == 'unverifiable'
    assert safety.check_materialized_submodules(tmp_path).state == 'unverifiable'
    assert safety.check_close_submodules(tmp_path).state == 'unverifiable'
    assert not calls


@pytest.mark.skipif(os.name != 'nt', reason='Windows junction')
def test_real_junction_to_store_is_refused_without_following_target(tmp_path, monkeypatch):
    import _winapi
    target, checkout = tmp_path / 'target', tmp_path / 'checkout'
    target.mkdir()
    checkout.mkdir()
    (target / 'kept').write_text('safe')
    link = checkout / '.agenttalk'
    _winapi.CreateJunction(str(target), str(link))
    real_scan = os.scandir
    def scan(path):
        assert Path(path) not in (link, target)
        return real_scan(path)
    monkeypatch.setattr(os, 'scandir', scan)
    assert cli._lane_checkout_hazard(str(checkout)) == ('link', str(link))
    assert (target / 'kept').read_text() == 'safe'


def test_unknown_surrogate_directory_target_is_never_resolved(tmp_path, monkeypatch):
    folder = tmp_path / 'unknown'
    folder.mkdir()
    mark_walk(monkeypatch, folder, tag=SURROGATE, extra=0x10, forbid=True)
    real = cli._strict_real
    def resolve(path):
        assert Path(path) != folder
        return real(path)
    monkeypatch.setattr(cli, '_strict_real', resolve)
    assert cli._lane_checkout_hazard(str(tmp_path)) == ('link', str(folder))


def test_verifier_refuses_nested_recall_before_git(tmp_path, monkeypatch):
    cloud = tmp_path / 'cloud'
    cloud.mkdir()
    mark_walk(monkeypatch, cloud, extra=RECALL_FLAGS[1], forbid=True)
    monkeypatch.setattr(cli.lane_mod, 'require_checkout_paths', lambda *a, **kw: None)
    monkeypatch.setattr(cli.lane_mod, 'require_row_identity', lambda *a: None)
    calls = []
    monkeypatch.setattr(cli, '_git_read_one', lambda *a: calls.append(a))
    with pytest.raises(cli.lane_mod.LaneError, match='recall') as exc:
        cli._verify_lane_worktree(SimpleNamespace(root=tmp_path), {'worktree_path': str(tmp_path)},
                                  lane_id='one', for_removal=True)
    assert str(cloud) in str(exc.value) and not calls


def mark_real(path):
    """Set a real, non-name-surrogate test tag, as in the Windows review probe."""
    import ctypes
    from ctypes import wintypes
    import struct
    import uuid
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                   wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                                        wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
                                        wintypes.LPVOID]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.CreateFileW(str(path), 0x40000110, 7, None, 3, 0x02200000, None)
    if handle in (None, wintypes.HANDLE(-1).value):
        raise OSError(ctypes.get_last_error(), 'opening test reparse point')
    data = struct.pack('<IHH', 0x10000042, 4, 0) + uuid.UUID('5a5b1111-2222-4333-8444-555566667777').bytes_le + b'abcd'
    returned = wintypes.DWORD()
    try:
        if not kernel.DeviceIoControl(handle, 0x900A4, data, len(data), None, 0, ctypes.byref(returned), None):
            raise OSError(ctypes.get_last_error(), 'setting test reparse point')
    finally:
        kernel.CloseHandle(handle)


@pytest.mark.skipif(os.name != 'nt', reason='real Windows reparse marks')
@pytest.mark.parametrize('where', ['root', 'prefix', 'sub'])
def test_real_mark_on_project_and_submodule_folders(tmp_path, monkeypatch, where):
    sub = tmp_path / 'prefix' / 'sub'
    sub.mkdir(parents=True)
    marked_path = {'root': tmp_path, 'prefix': sub.parent, 'sub': sub}[where]
    mark_real(marked_path)
    assert os.lstat(marked_path).st_reparse_tag == 0
    monkeypatch.setattr(safety, '_checkout_root', lambda root, **kw: Path(root))
    monkeypatch.setattr(safety, '_records', lambda *args, **kw: staged())
    assert safety.check_materialized_submodules(tmp_path).state == 'safe'
    assert safety.check_close_submodules(tmp_path, _root_verified=True).state == 'safe'
    monkeypatch.setattr(safety, '_records', lambda *args, **kw: [])
    assert safety.check_hidden_index(tmp_path).state == 'safe'


@pytest.mark.skipif(os.name != 'nt', reason='real Windows reparse marks')
@pytest.mark.parametrize('where', ['checkout', 'subfolder', 'file'])
def test_real_mark_checkout_store_and_file(tmp_path, monkeypatch, where):
    import subprocess
    repo = tmp_path / 'repo'
    repo.mkdir()
    checkout = tmp_path / 'checkout'
    def git(*args):
        subprocess.run(['git', '-C', str(repo), '-c', 'user.name=test', '-c', 'user.email=test@example.invalid',
                        *args], check=True, capture_output=True)
    git('init', '-q')
    (repo / '.gitignore').write_text('cloud*\n')
    git('add', '.gitignore')
    git('commit', '-q', '--allow-empty', '-m', 'base')
    git('worktree', 'add', '-q', '--detach', str(checkout))
    path = checkout if where == 'checkout' else checkout / ('cloud' if where == 'subfolder' else 'cloud-file')
    if where == 'subfolder':
        (path / '.agenttalk').mkdir(parents=True)
    elif where == 'file':
        path.write_text('locally present')
    mark_real(path)
    if where == 'checkout':
        assert os.lstat(path).st_reparse_tag == 0
    if where == 'subfolder':
        assert cli._lane_checkout_hazard(str(checkout)) == ('store', str(path / '.agenttalk'))
    else:
        assert cli._lane_checkout_hazard(str(checkout)) is None
        code, _, error = cli._git_write(str(repo), ['worktree', 'remove', '--', str(checkout)])
        assert code == 0, error
        assert not checkout.exists()


@pytest.mark.parametrize('tag', [SURROGATE, 0xA0000003, 0xA000000C])
def test_marked_link_file_is_never_treated_as_plain(tmp_path, monkeypatch, tag):
    file = tmp_path / '.agenttalk'
    file.write_text('keep')
    mark_walk(monkeypatch, file, tag=tag)
    assert cli._lane_checkout_hazard(str(tmp_path)) == ('link', str(file))


def test_missing_parent_listing_keeps_unknown_tag_unverifiable(tmp_path, monkeypatch):
    hits = mark_stats(monkeypatch, {tmp_path})
    def denied(path):
        raise PermissionError('injected parent listing failure')
    monkeypatch.setattr(os, 'scandir', denied)
    assert safety.check_hidden_index(tmp_path).state == 'unverifiable'
    assert hits
