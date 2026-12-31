import time
from collections import defaultdict

from fastapi import HTTPException, Request

TOO_MANY = "Too many requests. Please wait a while and try again."


class Limit:
    """At most `count` calls per visitor address in `seconds`. Kept in memory, for one backend process."""

    def __init__(self, count: int, seconds: int):
        self.count, self.seconds = count, seconds
        self.calls: dict[str, list[float]] = defaultdict(list)

    def allows(self, request: Request) -> bool:
        now, address = time.monotonic(), request.client.host if request.client else "unknown"
        if len(self.calls) > 10_000:
            self.calls = defaultdict(list, {k: v for k, v in self.calls.items() if v and v[-1] > now - self.seconds})
        recent = [at for at in self.calls[address] if at > now - self.seconds]
        self.calls[address] = recent
        if len(recent) >= self.count:
            return False
        recent.append(now)
        return True

    def __call__(self, request: Request) -> None:
        if not self.allows(request):
            raise HTTPException(429, TOO_MANY)
