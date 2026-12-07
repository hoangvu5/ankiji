"""Nadeshiko allows 150 requests a minute. Every request waits for a free slot here, so a big job
slows down instead of failing halfway."""
import collections
import threading
import time

PER_MINUTE = 140  # under the 150, so a clock difference or a phone Shortcut on the same key still fits
WINDOW = 60.0
PAUSE = 20.0      # after a 429 without Retry-After

_now = time.monotonic
_sleep = time.sleep
_lock = threading.Lock()
_sent = collections.deque()  # times of the requests in the last minute
_paused_until = 0.0
_waiters = 0


def _wait_for(now):
    """Seconds until a request may go out (0 = now). Call with the lock held."""
    while _sent and now - _sent[0] >= WINDOW:
        _sent.popleft()
    wait = _paused_until - now
    if len(_sent) >= PER_MINUTE:
        wait = max(wait, WINDOW - (now - _sent[0]))
    return max(wait, 0.0)


def acquire(check=None):
    """Wait for a free slot. check() is called while waiting and may raise to stop (Cancel)."""
    global _waiters
    counted = False
    try:
        while True:
            with _lock:
                now = _now()
                wait = _wait_for(now)
                if wait <= 0:
                    _sent.append(now)
                    return
                if not counted:
                    _waiters += 1
                    counted = True
            if check:
                check()
            _sleep(min(wait, 0.25))  # short steps, so Cancel works at once
    finally:
        if counted:
            with _lock:
                _waiters -= 1


def pause(seconds=PAUSE):
    """Nadeshiko said 429: hold every request for a while."""
    global _paused_until
    with _lock:
        _paused_until = max(_paused_until, _now() + seconds)


def waiting():
    """Seconds left until requests go out again, 0 when nobody is waiting."""
    with _lock:
        return round(_wait_for(_now())) if _waiters else 0
