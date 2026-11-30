"""tests/_process_job.py: the private job for the live-supervisor host, its failure paths and the fixture's rescue.

Windows only (source and wheel legs alike); nothing here reads the repository or imports agenttalk.
Rescue rule for every process this file ends: by a handle it owns, or by an identity (number plus creation time)
verified on the opened handle. Never by a number alone. The body asserts first; the finalizer only stops leaks.
"""

import ctypes
import os
import subprocess
import sys
import time
from collections import Counter
from types import SimpleNamespace

import pytest

import _process_job as pj

BOUND = 1000  # the fixture's own wait bound in ms: real terminations finish well inside it

pytestmark = pytest.mark.skipif(os.name != "nt", reason="job objects are Windows only")
PY = getattr(sys, "_base_executable", sys.executable)  # the real interpreter: no launcher process in between
SLEEP = [PY, "-c", "import time; time.sleep(120)"]
CHAIN = r"""
import ctypes, os, subprocess, sys, time
from ctypes import wintypes
role, d = sys.argv[1], sys.argv[2]
k = ctypes.WinDLL("kernel32", use_last_error=True)
k.GetCurrentProcess.restype = wintypes.HANDLE
k.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
def created(h):
    t = [wintypes.FILETIME() for _ in range(4)]
    k.GetProcessTimes(h, *map(ctypes.byref, t))
    return (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
def mark(name, pid, h):
    with open(os.path.join(d, name + ".tmp"), "w") as f:
        f.write(f"{pid} {created(h)}")
    os.replace(os.path.join(d, name + ".tmp"), os.path.join(d, name))
if role == "sleeper":
    mark("sleeper", os.getpid(), k.GetCurrentProcess())
    print("the sleeper holds the log", flush=True)
    mark("ready", os.getpid(), k.GetCurrentProcess())
    time.sleep(120)
else:
    argv = ["cmd.exe", "/c", sys.executable, __file__, "sleeper", d]
    child = subprocess.Popen(argv, stdout=sys.stdout, stderr=sys.stderr)
    mark("cmd", child.pid, int(child._handle))
    while role == "host-exits":
        if os.path.exists(os.path.join(d, "ready")):
            sys.exit(0)
        time.sleep(0.05)
    time.sleep(120)
"""


# ---- the fixture side: identities, rescue by handle or verified identity, the host reference ----


