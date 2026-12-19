"""Process-local quota for a single-instance public demo, not a distributed limiter."""
from collections import deque
from threading import Lock
from time import monotonic


class DemoQuota:
    def __init__(self, maximum=120, window_seconds=3600, clock=monotonic):
        self.maximum = max(1, min(1000, maximum))
        self.window = window_seconds
        self.clock = clock
        self.timestamps = deque()
        self.lock = Lock()

    def allow(self):
        with self.lock:
            now = self.clock()
            while self.timestamps and self.timestamps[0] <= now - self.window:
                self.timestamps.popleft()
            if len(self.timestamps) >= self.maximum:
                return False
            self.timestamps.append(now)
            return True


def positive_limit(raw, default):
    try:
        return max(1, min(1000, int(raw)))
    except (TypeError, ValueError):
        return default


class PublicDemoGuard:
    """Bound the received body, including chunked requests, before routing writes.

    Reserve quota before reading streamed bodies; rejected attempts can consume
    quota. An edge rate limiter and request timeout are still required in production.
    """

    def __init__(self, app, *, quota, pinned_quota, read, write):
        self.app, self.quota, self.pinned_quota, self.read, self.write = app, quota, pinned_quota, read, write

    async def __call__(self, scope, receive, send):
        from starlette.responses import JSONResponse

        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def reject(status, detail, headers=None):
            await JSONResponse({"detail": detail}, status, headers=headers)(scope, receive, send)

        path, method = scope["path"], scope["method"]
        if method == "GET" and self.read.fullmatch(path):
            return await self.app(scope, receive, send)
        pinned = path in ("/demo/football/open", "/demo/football/analyze")
        if method != "POST" or not (pinned or self.write.fullmatch(path)):
            return await reject(403, "This route is disabled in the public demo.")
        limit = 10 * 1024 * 1024 if path == "/datasets" else 16384
        lengths = [value for name, value in scope["headers"] if name.lower() == b"content-length"]
        if lengths:
            try:
                if any(not length.isdigit() for length in lengths) or len(set(lengths)) != 1:
                    raise ValueError
                length = int(lengths[0])
            except ValueError:
                return await reject(400, "Invalid request length.")
            if length > limit:
                return await reject(413, "Request too large for the demo.")
        quota = self.pinned_quota if pinned else self.quota
        if not quota.allow():
            detail = ("Pinned demo allowance is exhausted for this hour." if pinned else
                      "Demo allowance is exhausted for this hour. Try a saved investigation.")
            return await reject(429, detail, {"Retry-After": "60"})

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                return await reject(413, "Request too large for the demo.")
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        return await self.app(scope, replay, send)
