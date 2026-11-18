from collections import defaultdict, deque
from datetime import datetime, timedelta

MAX_FAILURES_PER_USERNAME = 5
MAX_FAILURES_PER_IP = 20
FAILURE_WINDOW = timedelta(minutes=15)


class InMemoryLoginThrottle:
    def __init__(
        self,
        max_per_username: int = MAX_FAILURES_PER_USERNAME,
        max_per_ip: int = MAX_FAILURES_PER_IP,
        window: timedelta = FAILURE_WINDOW,
    ) -> None:
        self.max_per_username = max_per_username
        self.max_per_ip = max_per_ip
        self.window = window
        self.by_username: dict[str, deque[datetime]] = defaultdict(deque)
        self.by_ip: dict[str, deque[datetime]] = defaultdict(deque)

    def recent(self, table: dict[str, deque[datetime]], key: str, now: datetime) -> int:
        if key not in table:
            return 0
        failures = table[key]
        while failures and failures[0] <= now - self.window:
            failures.popleft()
        if not failures:
            del table[key]
            return 0
        return len(failures)

    async def blocked(self, username: str, ip: str | None, now: datetime) -> bool:
        if self.recent(self.by_username, username, now) >= self.max_per_username:
            return True
        return ip is not None and self.recent(self.by_ip, ip, now) >= self.max_per_ip

    async def record_failure(self, username: str, ip: str | None, now: datetime) -> None:
        self.by_username[username].append(now)
        if ip is not None:
            self.by_ip[ip].append(now)

    async def reset(self, username: str) -> None:
        self.by_username.pop(username, None)
