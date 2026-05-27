import json
import redis
from functools import wraps
from flask import current_app


def get_redis():
    return redis.from_url(current_app.config["REDIS_URL"], decode_responses=True)


def cache_get(key: str):
    try:
        r = get_redis()
        data = r.get(key)
        return json.loads(data) if data else None
    except Exception:
        return None


def cache_set(key: str, value, ttl: int = 300):
    """Cache a value with TTL in seconds (default 5 min)."""
    try:
        r = get_redis()
        r.setex(key, ttl, json.dumps(value))
    except Exception:
        pass


def cache_delete(key: str):
    try:
        r = get_redis()
        r.delete(key)
    except Exception:
        pass


def cache_delete_pattern(pattern: str):
    """Delete all keys matching a pattern (e.g. 'employees:*')."""
    try:
        r = get_redis()
        keys = r.keys(pattern)
        if keys:
            r.delete(*keys)
    except Exception:
        pass


def cached(key_fn, ttl: int = 300):
    """
    Decorator to cache a route's JSON response.
    key_fn: callable that takes (args, kwargs) and returns a cache key string.

    Usage:
        @cached(lambda a, kw: f"employees:{kw.get('employee_id')}", ttl=60)
        def get_employee(employee_id): ...
    """
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            cache_key = key_fn(args, kwargs)
            cached_data = cache_get(cache_key)
            if cached_data is not None:
                return cached_data, 200
            result, status = fn(*args, **kwargs)
            if status == 200:
                cache_set(cache_key, result, ttl)
            return result, status
        return wrapper
    return decorator
