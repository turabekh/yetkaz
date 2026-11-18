from collections import defaultdict, deque
from datetime import datetime, timedelta

from app.core.accounts.entities import ThrottleLimits


class InMemoryLoginThrottle:
    def __init__(self) -> None:
        self.by_username: dict[str, deque[datetime]] = defaultdict(deque)
        self.by_ip: dict[str, deque[datetime]] = defaultdict(deque)

    def recent(
        self, table: dict[str, deque[datetime]], key: str, now: datetime, window: timedelta
    ) -> int:
        if key not in table:
            return 0
        failures = table[key]
        while failures and failures[0] <= now - window:
            failures.popleft()
        if not failures:
            del table[key]
            return 0
        return len(failures)

    async def blocked(
        self, username: str, ip: str | None, now: datetime, limits: ThrottleLimits
    ) -> bool:
        if self.recent(self.by_username, username, now, limits.window) >= limits.max_per_username:
            return True
        return (
            ip is not None and self.recent(self.by_ip, ip, now, limits.window) >= limits.max_per_ip
        )

    async def record_failure(self, username: str, ip: str | None, now: datetime) -> None:
        self.by_username[username].append(now)
        if ip is not None:
            self.by_ip[ip].append(now)

    async def reset(self, username: str) -> None:
        self.by_username.pop(username, None)
