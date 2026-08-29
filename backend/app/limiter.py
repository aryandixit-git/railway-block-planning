"""
Shared rate limiter (slowapi) — used to throttle compute-heavy endpoints.
Registered on the app in app.main. Keyed by client IP for the prototype;
swap to a per-user key function for a real pilot.
"""
from slowapi import Limiter
from slowapi.util import get_remote_address

limiter = Limiter(key_func=get_remote_address)
