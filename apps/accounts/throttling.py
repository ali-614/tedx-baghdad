"""
Login brute-force protection.

After LOGIN_MAX_FAILURES wrong passwords for the same email address, logins
for that address are refused for LOGIN_LOCKOUT_SECONDS. Counting per email
(not per IP) still works behind a reverse proxy, where every request may
appear to come from the same IP. The trade-off is that someone could lock a
member out for a short time on purpose; the member can still reset their
password by email.
"""

import hashlib

from django.conf import settings
from django.core.cache import cache


def _key(email: str) -> str:
    digest = hashlib.sha256((email or "").strip().lower().encode()).hexdigest()
    return f"login-failures:{digest}"


def is_locked_out(email: str) -> bool:
    return cache.get(_key(email), 0) >= settings.LOGIN_MAX_FAILURES


def register_failure(email: str) -> None:
    key = _key(email)
    cache.add(key, 0, timeout=settings.LOGIN_LOCKOUT_SECONDS)
    try:
        cache.incr(key)
    except ValueError:  # expired between add() and incr()
        cache.set(key, 1, timeout=settings.LOGIN_LOCKOUT_SECONDS)


def reset_failures(email: str) -> None:
    cache.delete(_key(email))
