"""Monid access under a hard dollar budget, with every cost logged.

Paid calls are allowed up to CAP_USD per run. Before a paid call the
estimated worst-case price is checked against what is left; after it, the
receipt is parsed (billing.reportedCost may be in MICRO_DOLLAR) and added
to the run total. A call that would take the run over the cap never
happens; a receipt that lands over the cap stops further paid calls.
"""
from __future__ import annotations

import json
import os
import time
import urllib.request
from typing import Callable

from evidence.monid import BASE_URL, MonidClient, MonidError, is_free

CAP_USD = 0.10  # the owner's per-run ceiling


class BudgetExceeded(RuntimeError):
    """The run would spend more than the cap; stop paying."""


def receipt_cost_usd(result: dict) -> float:
    """What one completed run actually cost, in dollars.

    billing.reportedCost carries an explicit unit (MICRO_DOLLAR seen in
    the wild); the top-level cost is plain USD. Either may be absent.
    """
    billing = result.get("billing") or {}
    reported = billing.get("reportedCost")
    if isinstance(reported, dict) and reported.get("value") is not None:
        try:
            value = float(reported["value"])
        except (TypeError, ValueError):
            return 0.0
        if str(reported.get("unit", "USD")).upper() == "MICRO_DOLLAR":
            return value / 1_000_000
        return value
    cost = result.get("cost")
    if isinstance(cost, dict) and cost.get("value") is not None:
        try:
            return float(cost["value"])
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def worst_case_price(price: dict) -> float:
    """The most a price object can cost: matrix variants take their max."""
    if not isinstance(price, dict):
        return 0.0
    if is_free(price):
        return 0.0
    candidates = []
    amount = price.get("amount")
    if isinstance(amount, dict) and amount.get("value") is not None:
        try:
            candidates.append(float(amount["value"]))
        except (TypeError, ValueError):
            pass
    for variant in price.get("variants") or []:
        vprice = (variant or {}).get("price")
        if isinstance(vprice, dict):
            vamount = vprice.get("amount")
            if isinstance(vamount, dict) and vamount.get("value") is not None:
                try:
                    candidates.append(float(vamount["value"]))
                except (TypeError, ValueError):
                    pass
    return max(candidates) if candidates else 0.0


class BudgetMonid:
    """One caller for every Monid endpoint Pulse may use, paid or free."""

    MIN_GAP = 3.5          # seconds between calls (sft free windows are tight)
    POLL_TIMEOUT = 45.0    # seconds to wait for an async run
    POLL_INTERVAL = 2.0

    def __init__(self, client: MonidClient | None = None,
                 log: Callable[[str, str, str], None] | None = None,
                 cap: float = CAP_USD):
        self.client = client if client is not None else MonidClient()
        self._log = log or (lambda step, detail, outcome: None)
        self.cap = cap
        self.spent = 0.0
        self.calls: list[dict] = []
        self._inspected: dict[tuple[str, str], dict] = {}
        self._last_call = 0.0
        self._key = os.getenv("MONID_API_KEY", "")

    # -- helpers ---------------------------------------------------------
    def _pace(self) -> None:
        gap = time.monotonic() - self._last_call
        if self._last_call and gap < self.MIN_GAP:
            time.sleep(self.MIN_GAP - gap)
        self._last_call = time.monotonic()

    def _inspect(self, ident: dict) -> dict:
        cached = self._inspected.get((ident["provider"], ident["endpoint"]))
        if cached is not None:
            return cached
        details = self.client.request("/v1/inspect", ident)
        schema = details.get("input") or {}
        where = "queryParams" if "queryParams" in schema else "body"
        details = {**details, "_where": where}
        self._inspected[(ident["provider"], ident["endpoint"])] = details
        return details

    def _get(self, path: str) -> dict:
        request = urllib.request.Request(
            BASE_URL + path, headers={"Authorization": "Bearer " + self._key})
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read().decode("utf-8"))

    def _poll(self, run_id: str) -> dict:
        deadline = time.monotonic() + self.POLL_TIMEOUT
        while time.monotonic() < deadline:
            result = self._get(f"/v1/runs/{run_id}")
            if result.get("status") in ("COMPLETED", "FAILED"):
                return result
            time.sleep(self.POLL_INTERVAL)
        raise MonidError(f"run {run_id} did not finish in {self.POLL_TIMEOUT:.0f}s")

    # -- the one entry point ----------------------------------------------
    def run(self, provider: str, endpoint: str, inputs: dict,
            where: str | None = None) -> dict:
        """Run one endpoint; return its structured output. Raises
        BudgetExceeded before any paid call that would cross the cap."""
        ident = {"provider": provider, "endpoint": endpoint}
        details = self._inspect(ident)
        price = details.get("price")
        free = is_free(price)
        estimate = 0.0 if free else worst_case_price(price)
        if not free and self.spent + estimate > self.cap:
            self._log("monid.budget", f"{provider} {endpoint}",
                      f"refused: needs ${estimate:.6f}, ${self.cap - self.spent:.6f} left of ${self.cap:.2f}")
            raise BudgetExceeded(
                f"{provider} {endpoint} would exceed the ${self.cap:.2f} cap")

        self._pace()
        try:
            result = self.client.request("/v1/run",
                                         {**ident, "input": {where or details.get("_where", "body"): inputs}})
        except MonidError as exc:
            # Free endpoints sit in tight request windows: one patient retry
            # beats losing the call. Paid providers have not throttled.
            if free and "429" in str(exc):
                time.sleep(6.0)
                self._pace()
                result = self.client.request("/v1/run",
                                             {**ident, "input": {where or details.get("_where", "body"): inputs}})
            else:
                raise
        if result.get("status") == "RUNNING":
            run_id = result.get("runId")
            if not run_id:
                raise MonidError("async run without a runId")
            result = self._poll(run_id)
        if result.get("status") != "COMPLETED":
            raise MonidError(f"{endpoint} ended {result.get('status')}")
        http_status = (result.get("providerResponse") or {}).get("httpStatus")
        if http_status is not None and http_status != 200:
            raise MonidError(f"{endpoint} upstream HTTP {http_status}")
        output = result.get("output")
        if not isinstance(output, dict):
            raise MonidError(f"{endpoint} returned no structured output")

        cost = receipt_cost_usd(result)
        self.spent += cost
        self.calls.append({"provider": provider, "endpoint": endpoint,
                           "cost_usd": cost, "cumulative_usd": self.spent})
        self._log("monid.run", f"{provider} {endpoint}",
                  f"${cost:.6f} (cum ${self.spent:.4f} of ${self.cap:.2f})")
        if self.spent > self.cap:
            raise BudgetExceeded(
                f"receipt put the run at ${self.spent:.4f}, over the ${self.cap:.2f} cap")
        return output
