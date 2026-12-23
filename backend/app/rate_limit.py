from collections import defaultdict, deque
import threading
import time
from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """In-memory per-IP sliding-window rate limiter."""

    def __init__(self, max_requests: int, window_seconds: int, name: str):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.name = name
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def configure(self, max_requests: int, window_seconds: int) -> None:
        with self._lock:
            self.max_requests = max_requests
            self.window_seconds = window_seconds

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= cutoff:
                bucket.popleft()
            if len(bucket) >= self.max_requests:
                retry_after = max(1, int(self.window_seconds - (now - bucket[0])) + 1)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {self.name}. Try again later.",
                    headers={"Retry-After": str(retry_after)},
                )
            bucket.append(now)


def get_client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


admin_login_limiter = SlidingWindowRateLimiter(10, 60, "admin login")
quotation_create_limiter = SlidingWindowRateLimiter(20, 60, "quotation creation")
calculator_preview_limiter = SlidingWindowRateLimiter(60, 60, "calculator preview")
photo_upload_limiter = SlidingWindowRateLimiter(20, 60, "room photo upload")
segmentation_limiter = SlidingWindowRateLimiter(30, 60, "room segmentation")


def limit_admin_login(request: Request) -> None:
    admin_login_limiter.check(get_client_ip(request))


def limit_quotation_create(request: Request) -> None:
    quotation_create_limiter.check(get_client_ip(request))


def limit_calculator_preview(request: Request) -> None:
    calculator_preview_limiter.check(get_client_ip(request))


def limit_photo_upload(request: Request) -> None:
    photo_upload_limiter.check(get_client_ip(request))


def limit_segmentation(request: Request) -> None:
    segmentation_limiter.check(get_client_ip(request))
