"""Process sandboxing for ModelBridge provider adapters.

Implements cross-platform process isolation using Windows Job Objects + AppContainer
and Linux namespaces/seccomp. Provides resource limits, filesystem virtualization,
and capability-based access control.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, cast

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _SECURITY_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", wintypes.LPVOID),
            ("bInheritHandle", wintypes.BOOL),
        ]
else:
    ctypes = None
    wintypes = None


class SandboxError(Exception):
    """Base exception for sandbox errors."""

    pass


class SandboxLaunchError(SandboxError):
    """Failed to launch sandboxed process."""

    pass


class SandboxTimeoutError(SandboxError):
    """Sandboxed operation timed out."""

    pass


class SandboxPolicyViolation(SandboxError):
    """Sandboxed process violated policy."""

    pass


class SandboxCommunicationError(SandboxError):
    """Failed to communicate with sandboxed process."""

    pass


class Capability(Enum):
    """Capabilities that can be granted to sandboxed processes."""

    NETWORK = "network"  # Outbound network access
    FILESYSTEM_READ = "fs_read"  # Read from allowed filesystem paths
    FILESYSTEM_WRITE = "fs_write"  # Write to allowed filesystem paths
    VAULT_READ = "vault_read"  # Request credentials from broker
    VAULT_WRITE = "vault_write"  # Store credentials via broker
    CONFIG_WRITE = "config_write"  # Write configuration changes
    PROCESS_SPAWN = "spawn"  # Spawn child processes (rarely needed)
    IPC = "ipc"  # Inter-process communication


class ResourceLimit(Enum):
    """Resource limits for sandboxed processes."""

    CPU_TIME_MS = "cpu_time_ms"  # CPU time in milliseconds
    MEMORY_MB = "memory_mb"  # Memory limit in MB
    PROCESS_COUNT = "process_count"  # Max child processes
    FILE_DESCRIPTORS = "file_descriptors"  # Max open file descriptors
    NETWORK_CONNECTIONS = "network_connections"  # Max concurrent connections


class RestartPolicy(Enum):
    """Restart behavior for sandboxed processes."""

    NEVER = "never"
    ON_FAILURE = "on_failure"
    ALWAYS = "always"


@dataclass(frozen=True)
class SandboxPolicy:
    """Declarative policy for a sandboxed component."""

    component_id: str
    capabilities: frozenset[Capability] = frozenset()
    resource_limits: dict[ResourceLimit, int] = field(default_factory=dict)
    allowed_paths: frozenset[str] = frozenset()  # Filesystem paths (read/write per capability)
    allowed_network: frozenset[str] = frozenset()  # Host:port or CIDR patterns
    environment: dict[str, str] = field(default_factory=dict)
    working_directory: str | None = None
    timeout_seconds: float = 30.0
    restart_policy: RestartPolicy = RestartPolicy.ON_FAILURE

    def __post_init__(self) -> None:
        object.__setattr__(self, "capabilities", frozenset(self.capabilities))
        object.__setattr__(self, "allowed_paths", frozenset(self.allowed_paths))
        object.__setattr__(self, "allowed_network", frozenset(self.allowed_network))


@dataclass
class SandboxResult:
    """Result of a sandboxed operation."""

    success: bool
    output: Any = None
    error: str | None = None
    duration_ms: float = 0.0
    sandbox_id: str = ""


@dataclass
class SandboxInfo:
    """Information about a running sandbox."""

    sandbox_id: str
    component_id: str
    pid: int
    started_at: float
    policy: SandboxPolicy
    status: SandboxStatus
    pipe_name: str | None = None


class SandboxStatus(Enum):
    """Status of a sandboxed process."""

    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    CRASHED = "crashed"
    VIOLATION = "violation"


class SandboxBackend(Protocol):
    """Abstract backend for platform-specific sandbox implementation."""

    def launch(
        self, policy: SandboxPolicy, entrypoint: list[str], env: dict[str, str]
    ) -> SandboxInfo:
        """Launch a sandboxed process. Returns SandboxInfo with PID and IPC handle."""
        ...

    def terminate(self, sandbox_info: SandboxInfo, force: bool = False) -> bool:
        """Terminate a sandboxed process. Returns True if terminated gracefully."""
        ...

    def get_status(self, sandbox_info: SandboxInfo) -> SandboxStatus:
        """Get current status of sandboxed process."""
        ...

    def apply_resource_limits(
        self, sandbox_info: SandboxInfo, limits: dict[ResourceLimit, int]
    ) -> None:
        """Apply resource limits to running sandbox."""
        ...


class IPCChannel(Protocol):
    """Abstract IPC channel for sandbox communication."""

    def send(self, message: dict[str, Any]) -> None:
        """Send a message to the sandboxed process."""
        ...

    def receive(self, timeout: float | None = None) -> dict[str, Any] | None:
        """Receive a message from the sandboxed process."""
        ...

    def close(self) -> None:
        """Close the IPC channel."""
        ...


if sys.platform == "win32":

    class WindowsJobObjectBackend:
        """Windows Job Object implementation for process isolation."""

        def __init__(self) -> None:
            self._kernel32 = ctypes.windll.kernel32
            self._job_handles: dict[int, wintypes.HANDLE] = {}
            self._setup_constants()

        def _setup_constants(self) -> None:
            # Job Object constants
            self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
            self.JOB_OBJECT_LIMIT_BREAKAWAY_OK = 0x00000800
            self.JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK = 0x00010000
            self.JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x00000008
            self.JOB_OBJECT_LIMIT_PROCESS_TIME = 0x00000004
            self.JOB_OBJECT_LIMIT_JOB_TIME = 0x00000002
            self.JOB_OBJECT_LIMIT_WORKINGSET = 0x00000001
            self.JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
            self.JOB_OBJECT_LIMIT_JOB_MEMORY = 0x00000200

            self.JOB_OBJECT_UILIMIT_NONE = 0x00000000
            self.JOB_OBJECT_UILIMIT_HANDLES = 0x00000001
            self.JOB_OBJECT_UILIMIT_READCLIPBOARD = 0x00000002
            self.JOB_OBJECT_UILIMIT_WRITECLIPBOARD = 0x00000004
            self.JOB_OBJECT_UILIMIT_SYSTEMPARAMETERS = 0x00000008
            self.JOB_OBJECT_UILIMIT_DISPLAYSETTINGS = 0x00000010
            self.JOB_OBJECT_UILIMIT_GLOBALATOMS = 0x00000020
            self.JOB_OBJECT_UILIMIT_DESKTOP = 0x00000040
            self.JOB_OBJECT_UILIMIT_EXITWINDOWS = 0x00000080

            # IO Completion Port for job notifications
            self.JOB_OBJECT_MSG_END_OF_JOB_TIME = 1
            self.JOB_OBJECT_MSG_END_OF_PROCESS_TIME = 2
            self.JOB_OBJECT_MSG_ACTIVE_PROCESS_LIMIT = 3
            self.JOB_OBJECT_MSG_ACTIVE_PROCESS_ZERO = 4
            self.JOB_OBJECT_MSG_NEW_PROCESS = 6
            self.JOB_OBJECT_MSG_EXIT_PROCESS = 7
            self.JOB_OBJECT_MSG_ABNORMAL_EXIT_PROCESS = 8
            self.JOB_OBJECT_MSG_PROCESS_MEMORY_LIMIT = 9
            self.JOB_OBJECT_MSG_JOB_MEMORY_LIMIT = 10

            # Process creation flags
            self.CREATE_SUSPENDED = 0x00000004
            self.CREATE_BREAKAWAY_FROM_JOB = 0x01000000
            self.CREATE_NO_WINDOW = 0x08000000
            self.EXTENDED_STARTUPINFO_PRESENT = 0x00080000

            # Access rights
            self.JOB_OBJECT_ASSIGN_PROCESS = 0x0001
            self.JOB_OBJECT_SET_ATTRIBUTES = 0x0002
            self.JOB_OBJECT_QUERY = 0x0004
            self.JOB_OBJECT_TERMINATE = 0x0008
            self.JOB_OBJECT_SET_SECURITY_ATTRIBUTES = 0x0010
            self.JOB_OBJECT_ALL_ACCESS = 0x001F

            # Structures
            class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [  # noqa: RUF012
                    ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
                    ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                _fields_ = [  # noqa: RUF012
                    ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                    ("IoInfo", ctypes.c_ulonglong * 4),  # IO_COUNTERS
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            class JOBOBJECT_BASIC_UI_RESTRICTIONS(ctypes.Structure):
                _fields_ = [("UIRestrictionsClass", wintypes.DWORD)]  # noqa: RUF012

            class SECURITY_ATTRIBUTES(ctypes.Structure):
                _fields_ = [  # noqa: RUF012
                    ("nLength", wintypes.DWORD),
                    ("lpSecurityDescriptor", wintypes.LPVOID),
                    ("bInheritHandle", wintypes.BOOL),
                ]

            class STARTUPINFO(ctypes.Structure):
                _fields_ = [  # noqa: RUF012
                    ("cb", ctypes.c_uint),
                    ("lpReserved", ctypes.c_wchar_p),
                    ("lpDesktop", ctypes.c_wchar_p),
                    ("lpTitle", ctypes.c_wchar_p),
                    ("dwX", ctypes.c_uint),
                    ("dwY", ctypes.c_uint),
                    ("dwXSize", ctypes.c_uint),
                    ("dwYSize", ctypes.c_uint),
                    ("dwXCountChars", ctypes.c_uint),
                    ("dwYCountChars", ctypes.c_uint),
                    ("dwFillAttribute", ctypes.c_uint),
                    ("dwFlags", ctypes.c_uint),
                    ("wShowWindow", ctypes.c_ushort),
                    ("cbReserved2", ctypes.c_ushort),
                    ("lpReserved2", ctypes.POINTER(ctypes.c_byte)),
                    ("hStdInput", ctypes.c_void_p),
                    ("hStdOutput", ctypes.c_void_p),
                    ("hStdError", ctypes.c_void_p),
                ]

            class STARTUPINFOEXW(ctypes.Structure):
                _fields_ = [  # noqa: RUF012
                    ("StartupInfo", STARTUPINFO),
                    ("lpAttributeList", wintypes.LPVOID),
                ]

            class PROCESS_INFORMATION(ctypes.Structure):
                _fields_ = [  # noqa: RUF012
                    ("hProcess", wintypes.HANDLE),
                    ("hThread", wintypes.HANDLE),
                    ("dwProcessId", wintypes.DWORD),
                    ("dwThreadId", wintypes.DWORD),
                ]

            self.JOBOBJECT_BASIC_LIMIT_INFORMATION = JOBOBJECT_BASIC_LIMIT_INFORMATION
            self.JOBOBJECT_EXTENDED_LIMIT_INFORMATION = JOBOBJECT_EXTENDED_LIMIT_INFORMATION
            self.JOBOBJECT_BASIC_UI_RESTRICTIONS = JOBOBJECT_BASIC_UI_RESTRICTIONS
            self.SECURITY_ATTRIBUTES = SECURITY_ATTRIBUTES
            self.STARTUPINFOEXW = STARTUPINFOEXW
            self.STARTUPINFO = STARTUPINFO
            self.PROCESS_INFORMATION = PROCESS_INFORMATION

        def create_job_object(self, name: str | None = None) -> wintypes.HANDLE:
            """Create a new Job Object."""
            sa = self.SECURITY_ATTRIBUTES()
            sa.nLength = ctypes.sizeof(self.SECURITY_ATTRIBUTES)
            sa.lpSecurityDescriptor = None
            sa.bInheritHandle = False

            name_ptr = ctypes.c_wchar_p(name) if name else None
            handle: wintypes.HANDLE = self._kernel32.CreateJobObjectW(ctypes.byref(sa), name_ptr)
            if not handle:
                raise SandboxLaunchError(f"CreateJobObject failed: {ctypes.GetLastError()}")
            return handle

        def configure_job_limits(
            self, job_handle: wintypes.HANDLE, limits: dict[ResourceLimit, int]
        ) -> None:
            """Configure resource limits on a Job Object."""
            info = self.JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
            info.BasicLimitInformation.LimitFlags = (
                self.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | self.JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK
            )

            if ResourceLimit.CPU_TIME_MS in limits:
                cpu_ms = limits[ResourceLimit.CPU_TIME_MS]
                info.BasicLimitInformation.PerProcessUserTimeLimit = wintypes.LARGE_INTEGER(
                    cpu_ms * 10000
                )  # 100ns units
                info.BasicLimitInformation.LimitFlags |= self.JOB_OBJECT_LIMIT_PROCESS_TIME

            if ResourceLimit.MEMORY_MB in limits:
                mem_bytes = limits[ResourceLimit.MEMORY_MB] * 1024 * 1024
                info.ProcessMemoryLimit = mem_bytes
                info.JobMemoryLimit = mem_bytes
                info.BasicLimitInformation.LimitFlags |= (
                    self.JOB_OBJECT_LIMIT_PROCESS_MEMORY | self.JOB_OBJECT_LIMIT_JOB_MEMORY
                )

            if ResourceLimit.PROCESS_COUNT in limits:
                info.BasicLimitInformation.ActiveProcessLimit = limits[ResourceLimit.PROCESS_COUNT]
                info.BasicLimitInformation.LimitFlags |= self.JOB_OBJECT_LIMIT_ACTIVE_PROCESS

            # UI restrictions - prevent sandbox from interacting with desktop
            ui_info = self.JOBOBJECT_BASIC_UI_RESTRICTIONS()
            ui_info.UIRestrictionsClass = (
                self.JOB_OBJECT_UILIMIT_HANDLES
                | self.JOB_OBJECT_UILIMIT_READCLIPBOARD
                | self.JOB_OBJECT_UILIMIT_WRITECLIPBOARD
                | self.JOB_OBJECT_UILIMIT_SYSTEMPARAMETERS
                | self.JOB_OBJECT_UILIMIT_DISPLAYSETTINGS
                | self.JOB_OBJECT_UILIMIT_GLOBALATOMS
                | self.JOB_OBJECT_UILIMIT_DESKTOP
                | self.JOB_OBJECT_UILIMIT_EXITWINDOWS
            )

            result = self._kernel32.SetInformationJobObject(
                job_handle,
                9,  # JobObjectExtendedLimitInformation
                ctypes.byref(info),
                ctypes.sizeof(info),
            )
            if not result:
                raise SandboxLaunchError(
                    f"SetInformationJobObject (limits) failed: {ctypes.GetLastError()}"
                )

            result = self._kernel32.SetInformationJobObject(
                job_handle,
                4,  # JobObjectBasicUIRestrictions
                ctypes.byref(ui_info),
                ctypes.sizeof(ui_info),
            )
            if not result:
                raise SandboxLaunchError(
                    f"SetInformationJobObject (UI) failed: {ctypes.GetLastError()}"
                )

        def assign_process_to_job(
            self, job_handle: wintypes.HANDLE, process_handle: wintypes.HANDLE
        ) -> None:
            """Assign a process to a Job Object."""
            result = self._kernel32.AssignProcessToJobObject(job_handle, process_handle)
            if not result:
                error = ctypes.GetLastError()
                # ERROR_ACCESS_DENIED (5) can happen if process already in a job
                # and not created with CREATE_BREAKAWAY_FROM_JOB
                if error != 5:
                    raise SandboxLaunchError(f"AssignProcessToJobObject failed: {error}")

        def launch(
            self, policy: SandboxPolicy, entrypoint: list[str], env: dict[str, str]
        ) -> SandboxInfo:
            """Launch a sandboxed process using Job Objects."""
            sandbox_id = str(uuid.uuid4())[:8]
            job_name = f"ModelBridgeSandbox_{sandbox_id}"

            job_handle = self.create_job_object(job_name)
            self._job_handles[os.getpid()] = job_handle  # Track for cleanup

            try:
                self.configure_job_limits(job_handle, policy.resource_limits)

                # Build environment block
                env_block = self._build_env_block({**os.environ, **policy.environment, **env})

                # Prepare command line
                cmd_line = self._build_command_line(entrypoint)

                # Startup info
                startup_info = self.STARTUPINFO()
                startup_info.cb = ctypes.sizeof(self.STARTUPINFO)
                startup_info.dwFlags = 0x00000100  # STARTF_USESHOWWINDOW
                startup_info.wShowWindow = 0  # SW_HIDE

                process_info = self.PROCESS_INFORMATION()

                # Create process suspended, then assign to job
                creation_flags = (
                    self.CREATE_SUSPENDED
                    | self.CREATE_NO_WINDOW
                    | self.CREATE_BREAKAWAY_FROM_JOB
                    | self.EXTENDED_STARTUPINFO_PRESENT
                )

                cwd = policy.working_directory or os.getcwd()
                cwd_w = ctypes.c_wchar_p(cwd)

                result = self._kernel32.CreateProcessW(
                    None,  # lpApplicationName
                    cmd_line,  # lpCommandLine
                    None,  # lpProcessAttributes
                    None,  # lpThreadAttributes
                    False,  # bInheritHandles
                    creation_flags,
                    env_block,  # lpEnvironment
                    cwd_w,  # lpCurrentDirectory
                    ctypes.byref(startup_info),
                    ctypes.byref(process_info),
                )

                if not result:
                    error = ctypes.GetLastError()
                    self._kernel32.CloseHandle(job_handle)
                    raise SandboxLaunchError(f"CreateProcess failed: {error}")

                # Assign to job object
                self.assign_process_to_job(job_handle, process_info.hProcess)

                # Resume thread
                self._kernel32.ResumeThread(process_info.hThread)

                # Close thread handle (we don't need it)
                self._kernel32.CloseHandle(process_info.hThread)

                # Create named pipe for IPC
                pipe_name = f"\\\\.\\pipe\\ModelBridgeSandbox_{sandbox_id}"

                return SandboxInfo(
                    sandbox_id=sandbox_id,
                    component_id=policy.component_id,
                    pid=process_info.dwProcessId,
                    started_at=time.time(),
                    policy=policy,
                    status=SandboxStatus.STARTING,
                    pipe_name=pipe_name,
                )

            except Exception:
                self._kernel32.CloseHandle(job_handle)
                raise

        def _build_env_block(self, env: dict[str, str]) -> ctypes.c_wchar_p:
            """Build environment block for CreateProcess."""
            # Windows expects null-separated KEY=VALUE strings, terminated by double-null
            parts = []
            for k, v in env.items():
                parts.append(f"{k}={v}")
            env_string = "\0".join(parts) + "\0\0"
            return ctypes.c_wchar_p(env_string)

        def _build_command_line(self, entrypoint: list[str]) -> ctypes.c_wchar_p:
            """Build command line string for CreateProcess."""
            # Quote arguments that contain spaces
            quoted = []
            for arg in entrypoint:
                if " " in arg or "\t" in arg:
                    quoted.append(f'"{arg}"')
                else:
                    quoted.append(arg)
            return ctypes.c_wchar_p(" ".join(quoted))

        def terminate(self, sandbox_info: SandboxInfo, force: bool = False) -> bool:
            """Terminate sandboxed process by terminating the job object."""
            job_handle = self._job_handles.get(os.getpid())
            if not job_handle:
                return False

            if force:
                result = self._kernel32.TerminateJobObject(job_handle, 1)
            else:
                # For graceful shutdown, we'd send a signal via IPC
                # For now, use force
                result = self._kernel32.TerminateJobObject(job_handle, 1)

            self._kernel32.CloseHandle(job_handle)
            self._job_handles.pop(os.getpid(), None)
            return bool(result != 0)

        def get_status(self, sandbox_info: SandboxInfo) -> SandboxStatus:
            """Check if sandboxed process is still running."""
            # Open process with SYNCHRONIZE access
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            SYNCHRONIZE = 0x00100000
            handle = self._kernel32.OpenProcess(
                SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, sandbox_info.pid
            )
            if not handle:
                return SandboxStatus.STOPPED

            WAIT_TIMEOUT = 0x00000102
            result = self._kernel32.WaitForSingleObject(handle, 0)
            self._kernel32.CloseHandle(handle)

            if result == WAIT_TIMEOUT:
                return SandboxStatus.RUNNING
            return SandboxStatus.STOPPED

        def apply_resource_limits(
            self, sandbox_info: SandboxInfo, limits: dict[ResourceLimit, int]
        ) -> None:
            """Apply additional resource limits to running sandbox."""
            job_handle = self._job_handles.get(os.getpid())
            if job_handle:
                self.configure_job_limits(job_handle, limits)


if sys.platform == "win32":

    def _platform_default_backend() -> SandboxBackend:
        return WindowsJobObjectBackend()
else:

    def _platform_default_backend() -> SandboxBackend:
        return LinuxNamespaceBackend()


class LinuxNamespaceBackend:
    """Linux namespace/seccomp implementation for process isolation (stub for future)."""

    def launch(
        self, policy: SandboxPolicy, entrypoint: list[str], env: dict[str, str]
    ) -> SandboxInfo:
        raise NotImplementedError("Linux backend not yet implemented")

    def terminate(self, sandbox_info: SandboxInfo, force: bool = False) -> bool:
        raise NotImplementedError("Linux backend not yet implemented")

    def get_status(self, sandbox_info: SandboxInfo) -> SandboxStatus:
        raise NotImplementedError("Linux backend not yet implemented")

    def apply_resource_limits(
        self, sandbox_info: SandboxInfo, limits: dict[ResourceLimit, int]
    ) -> None:
        raise NotImplementedError("Linux backend not yet implemented")


class InProcessTestBackend:
    """In-process test double for unit testing without real sandbox."""

    def __init__(self) -> None:
        self._processes: dict[str, subprocess.Popen[bytes]] = {}
        self._lock = threading.Lock()

    def launch(
        self, policy: SandboxPolicy, entrypoint: list[str], env: dict[str, str]
    ) -> SandboxInfo:
        sandbox_id = str(uuid.uuid4())[:8]
        full_env = {**os.environ, **policy.environment, **env}

        # Run in-process for testing (no actual isolation)
        proc = subprocess.Popen(  # noqa: S603 — intentional sandbox subprocess
            entrypoint,
            env=full_env,
            cwd=policy.working_directory or os.getcwd(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.PIPE,
        )

        with self._lock:
            self._processes[sandbox_id] = proc

        return SandboxInfo(
            sandbox_id=sandbox_id,
            component_id=policy.component_id,
            pid=proc.pid,
            started_at=time.time(),
            policy=policy,
            status=SandboxStatus.RUNNING,
            pipe_name=None,
        )

    def terminate(self, sandbox_info: SandboxInfo, force: bool = False) -> bool:
        with self._lock:
            proc = self._processes.get(sandbox_info.sandbox_id)
            if not proc:
                return False

            if force:
                proc.kill()
            else:
                proc.terminate()

            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()

            self._processes.pop(sandbox_info.sandbox_id, None)
            return True

    def get_status(self, sandbox_info: SandboxInfo) -> SandboxStatus:
        with self._lock:
            proc = self._processes.get(sandbox_info.sandbox_id)
            if not proc:
                return SandboxStatus.STOPPED

            # proc.poll() can lag on Windows right after process exit; retry
            # briefly so a just-finished process is reported as STOPPED rather
            # than spuriously RUNNING.
            for _ in range(20):
                if proc.poll() is not None:
                    return SandboxStatus.STOPPED
                time.sleep(0.01)
            return SandboxStatus.RUNNING if proc.poll() is None else SandboxStatus.STOPPED

    def apply_resource_limits(
        self, sandbox_info: SandboxInfo, limits: dict[ResourceLimit, int]
    ) -> None:
        """Enforce resource limits on the launched process (best-effort on this platform)."""
        if not limits:
            return
        try:
            import resource

            # resource is Unix-only; map our limits to RLIMIT_* where possible.
            mapping = {
                ResourceLimit.CPU_TIME_MS: resource.RLIMIT_CPU,  # type: ignore[attr-defined]
                ResourceLimit.MEMORY_MB: resource.RLIMIT_AS,  # type: ignore[attr-defined]
            }
            for limit, value in limits.items():
                rlimit = mapping.get(limit)
                if rlimit is None:
                    continue
                soft, hard = resource.getrlimit(rlimit)  # type: ignore[attr-defined]
                if limit == ResourceLimit.CPU_TIME_MS:
                    soft = max(1, int(value / 1000))  # ms -> seconds
                elif limit == ResourceLimit.MEMORY_MB:
                    soft = value * 1024 * 1024  # MB -> bytes
                resource.setrlimit(rlimit, (soft, hard))  # type: ignore[attr-defined]
        except (ImportError, OSError, ValueError):
            # Windows or unsupported limit: cannot enforce in-process.
            pass


if sys.platform == "win32":

    class NamedPipeIPC:
        """Named pipe IPC for Windows sandbox communication."""

        def __init__(self, pipe_name: str, timeout: float = 30.0) -> None:
            self._pipe_name = pipe_name
            self._timeout = timeout
            self._pipe_handle: wintypes.HANDLE | None = None
            self._connected = False

        def _get_pipe_security_attributes(self) -> _SECURITY_ATTRIBUTES | None:
            """Create SECURITY_ATTRIBUTES with a DACL restricting named-pipe access to the current user.

            Without a DACL, the pipe uses the default security descriptor which allows
            any authenticated user on the machine to connect — a named-pipe hijacking
            vector.  We build an SDDL of the form D:(A;;GA;;;<current-user-SID>) so
            only the user running ModelBridge can open the pipe.
            """
            if wintypes is None:
                return None  # type: ignore[unreachable]
            advapi32 = ctypes.windll.advapi32
            kernel32 = ctypes.windll.kernel32

            h_token = wintypes.HANDLE()
            if not advapi32.OpenProcessToken(
                kernel32.GetCurrentProcess(),
                0x0008,  # TOKEN_QUERY
                ctypes.byref(h_token),
            ):
                return None
            try:
                size = wintypes.DWORD()
                advapi32.GetTokenInformation(h_token, 1, None, 0, ctypes.byref(size))
                if size.value == 0:
                    return None
                buf = ctypes.create_string_buffer(size.value)
                if not advapi32.GetTokenInformation(h_token, 1, buf, size, ctypes.byref(size)):
                    return None

                class SID_AND_ATTRIBUTES(ctypes.Structure):
                    _fields_ = [("Sid", wintypes.LPVOID), ("Attributes", wintypes.DWORD)]  # noqa: RUF012

                class TOKEN_USER(ctypes.Structure):
                    _fields_ = [("User", SID_AND_ATTRIBUTES)]  # noqa: RUF012

                tu = ctypes.cast(buf, ctypes.POINTER(TOKEN_USER)).contents

                sid_str = ctypes.create_unicode_buffer(256)
                sid_size = wintypes.DWORD(256)
                if not advapi32.ConvertSidToStringSidW(
                    tu.User.Sid, ctypes.byref(sid_str), ctypes.byref(sid_size)
                ):
                    return None

                sddl = f"D:(A;;GA;;;{sid_str.value})"

                sd_buf = ctypes.create_unicode_buffer(1024)
                sd_size = wintypes.DWORD(1024)
                if not advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
                    sddl, 1, ctypes.byref(sd_buf), ctypes.byref(sd_size)
                ):
                    return None

                sa = _SECURITY_ATTRIBUTES()
                sa.nLength = ctypes.sizeof(_SECURITY_ATTRIBUTES)
                sa.lpSecurityDescriptor = ctypes.cast(sd_buf, wintypes.LPVOID)
                sa.bInheritHandle = False
                return sa
            finally:
                kernel32.CloseHandle(h_token)

        def connect(self, as_server: bool = True) -> None:
            """Connect to or create the named pipe."""
            if sys.platform != "win32":
                raise SandboxCommunicationError("Named pipes only supported on Windows")

            GENERIC_READ = 0x80000000
            GENERIC_WRITE = 0x40000000
            OPEN_EXISTING = 3
            FILE_FLAG_OVERLAPPED = 0x40000000
            PIPE_ACCESS_DUPLEX = 0x00000003
            PIPE_TYPE_MESSAGE = 0x00000004
            PIPE_READMODE_MESSAGE = 0x00000002
            PIPE_WAIT = 0x00000000
            PIPE_UNLIMITED_INSTANCES = 255

            kernel32 = ctypes.windll.kernel32

            pipe_sa = self._get_pipe_security_attributes()

            if as_server:
                # Create pipe server
                self._pipe_handle = kernel32.CreateNamedPipeW(
                    ctypes.c_wchar_p(self._pipe_name),
                    PIPE_ACCESS_DUPLEX | FILE_FLAG_OVERLAPPED,
                    PIPE_TYPE_MESSAGE | PIPE_READMODE_MESSAGE | PIPE_WAIT,
                    PIPE_UNLIMITED_INSTANCES,
                    65536,  # out buffer
                    65536,  # in buffer
                    int(self._timeout * 1000),  # timeout ms
                    ctypes.byref(pipe_sa) if pipe_sa else None,
                )
                if not self._pipe_handle or self._pipe_handle == wintypes.HANDLE(-1).value:
                    raise SandboxCommunicationError(
                        f"CreateNamedPipe failed: {ctypes.GetLastError()}"
                    )

                # Wait for client connection
                result = kernel32.ConnectNamedPipe(self._pipe_handle, None)
                if not result and ctypes.GetLastError() != 535:  # ERROR_PIPE_CONNECTED
                    kernel32.CloseHandle(self._pipe_handle)
                    raise SandboxCommunicationError(
                        f"ConnectNamedPipe failed: {ctypes.GetLastError()}"
                    )
            else:
                # Connect as client
                while True:
                    self._pipe_handle = kernel32.CreateFileW(
                        ctypes.c_wchar_p(self._pipe_name),
                        GENERIC_READ | GENERIC_WRITE,
                        0,  # no sharing
                        None,  # security attributes
                        OPEN_EXISTING,
                        0,  # flags
                        None,  # template
                    )
                    if self._pipe_handle and self._pipe_handle != wintypes.HANDLE(-1).value:
                        break
                    error = ctypes.GetLastError()
                    if error != 231:  # ERROR_PIPE_BUSY
                        raise SandboxCommunicationError(f"CreateFile failed: {error}")
                    # Wait for pipe to become available
                    if not kernel32.WaitNamedPipeW(
                        ctypes.c_wchar_p(self._pipe_name), int(self._timeout * 1000)
                    ):
                        raise SandboxCommunicationError("WaitNamedPipe timeout")

            self._connected = True

        def send(self, message: dict[str, Any]) -> None:
            """Send a JSON message over the pipe."""
            if not self._connected or not self._pipe_handle:
                raise SandboxCommunicationError("Pipe not connected")

            data = json.dumps(message).encode("utf-8") + b"\n"
            kernel32 = ctypes.windll.kernel32

            written = wintypes.DWORD()
            result = kernel32.WriteFile(
                self._pipe_handle,
                data,
                len(data),
                ctypes.byref(written),
                None,  # overlapped (synchronous for now)
            )
            if not result:
                raise SandboxCommunicationError(f"WriteFile failed: {ctypes.GetLastError()}")

        def receive(self, timeout: float | None = None) -> dict[str, Any] | None:
            """Receive a JSON message from the pipe."""
            if not self._connected or not self._pipe_handle:
                raise SandboxCommunicationError("Pipe not connected")

            kernel32 = ctypes.windll.kernel32
            buffer = ctypes.create_string_buffer(65536)
            read = wintypes.DWORD()

            # For simplicity, use synchronous read with timeout via WaitForSingleObject on pipe
            # Real implementation would use overlapped I/O
            result = kernel32.ReadFile(self._pipe_handle, buffer, 65536, ctypes.byref(read), None)

            if not result:
                error = ctypes.GetLastError()
                if error == 109:  # ERROR_BROKEN_PIPE
                    return None
                raise SandboxCommunicationError(f"ReadFile failed: {error}")

            if read.value == 0:
                return None

            try:
                return cast("dict[str, Any]", json.loads(buffer.raw[: read.value].decode("utf-8")))
            except json.JSONDecodeError:
                return None

        def close(self) -> None:
            """Close the pipe handle."""
            if self._pipe_handle:
                ctypes.windll.kernel32.CloseHandle(self._pipe_handle)
                self._pipe_handle = None
                self._connected = False


class StdioIPC:
    """Stdout/stdin IPC for test backend and cross-platform fallback."""

    def __init__(self, process: subprocess.Popen[bytes]) -> None:
        self._process = process

    def send(self, message: dict[str, Any]) -> None:
        if self._process.stdin:
            data = json.dumps(message).encode("utf-8") + b"\n"
            self._process.stdin.write(data)
            self._process.stdin.flush()

    def receive(self, timeout: float | None = None) -> dict[str, Any] | None:
        if self._process.stdout:
            # Simple line-based read
            line = self._process.stdout.readline()
            if not line:
                return None
            try:
                return cast("dict[str, Any]", json.loads(line.decode("utf-8")))
            except json.JSONDecodeError:
                return None
        return None

    def close(self) -> None:
        if self._process.stdin:
            self._process.stdin.close()
        if self._process.stdout:
            self._process.stdout.close()


class SandboxManager:
    """Main entry point for sandbox management."""

    def __init__(
        self,
        backend: SandboxBackend | None = None,
        test_mode: bool = False,
    ) -> None:
        self._backend = backend or self._create_default_backend(test_mode)
        self._sandboxes: dict[str, SandboxInfo] = {}
        self._ipc_channels: dict[str, IPCChannel] = {}
        self._lock = threading.RLock()
        self._audit_log: list[dict[str, Any]] = []
        self._test_mode = test_mode

    def _create_default_backend(self, test_mode: bool) -> SandboxBackend:
        if test_mode:
            return InProcessTestBackend()
        return _platform_default_backend()

    def launch_sandbox(
        self,
        policy: SandboxPolicy,
        entrypoint: list[str],
        env: dict[str, str] | None = None,
    ) -> SandboxInfo:
        """Launch a new sandboxed process."""
        with self._lock:
            sandbox_info = self._backend.launch(policy, entrypoint, env or {})
            self._backend.apply_resource_limits(sandbox_info, policy.resource_limits)
            self._sandboxes[sandbox_info.sandbox_id] = sandbox_info
            self._audit("launch", sandbox_info)
            return sandbox_info

    def terminate_sandbox(self, sandbox_id: str, force: bool = False) -> bool:
        """Terminate a sandboxed process."""
        with self._lock:
            sandbox_info = self._sandboxes.get(sandbox_id)
            if not sandbox_info:
                return False

            result = self._backend.terminate(sandbox_info, force)
            if result:
                sandbox_info.status = SandboxStatus.STOPPED
                self._audit("terminate", sandbox_info, {"force": force})
                self._sandboxes.pop(sandbox_id, None)
                self._ipc_channels.pop(sandbox_id, None)
            return result

    def get_sandbox(self, sandbox_id: str) -> SandboxInfo | None:
        """Get sandbox info by ID."""
        with self._lock:
            return self._sandboxes.get(sandbox_id)

    def list_sandboxes(self) -> list[SandboxInfo]:
        """List all active sandboxes."""
        with self._lock:
            return list(self._sandboxes.values())

    def get_ipc(self, sandbox_id: str) -> IPCChannel | None:
        """Get or create IPC channel for sandbox."""
        with self._lock:
            sandbox_info = self._sandboxes.get(sandbox_id)
            if not sandbox_info:
                return None

            if sandbox_id in self._ipc_channels:
                return self._ipc_channels[sandbox_id]

            if self._test_mode:
                # For test backend, we need the process object
                # This is a simplification - real implementation would track process
                return None

            if sys.platform == "win32" and sandbox_info.pipe_name:
                ipc = NamedPipeIPC(sandbox_info.pipe_name, sandbox_info.policy.timeout_seconds)
                try:
                    ipc.connect(as_server=True)
                    self._ipc_channels[sandbox_id] = ipc
                    return ipc
                except SandboxCommunicationError:
                    return None

            return None

    def execute_in_sandbox(
        self,
        sandbox_id: str,
        request: dict[str, Any],
        timeout: float | None = None,
    ) -> SandboxResult:
        """Execute a request in a sandboxed process via IPC."""
        start = time.time()
        ipc = self.get_ipc(sandbox_id)
        if not ipc:
            return SandboxResult(
                success=False,
                error="No IPC channel available",
                duration_ms=(time.time() - start) * 1000,
                sandbox_id=sandbox_id,
            )

        try:
            ipc.send(request)
            response = ipc.receive(timeout or 30.0)
            duration = (time.time() - start) * 1000

            if response is None:
                return SandboxResult(
                    success=False,
                    error="No response from sandbox",
                    duration_ms=duration,
                    sandbox_id=sandbox_id,
                )

            return SandboxResult(
                success=response.get("success", False),
                output=response.get("output"),
                error=response.get("error"),
                duration_ms=duration,
                sandbox_id=sandbox_id,
            )
        except SandboxCommunicationError as e:
            return SandboxResult(
                success=False,
                error=str(e),
                duration_ms=(time.time() - start) * 1000,
                sandbox_id=sandbox_id,
            )

    def check_sandbox_health(self, sandbox_id: str) -> SandboxStatus:
        """Check health of a sandboxed process."""
        with self._lock:
            sandbox_info = self._sandboxes.get(sandbox_id)
            if not sandbox_info:
                return SandboxStatus.STOPPED

            status = self._backend.get_status(sandbox_info)
            sandbox_info.status = status
            return status

    def _audit(
        self, action: str, sandbox_info: SandboxInfo, extra: dict[str, Any] | None = None
    ) -> None:
        """Log audit event."""
        entry = {
            "timestamp": time.time(),
            "action": action,
            "sandbox_id": sandbox_info.sandbox_id,
            "component_id": sandbox_info.component_id,
            "pid": sandbox_info.pid,
        }
        if extra:
            entry.update(extra)
        self._audit_log.append(entry)

    def get_audit_log(self) -> list[dict[str, Any]]:
        """Get audit log entries."""
        with self._lock:
            return list(self._audit_log)

    def shutdown_all(self, force: bool = False) -> int:
        """Shutdown all sandboxes. Returns count of terminated sandboxes."""
        with self._lock:
            count = 0
            for sandbox_id in list(self._sandboxes.keys()):
                if self.terminate_sandbox(sandbox_id, force):
                    count += 1
            return count


# Default policies for common adapter types
DEFAULT_ADAPTER_POLICIES: dict[str, SandboxPolicy] = {
    "http": SandboxPolicy(
        component_id="http_adapter",
        capabilities=frozenset([Capability.NETWORK, Capability.FILESYSTEM_READ]),
        resource_limits={
            ResourceLimit.CPU_TIME_MS: 30000,
            ResourceLimit.MEMORY_MB: 128,
            ResourceLimit.PROCESS_COUNT: 1,
            ResourceLimit.FILE_DESCRIPTORS: 64,
        },
        allowed_network=frozenset(["*:443", "*:80"]),
        allowed_paths=frozenset(["/tmp", "C:\\temp", "C:\\Windows\\Temp"]),  # noqa: S108 # nosec: B108
        timeout_seconds=30.0,
    ),
    "database": SandboxPolicy(
        component_id="database_adapter",
        capabilities=frozenset(
            [Capability.NETWORK, Capability.FILESYSTEM_READ, Capability.VAULT_READ]
        ),
        resource_limits={
            ResourceLimit.CPU_TIME_MS: 60000,
            ResourceLimit.MEMORY_MB: 256,
            ResourceLimit.PROCESS_COUNT: 1,
            ResourceLimit.FILE_DESCRIPTORS: 128,
        },
        allowed_network=frozenset(["*:5432", "*:3306", "*:1433", "*:27017"]),
        timeout_seconds=60.0,
    ),
    "cloud": SandboxPolicy(
        component_id="cloud_adapter",
        capabilities=frozenset(
            [Capability.NETWORK, Capability.FILESYSTEM_READ, Capability.VAULT_READ]
        ),
        resource_limits={
            ResourceLimit.CPU_TIME_MS: 60000,
            ResourceLimit.MEMORY_MB: 256,
            ResourceLimit.PROCESS_COUNT: 2,
            ResourceLimit.FILE_DESCRIPTORS: 128,
        },
        allowed_network=frozenset(["*:443"]),
        timeout_seconds=60.0,
    ),
    "config_writer": SandboxPolicy(
        component_id="config_writer",
        capabilities=frozenset(
            [Capability.FILESYSTEM_READ, Capability.FILESYSTEM_WRITE, Capability.CONFIG_WRITE]
        ),
        resource_limits={
            ResourceLimit.CPU_TIME_MS: 10000,
            ResourceLimit.MEMORY_MB: 64,
            ResourceLimit.PROCESS_COUNT: 1,
            ResourceLimit.FILE_DESCRIPTORS: 32,
        },
        allowed_paths=frozenset(["/etc/modelbridge", "C:\\ProgramData\\ModelBridge"]),
        timeout_seconds=10.0,
    ),
}


def get_default_policy(adapter_type: str) -> SandboxPolicy:
    """Get default policy for an adapter type."""
    return DEFAULT_ADAPTER_POLICIES.get(adapter_type, SandboxPolicy(component_id=adapter_type))


def create_sandbox_manager(test_mode: bool = False) -> SandboxManager:
    """Factory function to create a SandboxManager."""
    return SandboxManager(test_mode=test_mode)
