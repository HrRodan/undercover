"""Cooperative and socket-level cancellation for running UnderCover Claim Agents."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from contextvars import ContextVar

import httpx


class ClaimCancelledError(Exception):
    """Raised when a running claim agent is terminated by a handler stop request."""


class RunCancellationToken:
    """Tracks cancellation state and active HTTP clients for one claim run."""

    def __init__(self) -> None:
        """Initialize an uncancelled token with an empty client registry."""
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._clients: set[httpx.Client] = set()

    def is_cancelled(self) -> bool:
        """Return True if cancellation has been requested."""
        return self._event.is_set()

    def check(self) -> None:
        """Raise ClaimCancelledError if this run has been cancelled."""
        if self._event.is_set():
            raise ClaimCancelledError("Claim run stopped by handler")

    def register_client(self, client: httpx.Client) -> httpx.Client:
        """Register an httpx.Client so cancel() can immediately close its sockets."""
        with self._lock:
            if self._event.is_set():
                client.close()
                raise ClaimCancelledError("Claim run stopped by handler")
            self._clients.add(client)
        return client

    def unregister_client(self, client: httpx.Client) -> None:
        """Remove a finished httpx.Client from the active registry."""
        with self._lock:
            self._clients.discard(client)

    def cancel(self) -> None:
        """Mark cancelled and close all active HTTP clients to abort in-flight I/O."""
        self._event.set()
        with self._lock:
            clients = list(self._clients)
            self._clients.clear()
        for client in clients:
            with suppress(Exception):
                client.close()


_ACTIVE_CANCEL_TOKEN: ContextVar[RunCancellationToken | None] = ContextVar(
    "_ACTIVE_CANCEL_TOKEN", default=None
)


def get_cancel_token() -> RunCancellationToken | None:
    """Return the active claim run's cancellation token, if any."""
    return _ACTIVE_CANCEL_TOKEN.get()


def check_cancelled() -> None:
    """Raise ClaimCancelledError if the current context's run was stopped."""
    token = _ACTIVE_CANCEL_TOKEN.get()
    if token is not None:
        token.check()


@contextmanager
def use_cancel_token(token: RunCancellationToken | None) -> Iterator[None]:
    """Bind a RunCancellationToken to the current execution context."""
    ctx_token = _ACTIVE_CANCEL_TOKEN.set(token)
    try:
        yield
    finally:
        _ACTIVE_CANCEL_TOKEN.reset(ctx_token)
