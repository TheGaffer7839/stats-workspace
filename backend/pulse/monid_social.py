"""Free-gated Monid access for the social endpoints Pulse may use.

Every call is inspected before it is made and the receipt is checked after:
a paid price anywhere stops the run and is logged. Only the free social
endpoint families (provider "sft") are reachable through this module.
"""
from __future__ import annotations

import time
from typing import Callable

from evidence.monid import MonidClient, MonidError, is_free

PROVIDER = "sft"
# The endpoint families Pulse may call, all confirmed $0 by discovery.
SOCIAL_ENDPOINTS = {
    "/free/x/search",
    "/free/x/replies",
    "/free/reddit/comments",
    "/free/reddit/subreddit-posts",
    "/free/tiktok/comments",
    "/free/youtube/comments",
    "/free/instagram/posts",
    "/free/instagram/comments",
}


class PaidBlocked(MonidError):
    """The endpoint is not free; Pulse never makes the call."""


class SocialMonid:
    """Runs one free social endpoint at a time, logging every call.

    Calls are paced and a rate limit (HTTP 429) gets one patient retry, so
    a bursty phase cannot burn the whole firehose in one rejected minute.
    """

    MIN_GAP = 3.0        # seconds between calls: 50-request windows are tight
    RETRY_WAIT = 30.0    # seconds to wait before the single 429 retry

    def __init__(self, client: MonidClient | None = None,
                 log: Callable[[str, str, str], None] | None = None):
        self.client = client if client is not None else MonidClient()
        self._log = log or (lambda step, detail, outcome: None)
        self.calls: list[dict] = []
        self.spent = 0.0
        self._last_call = 0.0
        self._inspected: dict[str, dict] = {}  # endpoint -> price details

    def _inspect(self, identity: dict) -> dict:
        """Inspect once per endpoint per run. The free gate is still enforced
        on every call: _run re-checks the executed price and cost telemetry."""
        cached = self._inspected.get(identity["endpoint"])
        if cached is not None:
            return cached
        details = self.client.request("/v1/inspect", identity)
        self._inspected[identity["endpoint"]] = details
        return details

    def _pace(self) -> None:
        gap = time.monotonic() - self._last_call
        if self._last_call and gap < self.MIN_GAP:
            time.sleep(self.MIN_GAP - gap)
        self._last_call = time.monotonic()

    def _call(self, identity: dict, body: dict, deadline: float | None = None) -> tuple[dict, dict]:
        self._pace()
        try:
            return self.client._run(identity, {"body": body}, None)
        except MonidError as exc:
            if "429" not in str(exc):
                raise
            if deadline is not None and time.monotonic() + self.RETRY_WAIT > deadline - 5:
                raise  # no room for a patient retry inside the run budget
            self._log("monid.ratelimit", identity["endpoint"],
                      "HTTP 429; waiting once before a single retry")
            time.sleep(self.RETRY_WAIT)
            self._pace()
            return self.client._run(identity, {"body": body}, None)

    def run(self, endpoint: str, body: dict, deadline: float | None = None) -> dict:
        if endpoint not in SOCIAL_ENDPOINTS:
            raise PaidBlocked(f"{endpoint} is not on the free social allowlist")
        identity = {"provider": PROVIDER, "endpoint": endpoint}
        details = self._inspect(identity)
        if not is_free(details.get("price")):
            self._log("monid.inspect", endpoint,
                      f"price is not zero; call refused: {details.get('price')}")
            raise PaidBlocked(f"{endpoint} is not free; Pulse refuses to pay")
        # _run re-checks the executed price and the cost telemetry, and
        # raises unless the run was free - a paid call can never pass here.
        output, receipt = self._call(identity, body, deadline)
        cost = receipt.get("reported_cost") or {}
        value = float(cost.get("value") or 0)
        self.spent += value
        self.calls.append({"endpoint": endpoint, "cost": cost})
        self._log("monid.run", endpoint, f"ok, ${value:g}")
        return output
