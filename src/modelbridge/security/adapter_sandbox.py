"""Adapter sandbox protocol - JSON-RPC based IPC for sandboxed provider adapters."""

from __future__ import annotations

import abc
import contextlib
import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, cast

logger = logging.getLogger(__name__)


class AdapterMethod(Enum):
    """Standard methods that sandboxed adapters must implement."""

    INITIALIZE = "initialize"
    EXECUTE = "execute"
    HEALTH_CHECK = "health_check"
    SHUTDOWN = "shutdown"
    GET_CAPABILITIES = "get_capabilities"
    VALIDATE_CONFIG = "validate_config"


class AdapterErrorCode(Enum):
    """Standard error codes for adapter responses."""

    SUCCESS = 0
    INVALID_REQUEST = 1
    METHOD_NOT_FOUND = 2
    INVALID_PARAMS = 3
    INTERNAL_ERROR = 4
    PERMISSION_DENIED = 5
    RESOURCE_EXHAUSTED = 6
    TIMEOUT = 7
    NOT_INITIALIZED = 8
    CONFIG_INVALID = 9
    VAULT_ERROR = 10
    NETWORK_ERROR = 11


@dataclass
class AdapterRequest:
    """JSON-RPC request to sandboxed adapter."""

    jsonrpc: str = "2.0"
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    method: str = ""
    params: dict[str, Any] = field(default_factory=dict)
    capabilities: list[str] = field(default_factory=list)  # Required capabilities for this call


@dataclass
class AdapterResponse:
    """JSON-RPC response from sandboxed adapter."""

    jsonrpc: str = "2.0"
    id: str = ""
    result: Any = None
    error: dict[str, Any] | None = None

    @property
    def success(self) -> bool:
        return self.error is None

    @property
    def error_code(self) -> int | None:
        if self.error:
            return self.error.get("code")
        return None

    @property
    def error_message(self) -> str | None:
        if self.error:
            return self.error.get("message")
        return None


@dataclass
class AdapterCapability:
    """Describes a capability the adapter provides."""

    name: str
    description: str
    required_policy_caps: list[str] = field(default_factory=list)


class AdapterSandboxProtocol:
    """
    Protocol handler for sandboxed adapter communication.

    Handles request/response framing, capability checking, timeouts,
    and method dispatch.
    """

    def __init__(
        self,
        send_fn: Callable[[dict[str, Any]], None],
        recv_fn: Callable[[float | None], dict[str, Any] | list[dict[str, Any]] | None],
        allowed_methods: set[str] | None = None,
        default_timeout: float = 30.0,
    ) -> None:
        self._send = send_fn
        self._recv = recv_fn
        self._allowed_methods = allowed_methods or {m.value for m in AdapterMethod}
        self._default_timeout = default_timeout
        self._methods: dict[str, Callable[..., Any]] = {}
        self._capabilities: list[AdapterCapability] = []
        self._initialized = False
        self._lock = threading.RLock()
        self._pending: dict[str, threading.Event] = {}
        self._responses: dict[str, AdapterResponse] = {}

    def register_method(self, name: str, handler: Callable[..., Any]) -> None:
        """Register a method handler."""
        with self._lock:
            self._methods[name] = handler

    def register_capability(self, capability: AdapterCapability) -> None:
        """Register a capability this adapter provides."""
        with self._lock:
            self._capabilities.append(capability)

    def handle_request(self, request_data: dict[str, Any]) -> AdapterResponse:
        """Process an incoming request and return response."""
        try:
            request = AdapterRequest(**request_data)
        except Exception as e:
            return AdapterResponse(
                id=request_data.get("id", ""),
                error={
                    "code": AdapterErrorCode.INVALID_REQUEST.value,
                    "message": f"Invalid request: {e}",
                },
            )

        # Validate method
        if request.method not in self._allowed_methods:
            return AdapterResponse(
                id=request.id,
                error={
                    "code": AdapterErrorCode.METHOD_NOT_FOUND.value,
                    "message": f"Method not allowed: {request.method}",
                },
            )

        if request.capabilities and not self._check_capabilities(request.capabilities):
            return AdapterResponse(
                id=request.id,
                error={
                    "code": AdapterErrorCode.PERMISSION_DENIED.value,
                    "message": "Insufficient capabilities",
                },
            )

        # Dispatch to handler
        handler = self._methods.get(request.method)
        if not handler:
            return AdapterResponse(
                id=request.id,
                error={
                    "code": AdapterErrorCode.METHOD_NOT_FOUND.value,
                    "message": f"Method not implemented: {request.method}",
                },
            )

        try:
            # Call handler with params dict as single argument
            result = handler(request.params)
            return AdapterResponse(id=request.id, result=result)
        except AdapterException as e:
            return AdapterResponse(
                id=request.id, error={"code": e.code.value, "message": e.message, "data": e.data}
            )
        except Exception as e:
            logger.exception("Adapter method error")
            return AdapterResponse(
                id=request.id,
                error={"code": AdapterErrorCode.INTERNAL_ERROR.value, "message": str(e)},
            )

    def _check_capabilities(self, required: list[str]) -> bool:
        """Check if all required capabilities are available."""
        # In a real implementation, this would check against granted capabilities
        # For now, assume all registered capabilities are granted
        available = {cap.name for cap in self._capabilities}
        return all(cap in available for cap in required)

    def send_response(self, response: AdapterResponse) -> None:
        """Send a response back to the caller."""
        self._send(
            {
                "jsonrpc": response.jsonrpc,
                "id": response.id,
                "result": response.result,
                "error": response.error,
            }
        )

    def send_notification(self, method: str, params: dict[str, Any]) -> None:
        """Send a notification (no response expected)."""
        self._send(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params,
            }
        )

    def run_loop(self, timeout: float | None = None) -> None:
        """Run the main request handling loop."""
        while True:
            try:
                data = self._recv(timeout)
                if data is None:
                    # EOF or timeout
                    break

                # Handle batch requests
                if isinstance(data, list):
                    responses = [self.handle_request(req) for req in data]
                    for resp in responses:
                        self.send_response(resp)
                else:
                    response = self.handle_request(data)
                    self.send_response(response)

            except Exception as e:
                logger.exception("Protocol loop error")
                # Send error response if we have an ID
                with contextlib.suppress(Exception):
                    if isinstance(data, dict) and "id" in data:
                        self.send_response(
                            AdapterResponse(
                                id=data["id"],
                                error={
                                    "code": AdapterErrorCode.INTERNAL_ERROR.value,
                                    "message": str(e),
                                },
                            )
                        )


