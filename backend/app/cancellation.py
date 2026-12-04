"""Cancellation tokens for active Ask AI generation requests."""

from __future__ import annotations

import threading
from collections.abc import Callable


class RequestCancelled(Exception):
    """Raised internally when a user stops an Ask AI request."""


class CancellationToken:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._close_response: Callable[[], None] | None = None

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        self._event.set()
        with self._lock:
            close_response = self._close_response
        if close_response is not None:
            try:
                close_response()
            except Exception:
                pass

    def attach_response(self, close_response: Callable[[], None]) -> None:
        with self._lock:
            if self.cancelled:
                close_now = True
            else:
                self._close_response = close_response
                close_now = False
        if close_now:
            close_response()

    def detach_response(self, close_response: Callable[[], None]) -> None:
        with self._lock:
            if self._close_response is close_response:
                self._close_response = None

    def raise_if_cancelled(self) -> None:
        if self.cancelled:
            raise RequestCancelled()

    def wait(self, seconds: float) -> bool:
        return self._event.wait(seconds)


_active_asks: dict[tuple[str, str], CancellationToken] = {}
_active_asks_lock = threading.Lock()


def register_ask(job_id: str, request_id: str) -> CancellationToken:
    key = (job_id, request_id)
    with _active_asks_lock:
        return _active_asks.setdefault(key, CancellationToken())


def cancel_ask(job_id: str, request_id: str) -> None:
    with _active_asks_lock:
        token = _active_asks.get((job_id, request_id))
    if token is not None:
        token.cancel()


def finish_ask(job_id: str, request_id: str, token: CancellationToken) -> None:
    with _active_asks_lock:
        key = (job_id, request_id)
        if _active_asks.get(key) is token:
            _active_asks.pop(key, None)
