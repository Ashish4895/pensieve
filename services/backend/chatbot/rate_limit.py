"""Hourly chat rate limit, counted in the shared cache (Redis).

The count survives restarts and is the same for every process. Windows are
fixed clock hours, so a burst across the boundary can use two windows.
"""

import time

from django.conf import settings
from django.core.cache import cache

WINDOW_SECONDS = 3600


def client_key(user, client_ip: str) -> str:
    """Identify who a request counts against: the account, else the address."""
    if user is not None:
        return f"user:{user.pk}"
    return f"ip:{client_ip}"


def allow(key: str) -> bool:
    """Record one request for ``key`` and report whether it is within limit."""
    limit = int(getattr(settings, "CHAT_RATE_LIMIT", 30))
    window = int(time.time() // WINDOW_SECONDS)
    cache_key = f"chat-rate:{window}:{key}"
    # add() then incr() keeps the count atomic across processes.
    cache.add(cache_key, 0, timeout=WINDOW_SECONDS)
    return cache.incr(cache_key) <= limit
