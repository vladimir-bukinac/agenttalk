"""A private Windows job for the live-supervisor tests' host (test-only; nothing here ships).

The host is created suspended, joins its own kill-on-close job, and is resumed only then, so it runs no code outside the
job and every child and grandchild is a member. Ending the job ends all of them; closing the job handle does too. Ending
is bounded and asks the job's own accounting; the kernel signals each member's process object a few ms after the count
reaches 0. Every handle this module opens has one owner and one close point, also when a step fails halfway
(see ContainedProcess._release).
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import time

CREATE_SUSPENDED = 0x4
WAIT_OBJECT_0, WAIT_TIMEOUT, WAIT_FAILED = 0, 0x102, 0xFFFFFFFF
REAP_MS = 10_000
ASSIGN = "AssignProcessToJobObject"
K = ctypes.WinDLL("kernel32", use_last_error=True) if os.name == "nt" else None


if K is not None:
    from ctypes import wintypes

    class _Basic(ctypes.Structure):
        _fields_ = [
            ("a", ctypes.c_longlong),
            ("b", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("c", ctypes.c_size_t),
            ("d", ctypes.c_size_t),
            ("e", wintypes.DWORD),
            ("f", ctypes.c_size_t),
            ("g", wintypes.DWORD),
            ("h", wintypes.DWORD),
        ]

    class _Extended(ctypes.Structure):
        _fields_ = [("Basic", _Basic), ("Io", ctypes.c_ulonglong * 6), ("m", ctypes.c_size_t * 4)]

    class _Accounting(ctypes.Structure):
        _fields_ = [
            ("t", ctypes.c_longlong * 4),
            ("pf", wintypes.DWORD),
            ("TotalProcesses", wintypes.DWORD),
            ("ActiveProcesses", wintypes.DWORD),
            ("TotalTerminatedProcesses", wintypes.DWORD),
        ]

    class _ThreadEntry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ThreadID", wintypes.DWORD),
            ("th32OwnerProcessID", wintypes.DWORD),
            ("tpBasePri", ctypes.c_long),
            ("tpDeltaPri", ctypes.c_long),
            ("dwFlags", wintypes.DWORD),
        ]

        H, D, B, P = wintypes.HANDLE, wintypes.DWORD, wintypes.BOOL, wintypes.LPVOID
        FT = ctypes.POINTER(wintypes.FILETIME)
        for _name, _res, _args in (
            ("CreateJobObjectW", H, [P, wintypes.LPCWSTR]),
            ("SetInformationJobObject", B, [H, ctypes.c_int, P, D]),
            ("QueryInformationJobObject", B, [H, ctypes.c_int, P, D, P]),
            (ASSIGN, B, [H, H]),
            ("TerminateJobObject", B, [H, wintypes.UINT]),
            ("IsProcessInJob", B, [H, H, ctypes.POINTER(B)]),
            ("CloseHandle", B, [H]),
            ("GetProcessId", D, [H]),
            ("CreateToolhelp32Snapshot", H, [D, D]),
            ("Thread32First", B, [H, P]),
            ("Thread32Next", B, [H, P]),
            ("OpenThread", H, [D, B, D]),
            ("GetProcessIdOfThread", D, [H]),
            ("ResumeThread", D, [H]),
            ("TerminateProcess", B, [H, wintypes.UINT]),
            ("WaitForSingleObject", D, [H, D]),
            ("GetProcessTimes", B, [H, FT, FT, FT, FT]),
            ("GetCurrentProcess", H, []),
            ("OpenProcess", H, [D, B, D]),
            ("DuplicateHandle", B, [H, H, H, ctypes.POINTER(H), D, B, D]),
        ):
            _f = getattr(K, _name)
            _f.restype, _f.argtypes = _res, _args


class ContainmentError(OSError):
    """A setup or teardown failure: `call` is the native call, `code` its error, `cleanup_errors` what else failed."""

    def __init__(self, code, call, detail="", *, count=None):
        super().__init__(code, f"{call}: {detail}" if detail else call)
        self.call, self.code, self.count, self.cleanup_errors = call, code, count, []


def err(call):
    return ContainmentError(ctypes.get_last_error(), call)


def attach(error, extra):
    """Keep `error` as the primary failure and record a second one beside it."""
    error.cleanup_errors = [*getattr(error, "cleanup_errors", []), extra]
    if hasattr(error, "add_note"):
        error.add_note(f"a cleanup step also failed: {extra!r}")


def release_beside(failed, fn, *args):
    """A release in a `finally`: its error is raised alone, or attached to `failed` when there already is one."""
    try:
        fn(*args)
    except Exception as closing:  # noqa: BLE001
        if failed is None:
            raise
        attach(failed, closing)


def attempt(errors, fn, *args):
    """Run one cleanup step on its own: a failure is recorded and the next step still runs."""
    try:
        return fn(*args)
    except Exception as error:  # noqa: BLE001 - recorded, never swallowed
        errors.append(error)


class Native:
    """Every native call, so a test can replace one at a time. Handles are opened via _opened and closed via close."""

    def _opened(self, kind, handle):
        return handle

    def _create(self):
        job = K.CreateJobObjectW(None, None)  # unnamed; not inheritable by the host
        if not job:
            raise err("CreateJobObjectW")
        return self._opened("job", job)

    def _configure(self, job):
        info = _Extended()
        info.Basic.LimitFlags = 0x2000  # KILL_ON_JOB_CLOSE; breakaway is not allowed
        if not K.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
            raise err("SetInformationJobObject")

    def create_job(self):
        job = self._create()
        try:
            self._configure(job)
        except BaseException as error:
            try:
                self.close(job)
            except Exception as closing:  # noqa: BLE001
                attach(error, closing)
            raise
        return job

    def popen(self, argv, flags, **kw):
        proc = subprocess.Popen(argv, creationflags=flags, **kw)
        self._opened("process", int(proc._handle))
        return proc

    def assign(self, job, process_handle):
        return bool(K.AssignProcessToJobObject(job, process_handle))

    def _snapshot(self):
        snap = K.CreateToolhelp32Snapshot(0x4, 0)
        if snap in (None, wintypes.HANDLE(-1).value):
            raise err("CreateToolhelp32Snapshot")
        return self._opened("snapshot", snap)

    def threads_of(self, pid):
        snap, failed = self._snapshot(), None
        try:
            entry = _ThreadEntry()
            entry.dwSize = ctypes.sizeof(entry)
            found, ok = [], K.Thread32First(snap, ctypes.byref(entry))
            while ok:
                if entry.th32OwnerProcessID == pid:
                    found.append(entry.th32ThreadID)
                ok = K.Thread32Next(snap, ctypes.byref(entry))
            if ctypes.get_last_error() not in (0, 18):  # 18 = ERROR_NO_MORE_FILES
                raise err("Thread32Next")
            return found
        except Exception as error:
            failed = error
            raise
        finally:
            release_beside(failed, self.close, snap)

    def open_thread(self, tid):
        handle = K.OpenThread(0x2 | 0x800, False, tid)  # suspend/resume and limited query only
        if not handle:
            raise err("OpenThread")
        return self._opened("thread", handle)

    def thread_owner(self, handle):
        return K.GetProcessIdOfThread(handle)  # 0 means the query failed

    def resume(self, handle):
        return K.ResumeThread(handle)  # the previous suspend count; WAIT_FAILED on failure

    def terminate_process(self, handle):
        if not K.TerminateProcess(handle, 1):
            raise err("TerminateProcess")

    def wait_exit(self, handle, ms):
        return K.WaitForSingleObject(handle, ms)

    def process_times(self, handle):
        """The creation time of the process behind `handle`: half of its identity."""
        created, other = wintypes.FILETIME(), [wintypes.FILETIME() for _ in range(3)]
        if not K.GetProcessTimes(handle, ctypes.byref(created), *(ctypes.byref(o) for o in other)):
            raise err("GetProcessTimes")
        return (created.dwHighDateTime << 32) | created.dwLowDateTime

    def terminate_job(self, job):
        if not K.TerminateJobObject(job, 1):
            raise err("TerminateJobObject")

    def active(self, job):
        info = _Accounting()
        if not K.QueryInformationJobObject(job, 1, ctypes.byref(info), ctypes.sizeof(info), None):
            raise err("QueryInformationJobObject")
        return info.ActiveProcesses

    def close(self, handle):
        if not K.CloseHandle(handle):  # zero is failure: report it through the cleanup-error machinery
            raise err("CloseHandle")

    def close_process(self, proc):
        proc._handle.Close()  # waiting does not close it; idempotent
        proc._child_created = False  # the handle is gone: Popen.__del__ must not poll it (it would raise WinError 6)


class ContainedProcess:
    """`proc` is the host (a Popen). Owns the job handle and, until released, the host's process handle."""

    def __init__(self, argv, *, native=None, reap_ms=REAP_MS, **kw):
        self.native, self.reap_ms, self.proc, self.job, self._done = native or Native(), reap_ms, None, None, False
        self.job = self.native.create_job()  # failure: nothing is started, nothing is left open
        try:
            self.proc = self.native.popen(argv, kw.pop("creationflags", 0) | CREATE_SUSPENDED, **kw)
        except BaseException as error:  # no host exists: only the job is released, the error is kept
            try:
                self.native.close(self.job)
            except Exception as closing:  # noqa: BLE001
                attach(error, closing)
            self.job, self._done = None, True
            raise
        try:
            if not self.native.assign(self.job, int(self.proc._handle)):
                raise err(ASSIGN)
            self._resume()
        except BaseException as error:
            self._release(original=error)  # raises a ContainmentError for an Exception; else the bare raise re-raises
            raise

    def _resume(self):
        n, proc = self.native, self.proc
        threads = n.threads_of(proc.pid)
        if len(threads) != 1:
            raise ContainmentError(0, "Toolhelp32", f"expected one thread in the suspended host, found {len(threads)}")
        thread, failed = n.open_thread(threads[0]), None  # a vanished thread is a setup failure, never another id
        try:
            owner = n.thread_owner(thread)
            if owner != proc.pid:  # 0 (the query failed) is a mismatch too: ResumeThread is never called
                raise ContainmentError(
                    0, "GetProcessIdOfThread", f"thread {threads[0]} belongs to process {owner}, not {proc.pid}"
                )
            before = n.resume(thread)
            if before == WAIT_FAILED:
                raise err("ResumeThread")
            if before != 1:
                raise ContainmentError(0, "ResumeThread", f"previous suspend count {before}, expected 1", count=before)
        except Exception as error:
            failed = error
            raise
        finally:
            release_beside(failed, n.close, thread)

    def poll(self):
        return self.proc.poll()

    def active(self):
        return self.native.active(self.job)

    def _release(self, original=None, errors=None):
        """The one cleanup routine. Each step runs alone: a failure never skips a later step or hides `original`.

        On a setup failure the exact host is ended through its own handle: one terminate, one bounded wait (`reap_ms`),
        and, if death could not be proven within that bound, one last identity read before the handle is closed. This is
        the live helper's limit; the fixture's own survivor policy (`settle_host`) is separate, with its own bound.
        """
        n, proc, errors, proven, created = self.native, self.proc, errors if errors is not None else [], None, None
        if original is not None:  # setup failed: the host is still suspended and may hold the log; end the exact host
            handle = int(proc._handle)
            attempt(errors, n.terminate_process, handle)
            proven = attempt(errors, n.wait_exit, handle, self.reap_ms) == WAIT_OBJECT_0
            created = None if proven else attempt(errors, n.process_times, handle)  # one last identity read
        if proc is not None:
            if proven:
                attempt(errors, proc.poll)
            attempt(errors, n.close_process, proc)
        if self.job is not None:
            attempt(errors, n.close, self.job)
        self.job, self._done = None, True
        if original is None:
            if errors:
                errors[0].cleanup_errors = errors[1:]
                raise errors[0]
            return
        if not isinstance(original, Exception):
            return
        call, code = getattr(original, "call", type(original).__name__), getattr(original, "errno", None) or 0
        refusal = (
            " Issue #652 reports this failure in the PowerShell probe; it is not a failure of this test's assertions."
        )
        if proven:
            text = "The host was ended and reaped" + (" before it ran anything." if call == ASSIGN else ".")
        elif created:
            text = (
                f"Death could not be proven within {self.reap_ms} ms; the host may still run and hold the log;"
                f" it is process {proc.pid} created at FILETIME {created}: end exactly it after checking that time."
            )
        else:
            text = (
                f"Death could not be proven within {self.reap_ms} ms; the host may still run and hold the log;"
                f" it cannot be identified automatically (creation time unreadable: {errors[-1:] or 'no error'});"
                f" do not end it by its number alone (process {proc.pid})."
            )
        new = ContainmentError(code, call, f"{original} -- {text}{refusal if call == ASSIGN else ''}")
        new.cleanup_errors, new.proven_dead = errors, proven
        raise new from original

    def end(self):
        """End the job and wait, bounded, until its own accounting says empty and the host is reaped; then release."""
        if self._done:
            return
        n, errors, handle = self.native, [], int(self.proc._handle)
        attempt(errors, n.terminate_job, self.job)
        deadline = time.monotonic() + self.reap_ms / 1000
        while True:
            left = attempt(errors, n.active, self.job)  # a failed query is an error, never "empty"
            if left is None or left == 0:
                break
            if time.monotonic() > deadline:
                errors.append(
                    ContainmentError(0, "end", f"{left} process(es) still in the job after {self.reap_ms} ms")
                )
                break
            time.sleep(0.02)
        if attempt(errors, n.wait_exit, handle, self.reap_ms) != WAIT_OBJECT_0:
            errors.append(ContainmentError(0, "end", f"the host was not reaped within {self.reap_ms} ms"))
        self._release(errors=errors)

    def abandon(self):
        """Close handles only: the kill-on-close flag is what ends the members."""
        self._release(errors=[])


def close_beside(error, log):
    """Close the log after `error`; if that fails too, `error` stays primary and the close error is attached."""
    release_beside(error, log.close)


def start_logged(argv, log_path, *, native=None, **kw):
    """Open the log, start the host with it as stdout and stderr, and return (owner, log)."""
    log = open(log_path, "w", encoding="utf-8")  # noqa: SIM115 - the caller owns it until stop()
    try:
        return ContainedProcess(argv, native=native, stdout=log, stderr=subprocess.STDOUT, **kw), log
    except BaseException as error:
        close_beside(error, log)
        raise


def stop(owner, log):
    """The one teardown: end the job, and always close the log. If both fail, the end failure is the primary error."""
    try:
        owner.end()
    except BaseException as error:
        close_beside(error, log)
        raise
    log.close()