class AdapterException(Exception):
    """Exception with structured error code for adapter methods."""

    def __init__(self, code: AdapterErrorCode, message: str, data: Any = None) -> None:
        self.code = code
        self.message = message
        self.data = data
        super().__init__(message)


class AdapterClient:
    """Client for communicating with a sandboxed adapter."""

    def __init__(
        self,
        send_fn: Callable[[dict[str, Any]], None],
        recv_fn: Callable[[float | None], dict[str, Any] | list[dict[str, Any]] | None],
        default_timeout: float = 30.0,
    ) -> None:
        self._send = send_fn
        self._recv: Callable[[float | None], dict[str, Any] | list[dict[str, Any]] | None] = recv_fn
        self._default_timeout = default_timeout
        self._lock = threading.Lock()
        self._pending: dict[str, threading.Event] = {}
        self._responses: dict[str, AdapterResponse] = {}
        self._receiver_thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._capabilities: list[AdapterCapability] = []

    def start(self) -> None:
        """Start the background response receiver."""
        self._stop_event.clear()
        self._receiver_thread = threading.Thread(target=self._receive_loop, daemon=True)
        self._receiver_thread.start()

    def stop(self) -> None:
        """Stop the background receiver."""
        self._stop_event.set()
        if self._receiver_thread:
            self._receiver_thread.join(timeout=5)

    def _receive_loop(self) -> None:
        """Background loop to receive responses."""
        while not self._stop_event.is_set():
            try:
                data = self._recv(1.0)
                if data is None:
                    continue

                if isinstance(data, dict) and "id" in data:
                    # Response to our request
                    response = AdapterResponse(**data)
                    with self._lock:
                        self._responses[response.id] = response
                        if response.id in self._pending:
                            self._pending[response.id].set()
                elif isinstance(data, dict) and "method" in data:
                    # Notification from server
                    logger.debug("Received notification: %s", data.get("method"))
            except Exception:
                if not self._stop_event.is_set():
                    logger.exception("Receiver loop error")

    def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        capabilities: list[str] | None = None,
        timeout: float | None = None,
    ) -> AdapterResponse:
        """Make a synchronous call to the adapter."""
        request_id = str(uuid.uuid4())
        request = AdapterRequest(
            id=request_id,
            method=method,
            params=params or {},
            capabilities=capabilities or [],
        )

        event = threading.Event()
        with self._lock:
            self._pending[request_id] = event

        try:
            self._send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "method": request.method,
                    "params": request.params,
                    "capabilities": request.capabilities,
                }
            )

            event.wait(timeout or self._default_timeout)

            with self._lock:
                response = self._responses.pop(request_id, None)
                self._pending.pop(request_id, None)

            if response is None:
                return AdapterResponse(
                    id=request_id,
                    error={"code": AdapterErrorCode.TIMEOUT.value, "message": "Request timed out"},
                )

            return response

        except Exception as e:
            with self._lock:
                self._pending.pop(request_id, None)
                self._responses.pop(request_id, None)
            return AdapterResponse(
                id=request_id,
                error={"code": AdapterErrorCode.INTERNAL_ERROR.value, "message": str(e)},
            )

    def notify(self, method: str, params: dict[str, Any]) -> None:
        """Send a notification (fire and forget)."""
        self._send(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params,
            }
        )

    def initialize(self, config: dict[str, Any]) -> AdapterResponse:
        """Initialize the adapter with configuration."""
        return self.call(AdapterMethod.INITIALIZE.value, {"config": config})

    def execute(self, operation: str, input_data: dict[str, Any]) -> AdapterResponse:
        """Execute an operation on the adapter."""
        return self.call(AdapterMethod.EXECUTE.value, {"operation": operation, "input": input_data})

    def health_check(self) -> AdapterResponse:
        """Check adapter health."""
        return self.call(AdapterMethod.HEALTH_CHECK.value)

    def shutdown(self) -> AdapterResponse:
        """Request graceful shutdown."""
        return self.call(AdapterMethod.SHUTDOWN.value)

    def get_capabilities(self) -> AdapterResponse:
        """Get adapter capabilities."""
        return self.call(AdapterMethod.GET_CAPABILITIES.value)

    def validate_config(self, config: dict[str, Any]) -> AdapterResponse:
        """Validate adapter configuration."""
        return self.call(AdapterMethod.VALIDATE_CONFIG.value, {"config": config})


