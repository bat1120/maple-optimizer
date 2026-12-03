"""IP별 슬라이딩 윈도 호출 제한 (프로세스 메모리, 단일 VM 전제)."""
import collections
from collections.abc import Callable


class SlidingWindow:
    def __init__(self, limit: int, window: float, clock: Callable[[], float]):
        self.limit, self.window, self._clock = limit, window, clock
        self._hits: dict[str, collections.deque] = collections.defaultdict(collections.deque)

    def full(self, key: str) -> bool:
        """세지 않고 한도에 찼는지만 본다(로그인처럼 실패만 셀 때 — 2026-12-03)."""
        now = self._clock()
        q = self._hits[key]
        while q and now - q[0] >= self.window:
            q.popleft()
        return len(q) >= self.limit

    def allow(self, key: str) -> bool:
        now = self._clock()
        q = self._hits[key]
        while q and now - q[0] >= self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True