def until(predicate, timeout=20.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def removable(path, timeout=2.0):
    def attempt():
        try:
            path.unlink()
            return True
        except PermissionError:
            return False

    return until(attempt, timeout)


def identity_of(path):
    pid, created = path.read_text().split()
    return int(pid), int(created)


def open_process(pid, rights):
    """The handle, or 0 only when no such process exists (error 87). Any other failure is uncertain, never 'gone'."""
    handle = pj.K.OpenProcess(rights, False, pid)
    if not handle and ctypes.get_last_error() != 87:
        raise pj.err("OpenProcess")
    return handle


def alive_by_identity(pid, created):
    """Read-only: the number names the recorded process (same creation time) and it has not exited."""
    handle = open_process(pid, 0x1000 | 0x100000)
    if not handle:
        return False
    try:
        if pj.Native().process_times(handle) != created:
            return False  # the number names another process now: the recorded one is gone
        wait = pj.K.WaitForSingleObject(handle, 0)
        if wait not in (pj.WAIT_OBJECT_0, pj.WAIT_TIMEOUT):  # a failed wait is uncertainty, not an exit
            raise pj.ContainmentError(0, "WaitForSingleObject", f"liveness unknown (result {wait})")
        return wait == pj.WAIT_TIMEOUT
    finally:
        pj.K.CloseHandle(handle)


class RescueRefused(Exception):
    pass


def rescue(pid, created):
    """End `pid` only if its creation time, read on the opened handle, equals `created`; unavailable is refused."""
    if not isinstance(created, int) or created <= 0:
        raise RescueRefused(f"process {pid}: identity unavailable; refusing to end it by its number")
    handle = open_process(pid, 0x1000 | 0x1 | 0x100000)
    if not handle:
        return "gone"
    try:
        if pj.Native().process_times(handle) != created:
            return "mismatch"  # the number names another process now: closed, never touched
        try:
            pj.Native().terminate_process(handle)
        except pj.ContainmentError:
            # a failed terminate on a live process is no exit
            if pj.K.WaitForSingleObject(handle, 0) != pj.WAIT_OBJECT_0:
                raise
        if pj.K.WaitForSingleObject(handle, 10_000) != pj.WAIT_OBJECT_0:
            raise pj.ContainmentError(0, "rescue", f"process {pid} did not signal within the bound")
        return "ended"
    finally:
        pj.K.CloseHandle(handle)


class HostIdentity:
    def __init__(self, pid):
        self.pid, self.created, self.read_errors = pid, None, []  # created None: unavailable (never compared)

    def read(self, fn, handle):
        try:
            self.created = fn(handle) or None
        except Exception as error:  # noqa: BLE001
            self.read_errors.append(error)


class HostLeftRunning(Exception):
    pass


class HostIdentityUnavailable(HostLeftRunning):
    pass


class HostRefError(Exception):
    pass


def settle_host(native, handle, identity, close, bound_ms=BOUND):
    """The fixture's one policy: at most two identity reads and two terminate-and-wait attempts, then close anyway."""
    errors, closing, dead = [], [], False
    try:
        if identity.created is None:
            identity.read(native.process_times, handle)  # the one more read, through the still-held handle
        for _ in range(2):
            pj.attempt(errors, native.terminate_process, handle)
            if pj.attempt(errors, native.wait_exit, handle, bound_ms) == pj.WAIT_OBJECT_0:
                dead = True
                break
    finally:
        pj.attempt(closing, close)
    if dead:
        return closing  # the close errors, if any: the caller decides how loud they are
    who = f"created at FILETIME {identity.created}" if identity.created else "cannot be identified automatically"
    kind = HostLeftRunning if identity.created else HostIdentityUnavailable
    why = errors + closing + identity.read_errors
    left = kind(f"death could not be proven within {bound_ms} ms; process {identity.pid} {who}; {why}")
    left.identity, left.errors = identity, errors
    if not identity.created and identity.read_errors:
        raise left from identity.read_errors[-1]
    raise left


class HostRef:
    """The fixture's own duplicate of the host's process handle: it names the host after the helper closed its own."""

    def __init__(self, handle, identity):
        self.handle, self.identity, self.closed, self.dead = handle, identity, False, False

    def is_dead(self):
        return pj.K.WaitForSingleObject(self.handle, 0) == pj.WAIT_OBJECT_0

    def _close(self):
        self.closed = True
        if not pj.K.CloseHandle(self.handle):
            raise pj.err("CloseHandle")

    def end(self, native=None):
        closing = settle_host(native or pj.Native(), self.handle, self.identity, self._close)
        self.dead = True
        raise_first(closing)  # death was proven, but a failed close is still loud


def raise_first(errors):
    """Raise the first error with the others attached: one failure never hides, and never skips, the rest."""
    for extra in errors[1:]:
        pj.attach(errors[0], extra)
    if errors:
        raise errors[0]


def duplicate(handle):
    out, me = pj.wintypes.HANDLE(), pj.K.GetCurrentProcess()
    if not pj.K.DuplicateHandle(me, handle, me, ctypes.byref(out), 0, False, 2):
        raise pj.err("DuplicateHandle")
    return out.value


NATIVE = (
    "_create",
    "_configure",
    "create_job",
    "assign",
    "_snapshot",
    "threads_of",
    "open_thread",
    "thread_owner",
    "resume",
    "terminate_process",
    "wait_exit",
    "process_times",
    "terminate_job",
    "active",
    "close",
    "close_process",
)


class Double(pj.Native):
    """A controlled native boundary: records calls and handles, replaces named calls, and owns the host reference."""

    def __init__(self, *, flags=None, popen_error=None, dup=duplicate, **over):
        self.opened, self.closed, self.calls, self.procs, self.refs = [], [], [], [], []
        self.kinds, self.witness, self.dup_failures = {}, None, 0
        self.flags, self.popen_error, self.dup = flags or (lambda f: f), popen_error, dup
        for name in NATIVE:
            setattr(self, name, self._spy(name, over.pop(name, None) or getattr(self, name)))
        assert not over, over

    def _spy(self, name, fn):
        def call(*args):
            self.calls.append(name)
            result = fn(*args)  # a close that raised is not recorded: the ledger never pretends
            if name in ("close", "close_process"):
                self.closed.append(args[0] if name == "close" else int(args[0]._handle))
            return result

        return call

    def _opened(self, kind, handle):
        self.opened.append(handle)
        self.kinds[handle] = kind
        return handle

    def balanced(self):
        return Counter(self.opened) == Counter(self.closed)

    def popen(self, argv, flags, **kw):
        self.calls.append("popen")
        if self.popen_error:
            raise self.popen_error
        proc = super().popen(argv, self.flags(flags), **kw)  # from here this wrapper owns the real process
        self.procs.append(proc)
        handle, identity = int(proc._handle), HostIdentity(proc.pid)
        try:
            # test-only, never seen by the code under test: still a fallible acquisition, so inside the guard
            self.witness = duplicate(handle)
            identity.read(self.process_times, handle)
            self.refs.append(HostRef(self.dup(handle), identity))
        except Exception as dup_error:
            self.dup_failures += 1

            def close():
                try:
                    proc.poll()
                finally:  # a poll error never skips closing the original handle
                    self.close_process(proc)

            try:
                closing = settle_host(self, handle, identity, close, BOUND)
            except HostLeftRunning as left:
                raise left from dup_error
            refused = HostRefError(f"host reference failed; the host was ended: {dup_error}")
            refused.proven_dead, refused.read_errors, refused.cleanup_errors = True, identity.read_errors, closing
            raise refused from dup_error
        return proc

    def witness_alive(self):
        return pj.K.WaitForSingleObject(self.witness, 0) == pj.WAIT_TIMEOUT

    def end_witness(self):
        pj.Native().terminate_process(self.witness)
        pj.K.WaitForSingleObject(self.witness, 10_000)

    def teardown(self, rescued):
        errors = []
        for ref in self.refs:
            if not ref.closed:
                alive = not ref.is_dead()
                pj.attempt(errors, ref.end)
                if alive:
                    rescued.append(f"host {ref.identity.pid}")
        if self.witness:
            pj.attempt(errors, pj.Native().close, self.witness)
        if len(self.refs) + self.dup_failures != len(self.procs):
            errors.append(AssertionError("a real host has no host reference"))
        raise_first(errors)


@pytest.fixture
def double():
    made, rescued = [], []

    def make(**kw):
        made.append(Double(**kw))
        return made[-1]

    yield make
    errors = []
    for each in made:
        pj.attempt(errors, each.teardown, rescued)
    raise_first(errors)
    assert not rescued, f"the finalizer had to end: {rescued}"  # the body should have seen it


class Chain:
    def __init__(self, owner, log, log_path, directory, control, native):
        self.owner, self.log, self.log_path, self.dir, self.control, self.native = (
            owner,
            log,
            log_path,
            directory,
            control,
            native,
        )
        self.ids = {name: identity_of(directory / name) for name in ("cmd", "sleeper")}

    def alive(self, name):
        return alive_by_identity(*self.ids[name])

    def gone(self, name):
        """Gone within a bound: process objects are signalled a few ms after the job's count reaches 0."""
        return until(lambda: not self.alive(name), 5)

    def in_job(self, process):
        flag = pj.wintypes.BOOL()
        assert pj.K.IsProcessInJob(process, self.owner.job, ctypes.byref(flag))
        return bool(flag)


def release_chain(ids, control, errors):
    """Every owned release on its own, so one failure never skips the rest. Returns what the rescue had to end."""
    rescued = []
    for name, (pid, created) in ids.items():
        if pj.attempt(errors, rescue, pid, created) == "ended":
            rescued.append(name)
    if control is not None:
        pj.attempt(errors, control.kill)  # by its own handle
        pj.attempt(errors, control.wait)
    return rescued


def release_owner(owner, log, errors):
    """What the body left open: the job (closing it ends every member) and the log. True if the job was still open."""
    still_open = not owner._done
    if still_open:
        pj.attempt(errors, owner.abandon)
    pj.attempt(errors, log.close)
    return still_open


def open_chain(mode, tmp_path, double):
    """host -> cmd.exe -> a Python sleeper that holds the log; modes: 'host' stays, 'host-exits' leaves the child."""
    script, native = tmp_path / "chain.py", double()
    script.write_text(CHAIN)
    owner, log = pj.start_logged(
        [PY, str(script), mode, str(tmp_path)], tmp_path / "log", native=native, cwd=str(tmp_path)
    )
    control, errors, built = None, [], None
    try:
        control = subprocess.Popen(SLEEP)
        assert until(lambda: all((tmp_path / n).exists() for n in ("ready", "cmd"))), "the chain did not come up"
        built = Chain(owner, log, tmp_path / "log", tmp_path, control, native)
    except BaseException as setup:  # nothing was yielded: release now, and keep this error primary
        release_chain({}, control, errors)
        release_owner(owner, log, errors)
        for extra in errors:
            pj.attach(setup, extra)
        raise
    try:
        yield built
    finally:
        rescued = release_chain(built.ids, control, errors)
        if release_owner(owner, log, errors):
            rescued.append("job")
    raise_first(errors)
    assert not rescued, f"the finalizer had to end: {rescued}"
    assert all(built.gone(n) for n in built.ids)


@pytest.fixture
def chain(request, tmp_path, double):
    yield from open_chain(getattr(request, "param", "host"), tmp_path, double)


# ---- real chain: normal teardown, host leaving, a body exception, close-only (kill on close) ----


def test_a_normal_teardown_ends_every_descendant_and_releases_everything(chain):
    me = pj.K.GetCurrentProcess()
    assert chain.in_job(int(chain.owner.proc._handle)) and not chain.in_job(int(chain.control._handle))
    assert not chain.in_job(me)  # read-only: the running pytest is never in the job
    assert chain.alive("sleeper") and not removable(chain.log_path, 0.3)  # the sleeper holds the log
    pj.stop(chain.owner, chain.log)
    assert chain.gone("sleeper") and chain.gone("cmd") and chain.control.poll() is None
    assert chain.owner.proc._handle.closed and removable(chain.log_path)


@pytest.mark.parametrize("chain", ["host-exits"], indirect=True)
def test_the_job_still_holds_the_child_after_the_host_exited_first(chain):
    assert until(lambda: chain.owner.poll() is not None)
    assert chain.alive("sleeper") and chain.owner.active() >= 1  # the owner retained the job
    pj.stop(chain.owner, chain.log)
    assert chain.gone("sleeper") and removable(chain.log_path)


def test_a_body_exception_still_ends_the_job_through_the_shared_stop(chain):
    with pytest.raises(RuntimeError, match="the body"):
        try:
            raise RuntimeError("the body")
        finally:
            pj.stop(chain.owner, chain.log)
    assert chain.gone("sleeper") and removable(chain.log_path)


def test_closing_the_job_handle_alone_ends_the_children(chain):
    chain.owner.abandon()  # no end(), no terminate, no rescue before this assertion
    assert chain.gone("sleeper") and chain.owner.proc._handle.closed
    assert until(chain.native.refs[0].is_dead)  # the host too: nothing else ended anything
    chain.log.close()


PROCESS_TERMINATE = 0x1


def test_a_chain_left_running_is_ended_through_its_job_and_never_by_a_recorded_number(tmp_path, double, monkeypatch):
    """The maintainers' read of #697: cmd.exe and the sleeper are known to the fixture only by the numbers in their
    marker files, so it never opens them with terminate rights. A chain the body left running is ended by closing the
    private job the fixture holds, and the finalizer says that it had to."""
    steps = open_chain("host", tmp_path, double)
    chain = next(steps)
    asked, real_open = [], pj.K.OpenProcess
    monkeypatch.setattr(
        pj.K, "OpenProcess", lambda access, inherit, pid: asked.append((access, pid)) or real_open(access, inherit, pid)
    )
    with pytest.raises(AssertionError, match=r"the finalizer had to end: \['job'\]"):
        next(steps)  # the body did not stop the chain: the fixture's teardown runs
    assert not [pid for access, pid in asked if access & PROCESS_TERMINATE], asked
    assert not chain.alive("cmd") and not chain.alive("sleeper")  # ended through the job, looked at only


def test_a_descendant_still_running_after_its_job_closed_is_reported_and_left_alone(monkeypatch):
    """Look only: a descendant the job did not end is reported by name and number, never ended by its number."""
    monkeypatch.setattr(pj.K, "OpenProcess", _raiser(AssertionError("no process is opened here")))
    looked = []

    def gone(name):
        looked.append(name)
        if name == "cmd":
            raise OSError("liveness query failed")
        return name != "sleeper"

    errors = []
    report_left(SimpleNamespace(ids={"cmd": (1, 42), "sleeper": (2, 43)}, gone=gone), errors)
    assert looked == ["cmd", "sleeper"]  # one failed look never skips the next
    assert [str(e) for e in errors] == [
        "liveness query failed",
        "sleeper (process 2) is still running after its job was closed; it was not stopped by its number",
    ]


def test_a_host_that_is_not_suspended_any_more_is_refused_with_a_suspend_count_of_zero(double):
    # A running Windows process has several threads within milliseconds (loader threads), so a live host cannot witness
    # "count 0" under the one-thread check. This is the deterministic witness: the real ResumeThread runs once more,
    # and the second call answers 0, which is what "already running" looks like to the helper.
    def resume_twice(handle):
        pj.Native().resume(handle)
        return pj.Native().resume(handle)

    native = double(resume=resume_twice)
    with pytest.raises(pj.ContainmentError) as caught:
        pj.ContainedProcess(SLEEP, native=native, reap_ms=3000)
    cause = caught.value.__cause__
    assert (cause.call, cause.count) == ("ResumeThread", 0) and caught.value.proven_dead
    assert native.balanced() and native.procs[0]._handle.closed


# ---- boundary tables: setup failures, creation failures, end() failures ----


def fail(call, code=5):
    def raiser(*args):
        raise pj.ContainmentError(code, call)

    return raiser


THREAD_CASES = [  # name, replaced call, the failing call named (a tuple: either), ResumeThread reached? (None: either)
    ("stale owner", {"thread_owner": lambda h: 1}, "GetProcessIdOfThread", False),
    ("owner query fails", {"thread_owner": lambda h: 0}, "GetProcessIdOfThread", False),
    ("OpenThread fails", {"open_thread": fail("OpenThread")}, "OpenThread", False),
    ("resume reports 2", {"resume": lambda h: 2}, "ResumeThread", True),
    ("resume fails", {"resume": lambda h: pj.WAIT_FAILED}, "ResumeThread", True),
    ("snapshot fails", {"_snapshot": fail("CreateToolhelp32Snapshot")}, "CreateToolhelp32Snapshot", False),
    ("two candidates", {"threads_of": lambda pid: [1, 2]}, "Toolhelp32", False),
    (
        "started running: no CREATE_SUSPENDED",
        {"flags": lambda f: f & ~pj.CREATE_SUSPENDED},
        ("Toolhelp32", "ResumeThread"),
        None,
    ),
]


@pytest.mark.parametrize("over, call, resumed", [c[1:] for c in THREAD_CASES], ids=[c[0] for c in THREAD_CASES])
def test_a_setup_failure_ends_the_exact_host_and_releases_everything(double, over, call, resumed):
    native = double(**over)
    with pytest.raises(pj.ContainmentError) as caught:
        pj.ContainedProcess(SLEEP, native=native)
    assert caught.value.call in (call if isinstance(call, tuple) else (call,))
    assert caught.value.proven_dead and not caught.value.cleanup_errors
    assert resumed is None or ("resume" in native.calls) is resumed
    assert (
        native.procs[0].returncode is not None and native.procs[0]._handle.closed and native.balanced()
    )  # no phantom close


CREATION_CASES = [  # name, double arguments, calls that must not happen
    ("job creation fails", {"_create": fail("CreateJobObjectW")}, ("popen", "_configure", "assign")),
    ("configuration fails after creation", {"_configure": fail("SetInformationJobObject")}, ("popen", "assign")),
    ("popen fails after the job", {"popen_error": OSError("no process")}, ("assign",)),
]


@pytest.mark.parametrize("over, never", [c[1:] for c in CREATION_CASES], ids=[c[0] for c in CREATION_CASES])
def test_a_failure_before_any_host_exists_closes_what_was_made_and_keeps_the_error(double, over, never):
    native = double(**over)
    with pytest.raises((pj.ContainmentError, OSError)) as caught:
        pj.ContainedProcess(SLEEP, native=native)
    assert str(caught.value) and not native.procs and not set(never) & set(native.calls) and native.balanced()


END_CASES = [  # name, replaced call, reap bound, what the error says
    ("accounting query fails", {"active": fail("QueryInformationJobObject")}, 3000, "QueryInformationJobObject"),
    ("job never empties", {"active": lambda job: 1}, 150, "still in the job"),
    ("job termination fails", {"terminate_job": fail("TerminateJobObject")}, 150, "TerminateJobObject"),
]


@pytest.mark.parametrize("over, ms, text", [c[1:] for c in END_CASES], ids=[c[0] for c in END_CASES])
def test_end_failures_are_errors_never_empty_and_still_release_everything(double, over, ms, text):
    native = double(**over)
    owner = pj.ContainedProcess(SLEEP, native=native, reap_ms=ms)
    with pytest.raises(pj.ContainmentError, match=text):
        owner.end()
    assert owner.job is None and owner.proc._handle.closed and native.balanced()
    assert until(native.refs[0].is_dead)  # closing the job handle (kill on close) is the last resort


def test_the_close_of_a_thread_handle_failing_never_hides_the_original_error(double):
    def bad_close(handle):
        if native.kinds.get(handle) == "thread":
            pj.Native.close(native, handle)  # really close it, record that, then fail
            native.closed.append(handle)
            raise OSError("close failed")
        pj.Native.close(native, handle)

    native = double(close=bad_close, resume=lambda h: 2)
    with pytest.raises(pj.ContainmentError) as caught:
        pj.ContainedProcess(SLEEP, native=native)
    assert caught.value.call == "ResumeThread" and "2" in str(caught.value)
    assert [str(e) for e in caught.value.__cause__.cleanup_errors] == ["close failed"]
    assert native.procs[0]._handle.closed and native.balanced()


# ---- refused assignment (#652): the double and the real kernel; helper-side survivors ----


def refuse(job, process):
    ctypes.set_last_error(5)
    return False


def rights_denied_assign(native):
    def assign(job, process):  # the real call, with a handle that lacks the rights: the kernel answers error 5
        weak = native._opened("weak", pj.K.OpenProcess(0x1000, False, pj.K.GetProcessId(process)))
        try:
            ok = pj.K.AssignProcessToJobObject(job, weak)
            code = ctypes.get_last_error()
        finally:
            native.close(weak)
        ctypes.set_last_error(code)
        return bool(ok)

    return assign


@pytest.mark.parametrize("kind", ["double", "kernel"])
def test_a_refused_assignment_ends_the_exact_host_and_names_the_issue_and_the_native_error(tmp_path, double, kind):
    marker, native = tmp_path / "ran", double() if kind == "kernel" else double(assign=refuse)
    if kind == "kernel":
        native.assign = native._spy("assign", rights_denied_assign(native))
    argv = [PY, "-c", f"open({str(marker)!r}, 'w').close(); import time; time.sleep(60)"]
    with pytest.raises(pj.ContainmentError) as caught:
        pj.start_logged(argv, tmp_path / "log", native=native, reap_ms=3000)
    error = caught.value
    assert (error.call, error.code) == (pj.ASSIGN, 5) and error.__cause__.call == pj.ASSIGN
    assert "#652" in str(error) and "ended and reaped before it ran anything" in str(error) and error.proven_dead
    assert "resume" not in native.calls and not marker.exists() and removable(tmp_path / "log")
    assert native.procs[0].returncode is not None and native.procs[0]._handle.closed and native.balanced()


def slow_wait(seen):
    def wait(handle, ms):
        seen.append(ms)
        return pj.WAIT_TIMEOUT

    return wait


SURVIVOR_CASES = [  # name, replaced calls, reap bound, expected in the message, identity printed
    ("termination fails", {"terminate_process": fail("TerminateProcess")}, 200, "could not be proven", True),
    ("the wait times out", {"wait_exit": slow_wait([])}, pj.REAP_MS, "could not be proven", True),
    ("identity unreadable too", {"terminate_process": fail("TerminateProcess"), "process_times": fail("Times")},
     200, "cannot be identified automatically", False),
]  # fmt: skip


@pytest.mark.parametrize("over, ms, text, printed", [c[1:] for c in SURVIVOR_CASES], ids=[c[0] for c in SURVIVOR_CASES])
def test_helper_side_survivors_are_loud_keep_the_assignment_error_and_close_everything(
    tmp_path, double, over, ms, text, printed
):
    seen = []
    if "wait_exit" in over:
        over = {"wait_exit": slow_wait(seen)}
    native = double(assign=refuse, **over)
    with pytest.raises(pj.ContainmentError) as caught:
        pj.start_logged(SLEEP, tmp_path / "log", native=native, reap_ms=ms)
    error, ref = caught.value, native.refs[0]
    assert error.__cause__.call == pj.ASSIGN and text in str(error) and "#652" in str(error)
    assert (str(ref.identity.created) in str(error)) is printed and "ended and reaped" not in str(error)
    assert native.procs[0]._handle.closed and native.balanced() and not error.proven_dead
    assert seen in ([], [ms])  # the recorded bound is the real one, and it is finite
    if "wait_exit" not in over:
        assert (
            not ref.is_dead()
        )  # the termination really failed: the host is still alive through the fixture's own reference
    ref.end()  # the live-host rescue (in the wait-only case the real termination may already have completed)
    assert ref.dead and native.balanced()


# ---- the fixture's reference: acquisition, settlement and an unavailable identity ----

CRASH = OSError("duplication failed")
ACQUISITION = [  # name, route, duplication fails, termination fails, reads: ok|fail|first, expected type
    ("duplication fails, termination works", "acquisition", True, False, "ok", HostRefError),
    ("unproven on acquisition", "acquisition", True, True, "ok", HostLeftRunning),
    ("unproven in the finalizer", "finalizer", False, True, "ok", HostLeftRunning),
    ("unavailable on acquisition", "acquisition", True, True, "fail", HostIdentityUnavailable),
    ("unavailable in the finalizer", "finalizer", False, True, "fail", HostIdentityUnavailable),
    ("unreadable but proven dead", "acquisition", True, False, "fail", HostRefError),
    ("second read recovers", "acquisition", True, True, "first", HostLeftRunning),
]  # fmt: skip


@pytest.mark.parametrize(
    "route, dup_fails, term_fails, reads, expected", [c[1:] for c in ACQUISITION], ids=[c[0] for c in ACQUISITION]
)
def test_host_reference_acquisition_and_settlement(double, monkeypatch, route, dup_fails, term_fails, reads, expected):
    read_calls, term_calls, opened = [], [], []
    real_open = pj.K.OpenProcess

    def times(handle):
        read_calls.append(handle)
        if reads == "fail" or (reads == "first" and len(read_calls) == 1):
            raise pj.ContainmentError(5, "GetProcessTimes")
        return pj.Native().process_times(handle)

    def terminate(handle):
        term_calls.append(handle)
        if term_fails:
            raise pj.ContainmentError(5, "TerminateProcess")
        pj.Native().terminate_process(handle)

    native = double(
        process_times=times,
        terminate_process=terminate,
        dup=(lambda h: (_ for _ in ()).throw(CRASH)) if dup_fails else duplicate,
    )
    monkeypatch.setattr(pj.K, "OpenProcess", lambda *a: opened.append(a) or real_open(*a))
    if route == "acquisition":
        with pytest.raises((HostRefError, HostLeftRunning)) as caught:
            pj.ContainedProcess(SLEEP, native=native)
        owner, original = None, native.procs[0]
        assert caught.value.__cause__ is CRASH and original._handle.closed and native.balanced()
    else:
        owner = pj.ContainedProcess(SLEEP, native=native)
        with pytest.raises(HostLeftRunning) as caught:
            native.refs[0].end(native)
        assert native.refs[0].closed
    error = caught.value
    assert type(error) is expected
    assert len(read_calls) == (2 if reads == "fail" else 1 if reads == "ok" else 2) and len(term_calls) == (
        2 if term_fails else 1
    )
    if term_fails:
        assert native.witness_alive()
        text = str(error)
        if expected is HostIdentityUnavailable:
            assert "cannot be identified automatically" in text and "FILETIME" not in text
            if route == "finalizer":
                assert isinstance(error.__cause__, pj.ContainmentError) and error.__cause__.call == "GetProcessTimes"
            for bad in (None, 0):  # unknown is never a match, and nothing is opened or terminated by a number alone
                with pytest.raises(RescueRefused):
                    rescue(error.identity.pid, bad)
            assert not opened and len(term_calls) == 2 and native.witness_alive()
            native.end_witness()
        else:
            created = pj.Native().process_times(native.witness)
            assert error.identity.created == created and str(created) in str(error)
            assert rescue(error.identity.pid, created) == "ended"  # the identity-verified rescue ends exactly it
            assert not native.witness_alive()  # and the host is really gone, not only reported ended
    else:
        assert not native.witness_alive() and error.proven_dead
        assert len(error.read_errors) == (
            2 if reads == "fail" else 0
        )  # read errors are kept, never an exact-rescue claim
    if owner:
        owner.end()
    assert native.balanced()


# ---- shared helpers: the first error stays primary when closing the log also fails ----


class BadLog:
    def close(self):
        raise OSError("the log did not close")


def test_rescue_never_ends_a_process_that_only_shares_the_number_of_the_recorded_one():
    mine, other = subprocess.Popen(SLEEP), subprocess.Popen(SLEEP)
    try:
        other_created = pj.Native().process_times(int(other._handle))
        assert rescue(mine.pid, other_created) == "mismatch" and mine.poll() is None  # a controlled mismatch
        assert rescue(mine.pid, pj.Native().process_times(int(mine._handle))) == "ended"
        assert mine.wait(timeout=10) is not None and other.poll() is None
    finally:
        other.kill()
        mine.kill()
        other.wait()
        mine.wait()


def test_stop_reports_a_log_that_only_fails_to_close_and_keeps_the_end_failure_primary_when_both_fail(double):
    owner = pj.ContainedProcess(SLEEP, native=double())
    with pytest.raises(OSError, match="the log did not close"):
        pj.stop(owner, BadLog())  # only the close fails: reported normally
    boom = pj.ContainmentError(5, "end", "job stuck")
    owner.end = lambda: (_ for _ in ()).throw(boom)
    with pytest.raises(pj.ContainmentError, match="job stuck") as caught:
        pj.stop(owner, BadLog())
    assert caught.value is boom and [str(e) for e in boom.cleanup_errors] == ["the log did not close"]


def test_stop_closes_a_real_log_even_when_end_fails(tmp_path, double):
    native = double(active=fail("QueryInformationJobObject"))
    owner, log = pj.start_logged(SLEEP, tmp_path / "log", native=native, reap_ms=300)
    with pytest.raises(pj.ContainmentError, match="QueryInformationJobObject"):
        pj.stop(owner, log)
    assert log.closed and removable(tmp_path / "log") and native.balanced()


def test_start_logged_keeps_the_construction_error_primary_when_the_log_also_fails_to_close(
    monkeypatch, tmp_path, double
):
    monkeypatch.setattr(pj, "open", lambda *a, **k: BadLog(), raising=False)
    failure = OSError("no process")
    with pytest.raises(OSError, match="no process") as caught:
        pj.start_logged(SLEEP, tmp_path / "log", native=double(popen_error=failure))
    assert caught.value is failure and [str(e) for e in failure.cleanup_errors] == ["the log did not close"]


# ---- round 2: every acquisition owned, every release isolated, first errors primary, exits claimed on proof ----


class _Handle:
    """A fake process handle that remembers being closed."""

    closed = False

    def __int__(self):
        return 777777

    def Close(self):
        self.closed = True


def _fake_host(monkeypatch, poll=lambda: None):
    handle = _Handle()
    proc = SimpleNamespace(pid=424242, _handle=handle, poll=poll)
    monkeypatch.setattr(pj.subprocess, "Popen", lambda *a, **k: proc)
    return handle


def _raiser(error):
    def raiser(*args):
        raise error

    return raiser


def _fake_native(**over):
    """A boundary double whose host, job and process close are all fakes: nothing real is created."""
    plain = {"create_job": lambda: 123, "close": lambda h: None, "terminate_process": lambda h: None}
    plain.update(wait_exit=lambda h, ms: pj.WAIT_OBJECT_0, close_process=lambda p: p._handle.Close())
    return Double(**{**plain, **over})


def test_a_poll_error_in_the_acquisition_cleanup_never_skips_closing_the_original_handle(monkeypatch):
    handle = _fake_host(monkeypatch, _raiser(OSError("poll failed")))
    monkeypatch.setitem(globals(), "duplicate", lambda h: 888888)  # the witness
    native = _fake_native(dup=_raiser(OSError("rescue duplicate failed")), process_times=lambda h: 42)
    with pytest.raises(HostRefError) as caught:
        pj.ContainedProcess(["unused"], native=native)
    assert handle.closed and str(caught.value.__cause__) == "rescue duplicate failed"
    assert [str(e) for e in caught.value.cleanup_errors] == ["poll failed"]  # recorded beside the primary error


def test_a_failing_witness_duplication_still_settles_and_closes_the_real_host(monkeypatch):
    handle, ended = _fake_host(monkeypatch), []
    monkeypatch.setitem(globals(), "duplicate", _raiser(OSError("witness failed")))
    native = _fake_native(terminate_process=ended.append)
    with pytest.raises(HostRefError):
        pj.ContainedProcess(["unused"], native=native)
    assert ended == [777777] and handle.closed and native.dup_failures == 1


def test_a_reference_finalizer_error_never_skips_the_witness_close(monkeypatch):
    native, closed = Double(), []
    native.procs, native.witness = [object()], 777777
    end = _raiser(HostLeftRunning("unproven"))
    native.refs = [SimpleNamespace(closed=False, identity=SimpleNamespace(pid=424242), is_dead=lambda: False, end=end)]
    monkeypatch.setattr(pj.K, "CloseHandle", lambda h: closed.append(h) or 1)
    rescued = []
    with pytest.raises(HostLeftRunning):
        native.teardown(rescued)
    assert 777777 in closed and rescued == ["host 424242"]


def test_a_descendant_rescue_error_never_skips_the_control_release(monkeypatch):
    seen = []
    control = SimpleNamespace(kill=lambda: seen.append("kill"), wait=lambda: seen.append("wait"))
    monkeypatch.setitem(globals(), "rescue", _raiser(OSError("identity query failed")))
    errors = []
    assert release_chain({"cmd": (1, 42), "sleeper": (2, 43)}, control, errors) == []
    assert seen == ["kill", "wait"] and [str(e) for e in errors] == ["identity query failed"] * 2


def test_a_failed_native_close_is_an_error_and_never_balances_the_ledger(monkeypatch):
    def failed(handle):
        ctypes.set_last_error(6)
        return 0

    monkeypatch.setattr(pj.K, "CloseHandle", failed)
    with pytest.raises(pj.ContainmentError, match="CloseHandle"):
        pj.Native().close(777777)
    native = Double()  # the ledger counts only closes that succeeded
    native._opened("snapshot", 5)
    pj.attempt([], native.close, 5)
    assert not native.balanced()


def test_a_snapshot_close_error_never_replaces_the_enumeration_error(monkeypatch):
    native = pj.Native()

    def first(*args):
        ctypes.set_last_error(5)
        return 0

    monkeypatch.setattr(native, "_snapshot", lambda: 777777)
    monkeypatch.setattr(pj.K, "Thread32First", first)
    monkeypatch.setattr(native, "close", _raiser(OSError("snapshot close failed")))
    with pytest.raises(pj.ContainmentError) as caught:
        native.threads_of(424242)
    assert caught.value.call == "Thread32Next"
    assert [str(e) for e in caught.value.cleanup_errors] == ["snapshot close failed"]


def test_an_access_denied_open_is_never_read_as_gone_but_a_missing_process_is(monkeypatch):
    def failing(code):
        def opener(*args):
            ctypes.set_last_error(code)
            return 0

        return opener

    monkeypatch.setattr(pj.K, "OpenProcess", failing(5))
    for ask in (alive_by_identity, rescue):
        with pytest.raises(pj.ContainmentError, match="OpenProcess"):
            ask(424242, 42)
    monkeypatch.setattr(pj.K, "OpenProcess", failing(87))  # ERROR_INVALID_PARAMETER: no such process
    assert alive_by_identity(424242, 42) is False and rescue(424242, 42) == "gone"


@pytest.mark.parametrize("wait", [pj.WAIT_FAILED, pj.WAIT_TIMEOUT])
def test_a_rescue_that_cannot_prove_the_exit_is_never_reported_ended(monkeypatch, wait):
    monkeypatch.setattr(pj.K, "OpenProcess", lambda *a: 777777)
    monkeypatch.setattr(pj.Native, "process_times", lambda self, h: 42)
    monkeypatch.setattr(pj.Native, "terminate_process", lambda self, h: None)
    monkeypatch.setattr(pj.K, "WaitForSingleObject", lambda h, ms: wait)
    monkeypatch.setattr(pj.K, "CloseHandle", lambda h: 1)
    with pytest.raises(pj.ContainmentError, match="did not signal"):
        rescue(424242, 42)


# ---- round 3: a setup failure releases what is already owned and keeps its error; a failed wait is no exit proof ----


def _setup_failing_chain(monkeypatch, tmp_path, close):
    """Drive the chain fixture until the control sleeper cannot be created; returns (setup error, what was closed)."""
    seen, setup = [], OSError("control failed")
    owner, log = SimpleNamespace(_done=False, abandon=lambda: seen.append("job")), SimpleNamespace(close=close(seen))
    monkeypatch.setattr(pj, "start_logged", lambda *a, **k: (owner, log))
    monkeypatch.setattr(subprocess, "Popen", _raiser(setup))
    with pytest.raises(OSError) as caught:
        next(open_chain("host", tmp_path, lambda: object()))
    assert caught.value is setup  # the setup error stays primary
    return setup, seen


def test_a_failed_control_creation_closes_the_already_owned_job_and_log(monkeypatch, tmp_path):
    _, seen = _setup_failing_chain(monkeypatch, tmp_path, lambda seen: lambda: seen.append("log"))
    assert seen == ["job", "log"]


def test_a_failed_control_creation_keeps_the_cleanup_errors_beside_the_setup_error(monkeypatch, tmp_path):
    closing = OSError("log close failed")
    setup, seen = _setup_failing_chain(monkeypatch, tmp_path, lambda seen: _raiser(closing))
    assert setup.cleanup_errors == [closing] and seen == ["job"]  # the job was still closed


def test_a_failed_liveness_wait_is_never_proof_of_death(monkeypatch):
    monkeypatch.setattr(pj.K, "OpenProcess", lambda *a: 777777)
    monkeypatch.setattr(pj.Native, "process_times", lambda self, h: 42)
    monkeypatch.setattr(pj.K, "WaitForSingleObject", lambda h, ms: pj.WAIT_FAILED)
    monkeypatch.setattr(pj.K, "CloseHandle", lambda h: 1)
    with pytest.raises(pj.ContainmentError, match="liveness unknown"):
        alive_by_identity(424242, 42)