# Standard adapter base class for sandboxed implementations
class SandboxedAdapterBase(abc.ABC):
    """Base class for adapters running in sandbox."""

    def __init__(self, protocol: AdapterSandboxProtocol) -> None:
        self._protocol = protocol
        self._config: dict[str, Any] = {}
        self._register_standard_methods()

    def _register_standard_methods(self) -> None:
        self._protocol.register_method(AdapterMethod.INITIALIZE.value, self._handle_initialize)
        self._protocol.register_method(AdapterMethod.EXECUTE.value, self._handle_execute)
        self._protocol.register_method(AdapterMethod.HEALTH_CHECK.value, self._handle_health_check)
        self._protocol.register_method(AdapterMethod.SHUTDOWN.value, self._handle_shutdown)
        self._protocol.register_method(
            AdapterMethod.GET_CAPABILITIES.value, self._handle_get_capabilities
        )
        self._protocol.register_method(
            AdapterMethod.VALIDATE_CONFIG.value, self._handle_validate_config
        )

    def _handle_initialize(self, config: dict[str, Any]) -> dict[str, Any]:
        self._config = config
        result = self.initialize(config)
        self._protocol._initialized = True
        return {"initialized": True, "result": result}

    def _handle_execute(self, operation: str, input: dict[str, Any]) -> dict[str, Any]:
        if not self._protocol._initialized:
            raise AdapterException(AdapterErrorCode.NOT_INITIALIZED, "Adapter not initialized")
        return self.execute(operation, input)

    def _handle_health_check(self) -> dict[str, Any]:
        return self.health_check()

    def _handle_shutdown(self) -> dict[str, Any]:
        result = self.shutdown()
        self._protocol._initialized = False
        return {"shutdown": True, "result": result}

    def _handle_get_capabilities(self) -> list[dict[str, Any]]:
        return [
            {
                "name": cap.name,
                "description": cap.description,
                "required_policy_caps": cap.required_policy_caps,
            }
            for cap in self._protocol._capabilities
        ]

    def _handle_validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        return self.validate_config(config)

    @abc.abstractmethod
    def initialize(self, config: dict[str, Any]) -> dict[str, Any]:
        """Initialize adapter with configuration."""
        pass

    @abc.abstractmethod
    def execute(self, operation: str, input_data: dict[str, Any]) -> dict[str, Any]:
        """Execute an operation."""
        pass

    def health_check(self) -> dict[str, Any]:
        """Health check - override if needed."""
        return {"healthy": True, "timestamp": time.time()}

    def shutdown(self) -> dict[str, Any]:
        """Graceful shutdown - override if needed."""
        return {"shutdown": True}

    def validate_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Validate configuration - override if needed."""
        return {"valid": True}


def create_stdio_transport(
    process: Any,
) -> tuple[Callable[[dict[str, Any]], None], Callable[[float | None], dict[str, Any] | None]]:
    """Create send/recv functions for stdio-based IPC."""

    def send(message: dict[str, Any]) -> None:
        data = json.dumps(message) + "\n"
        process.stdin.write(data.encode("utf-8"))
        process.stdin.flush()

    def receive(timeout: float | None = None) -> dict[str, Any] | None:
        # Note: This is blocking; real implementation would use select/poll
        line = process.stdout.readline()
        if not line:
            return None
        try:
            return cast(dict[str, Any], json.loads(line.decode("utf-8")))
        except json.JSONDecodeError:
            return None

    return send, receive


def create_pipe_transport(
    pipe_name: str, as_server: bool = True
) -> tuple[Callable[[dict[str, Any]], None], Callable[[float | None], dict[str, Any] | None]]:
    """Create send/recv functions for named pipe IPC (Windows)."""
    # This would use the NamedPipeIPC from sandbox.py
    # For now, return placeholder
    raise NotImplementedError("Use sandbox.NamedPipeIPC directly")
