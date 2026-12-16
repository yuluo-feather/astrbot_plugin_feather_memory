"""WebUI 写保护：绑定 Dashboard 用户名的短时 CSRF token 与一次性 nonce。"""
from __future__ import annotations

import secrets
import threading
from datetime import datetime, timedelta
from typing import Callable

from ..core.timeutil import now_utc

_TOKEN_TTL = timedelta(minutes=5)
_NONCE_TTL = timedelta(minutes=2)


class WebUIError(Exception):
    """Web API 可预期错误；由适配层映射为 HTTP 状态与稳定错误码。"""

    def __init__(self, status: int, error: str, message: str):
        super().__init__(message)
        self.status = status
        self.error = error
        self.message = message


class WebUISecurity:
    def __init__(self, clock: Callable[[], datetime] = now_utc, *,
                 token_ttl: timedelta = _TOKEN_TTL,
                 nonce_ttl: timedelta = _NONCE_TTL):
        self._clock = clock
        self._token_ttl = token_ttl
        self._nonce_ttl = nonce_ttl
        self._lock = threading.Lock()
        self._tokens: dict[str, tuple[str, datetime]] = {}
        self._nonces: dict[str, tuple[str, str, str, datetime]] = {}

    def _now(self) -> datetime:
        return self._clock()

    def issue_token(self, username: str) -> dict:
        now = self._now()
        token = secrets.token_urlsafe(32)
        expires_at = now + self._token_ttl
        with self._lock:
            self._tokens = {
                key: value for key, value in self._tokens.items()
                if value[1] > now
            }
            self._tokens[token] = (username, expires_at)
        return {
            "csrf_token": token,
            "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ttl_seconds": int(self._token_ttl.total_seconds()),
        }

    def require_token(self, username: str, token: object) -> None:
        if not isinstance(token, str) or not token:
            raise WebUIError(403, "Forbidden", "csrf token is required")
        now = self._now()
        with self._lock:
            entry = self._tokens.get(token)
        if entry is None:
            raise WebUIError(403, "Forbidden", "csrf token is missing or expired")
        owner, expires_at = entry
        if expires_at <= now:
            with self._lock:
                self._tokens.pop(token, None)
            raise WebUIError(403, "Forbidden", "csrf token is missing or expired")
        if owner != username:
            raise WebUIError(403, "Forbidden", "csrf token does not belong to this user")

    def issue_nonce(self, username: str, *, action: str, target: str) -> dict:
        now = self._now()
        nonce = secrets.token_urlsafe(24)
        expires_at = now + self._nonce_ttl
        with self._lock:
            self._nonces = {
                key: value for key, value in self._nonces.items()
                if value[3] > now
            }
            self._nonces[nonce] = (username, action, target, expires_at)
        return {
            "nonce": nonce,
            "expires_at": expires_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "ttl_seconds": int(self._nonce_ttl.total_seconds()),
        }

    def consume_nonce(self, username: str, *, action: str, target: str,
                      nonce: object) -> None:
        if not isinstance(nonce, str) or not nonce:
            raise WebUIError(403, "Forbidden", "confirmation nonce is required")
        now = self._now()
        with self._lock:
            entry = self._nonces.get(nonce)
            if entry is None:
                raise WebUIError(
                    403, "Forbidden", "confirmation nonce is invalid or already used")
            owner, expected_action, expected_target, expires_at = entry
            if expires_at <= now:
                self._nonces.pop(nonce, None)
                raise WebUIError(
                    403, "Forbidden", "confirmation nonce has expired")
            if (owner != username or expected_action != action
                    or expected_target != target):
                # 不匹配的尝试不消耗 nonce，留给真实目标。
                raise WebUIError(
                    403, "Forbidden",
                    "confirmation nonce does not match this operation")
            self._nonces.pop(nonce, None)
