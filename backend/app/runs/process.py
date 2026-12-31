"""Process isolation and cancellation for workflow invocations."""

import ctypes
import json
import logging
import os
import signal
import subprocess
import sys
import threading
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

if os.name == "nt":
    from ctypes import wintypes


logger = logging.getLogger(__name__)
_WORKERS: dict[str, "WorkflowWorker"] = {}
_WORKERS_LOCK = threading.RLock()


@dataclass
class WorkflowWorker:
    process: subprocess.Popen
    on_finish: Callable[["WorkflowWorker"], None]
    job_handle: Any = None
    cancel_requested: bool = False
    return_code: int | None = None
    output_tail: deque[str] = field(default_factory=lambda: deque(maxlen=200))
    error: str | None = None
    done: threading.Event = field(default_factory=threading.Event)


def _create_windows_job(pid: int):
    class BasicLimitInformation(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_longlong),
            ("PerJobUserTimeLimit", ctypes.c_longlong),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class IoCounters(ctypes.Structure):
        _fields_ = [
            ("ReadOperationCount", ctypes.c_ulonglong),
            ("WriteOperationCount", ctypes.c_ulonglong),
            ("OtherOperationCount", ctypes.c_ulonglong),
            ("ReadTransferCount", ctypes.c_ulonglong),
            ("WriteTransferCount", ctypes.c_ulonglong),
            ("OtherTransferCount", ctypes.c_ulonglong),
        ]

    class ExtendedLimitInformation(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", BasicLimitInformation),
            ("IoInfo", IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.SetInformationJobObject.argtypes = [
        wintypes.HANDLE,
        wintypes.INT,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    kernel32.SetInformationJobObject.restype = wintypes.BOOL
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    information = ExtendedLimitInformation()
    information.BasicLimitInformation.LimitFlags = 0x2000
    if not kernel32.SetInformationJobObject(
        job, 9, ctypes.byref(information), ctypes.sizeof(information)
    ):
        error = ctypes.WinError(ctypes.get_last_error())
        kernel32.CloseHandle(job)
        raise error

    process_handle = kernel32.OpenProcess(0x0001 | 0x0100, False, pid)
    if not process_handle:
        kernel32.CloseHandle(job)
        raise ctypes.WinError(ctypes.get_last_error())
    assigned = kernel32.AssignProcessToJobObject(job, process_handle)
    kernel32.CloseHandle(process_handle)
    if not assigned:
        error = ctypes.WinError(ctypes.get_last_error())
        kernel32.CloseHandle(job)
        raise error
    return job


def _close_windows_job(job_handle) -> None:
    if job_handle:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        if not kernel32.CloseHandle(job_handle):
            raise ctypes.WinError(ctypes.get_last_error())


def _terminate_process_tree(worker: WorkflowWorker) -> None:
    if os.name == "nt":
        _close_windows_job(worker.job_handle)
        worker.job_handle = None
        try:
            worker.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            worker.process.kill()
            worker.process.wait()
        return

    try:
        os.killpg(worker.process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        worker.process.wait(timeout=1)
    except subprocess.TimeoutExpired:
        os.killpg(worker.process.pid, signal.SIGKILL)
        worker.process.wait()


def _watch_worker(run_id: str, worker: WorkflowWorker) -> None:
    try:
        output = worker.process.stdout
        if output is not None:
            try:
                forwarding = True
                for raw_line in output:
                    line = raw_line.rstrip("\r\n")
                    if not line:
                        continue
                    worker.output_tail.append(line)
                    if forwarding:
                        try:
                            sys.stdout.write(line + "\n")
                            sys.stdout.flush()
                        except OSError as exc:
                            forwarding = False
                            logger.error(
                                "Could not forward workflow worker output for run %s: %s",
                                run_id,
                                exc,
                            )
            finally:
                output.close()
        worker.process.wait()
        worker.return_code = worker.process.returncode
        if worker.job_handle:
            _close_windows_job(worker.job_handle)
            worker.job_handle = None
        worker.on_finish(worker)
    except Exception as exc:
        worker.error = str(exc)
        logger.exception("Could not finalize workflow worker for run %s", run_id)
    finally:
        with _WORKERS_LOCK:
            if _WORKERS.get(run_id) is worker:
                del _WORKERS[run_id]
        worker.done.set()


def start_worker(
    run_id: str,
    request: dict[str, Any],
    on_finish: Callable[[WorkflowWorker], None],
    *,
    can_start: Callable[[], bool],
    environment: dict[str, str] | None = None,
) -> WorkflowWorker | None:
    with _WORKERS_LOCK:
        existing = _WORKERS.get(run_id)
        if existing and not existing.done.is_set():
            raise RuntimeError(f"Workflow run {run_id} already has an active worker.")
        if not can_start():
            return None

        backend_root = Path(__file__).resolve().parents[2]
        creation_flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        process = subprocess.Popen(
            [sys.executable, "-u", "-m", "app.runs.worker"],
            cwd=str(backend_root),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            env={**os.environ, **(environment or {})},
            creationflags=creation_flags,
            start_new_session=os.name != "nt",
        )
        try:
            job_handle = _create_windows_job(process.pid) if os.name == "nt" else None
            process.stdin.write(json.dumps(request))
            process.stdin.close()
        except Exception:
            if os.name == "nt" and "job_handle" in locals():
                _close_windows_job(job_handle)
            if process.poll() is None:
                process.kill()
            process.wait()
            raise

        worker = WorkflowWorker(
            process=process,
            on_finish=on_finish,
            job_handle=job_handle,
        )
        _WORKERS[run_id] = worker
        threading.Thread(
            target=_watch_worker,
            args=(run_id, worker),
            daemon=True,
        ).start()
        return worker


def get_worker(run_id: str) -> WorkflowWorker | None:
    with _WORKERS_LOCK:
        return _WORKERS.get(run_id)


def cancel_worker(run_id: str) -> WorkflowWorker | None:
    with _WORKERS_LOCK:
        worker = _WORKERS.get(run_id)
        if worker is None:
            return None
        if worker.process.poll() is None:
            worker.cancel_requested = True
            _terminate_process_tree(worker)
        return worker
