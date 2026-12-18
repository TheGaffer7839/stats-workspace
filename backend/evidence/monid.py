"""Monid evidence adapters. No model-generated URLs, prices or statistics are trusted."""

import json
import ipaddress
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from .tables import parse_tables
from .comparison import compare_rates
from .plans import compare_plans


class MonidError(RuntimeError):
    pass


BASE_URL = "https://api.monid.ai"
MAX_RESPONSE_BYTES = 4 * 1024 * 1024


def is_free(price):
    if not isinstance(price, dict):
        return False
    # Reject unknown, tiered, token and per-unit price models, and base fees.
    if price.get("type") not in {"PER_CALL", "PER_RESULT"}:
        return False
    amount = price.get("amount")
    if isinstance(amount, dict):
        if amount.get("currency") != "USD":
            return False
        amount = amount.get("value")
    elif price.get("currency") != "USD":
        return False
    return type(amount) in (float, int) and amount == 0 and not price.get("flatFee") and not price.get("tiers")


def public_url(value):
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower().rstrip(".")
        try:
            allowed_host = ipaddress.ip_address(host).is_global
        except ValueError:
            allowed_host = "." in host and not host.endswith((".local", ".localhost", ".internal"))
        return (
            url.scheme in {"http", "https"}
            and allowed_host
            and not url.username
            and not url.password
            and url.hostname.lower() not in {"localhost", "metadata.google.internal"}
        )
    except (ValueError, TypeError):
        return False


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class MonidClient:
    def __init__(self, key=None, request=None):
        self.key = key if key is not None else os.getenv("MONID_API_KEY", "")
        self.request = request or self._request

    def _request(self, path, payload):
        if not self.key:
            raise MonidError("Set MONID_API_KEY on the backend.")
        req = Request(
            BASE_URL + path,
            data=json.dumps(payload).encode(),
            headers={"Authorization": "Bearer " + self.key, "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with build_opener(NoRedirect()).open(req, timeout=40) as resp:
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise MonidError("Monid response exceeds evidence size limit.")
            result = json.loads(raw)
            if not isinstance(result, dict):
                raise MonidError("Unexpected Monid response.")
            return result
        except HTTPError as exc:
            raise MonidError(f"Monid HTTP {exc.code}.") from None
        except (URLError, TimeoutError, ValueError):
            raise MonidError("Monid request failed or returned invalid JSON.") from None

    def _select(self, query, supported):
        response = self.request("/v1/discover", {"query": query, "limit": 10})
        # Semantic rankings can omit a known free endpoint. Inspect only
        # our allowlist, and reject any conflicting price before execution.
        for (provider, endpoint), expected in supported.items():
            for candidate in response.get("results", []):
                if candidate.get("provider") == provider and candidate.get("endpoint") == endpoint:
                    if not is_free(candidate.get("price")):
                        raise MonidError(f"Discovery did not confirm zero pricing for {endpoint}.")
            identity = {"provider": provider, "endpoint": endpoint}
            details = self.request("/v1/inspect", identity)
            if any(details.get(k, v) != v for k, v in identity.items()):
                raise MonidError("Inspection returned a different endpoint.")
            if not is_free(details.get("price")):
                raise MonidError(f"Inspection did not confirm zero pricing for {endpoint}.")
            schema = details.get("input", {}).get(expected, {})
            if not isinstance(schema, dict) or schema.get("type") != "object":
                raise MonidError(f"Unexpected {expected} schema for {endpoint}.")
            matches = [i + 1 for i, candidate in enumerate(response.get("results", [])) if candidate.get("provider") == provider and candidate.get("endpoint") == endpoint]
            details["_selection"] = {"discovery_rank": matches[0] if matches else None, "inspected_price": details["price"]}
            return identity, details
        raise MonidError("No approved endpoint configured.")

    def _run(self, identity, inputs, selection=None):
        result = self.request("/v1/run", {**identity, "input": inputs})
        provider = result.get("providerResponse", {})
        status = provider.get("httpStatus")
        if result.get("status") != "COMPLETED" or status != 200:
            raise MonidError(f"Evidence tool did not return a result (HTTP {status or 'unknown'}).")
        if not is_free(result.get("price")):
            raise MonidError("Monid returned unexpected pricing; no further requests made.")
        billing = result.get("billing", {})
        if not isinstance(billing, dict):
            raise MonidError("Invalid billing telemetry.")
        costs = [obj[key] for obj, key in ((billing, "reportedCost"), (result, "cost")) if key in obj]
        if not costs or any(
            not isinstance(c, dict) or type(c.get("value")) not in (int, float)
            or c["value"] != 0 or c.get("currency", "USD") != "USD" for c in costs
        ):
            raise MonidError("Unexpected or missing cost telemetry; no further requests made.")
        cost = costs[0]
        output = result.get("output")
        if not isinstance(output, dict):
            raise MonidError("Evidence tool returned no structured output.")
        return output, {
            **identity,
            "run_id": result.get("runId"),
            "price": result.get("price"),
            "reported_cost": cost,
            "completed_at": result.get("completedAt"),
            "selection": selection,
        }

    def search(self, claim):
        identity, details = self._select(
            "free TinyFish web search original source pages public data tables prices",
            {("tinyfish", "/free/search"): "queryParams"},
        )
        fields = details["input"]["queryParams"].get("properties", {})
        if "query" not in fields:
            raise MonidError("Search schema changed; unable to safely run.")
        params = {"query": claim}
        if "purpose" in fields:
            params["purpose"] = "Find primary source pages that contain HTML tables with explicit original counts or official plan prices. Prefer the publisher or service provider over articles and calculators."
        output, receipt = self._run(identity, {"queryParams": params}, details["_selection"])
        sources = []
        for item in output.get("results", []):
            if not isinstance(item, dict) or not public_url(item.get("url", "")):
                continue
            sources.append({key: item.get(key)[:1000] if isinstance(item.get(key), str) and key != "url" else item.get(key) if key == "url" else None for key in ("title", "url", "snippet", "site_name", "date")})
            if len(sources) >= 8:
                break
        return {"claim": claim, "sources": sources, "receipt": receipt}

    def fetch(self, urls):
        if not 1 <= len(urls) <= 3 or not all(public_url(url) for url in urls):
            raise MonidError("Provide one to three public HTTP(S) source URLs.")
        identity, details = self._select(
            "TinyFish free fetch full page text URLs",
            {("tinyfish", "/free/fetch"): "body"},
        )
        fields = details["input"]["body"].get("properties", {})
        if not {"urls", "format", "per_url_timeout_ms"} <= fields.keys():
            raise MonidError("Fetch schema changed; unable to safely run.")
        body = {"urls": urls, "format": "html", "per_url_timeout_ms": 15000}
        if "include_selectors" in fields:
            body["include_selectors"] = ["table"]
        output, receipt = self._run(identity, {"body": body}, details["_selection"])
        documents = []
        for item in output.get("results", []):
            if not isinstance(item, dict) or not public_url(item.get("url", "")):
                continue
            text = item.get("text")
            if not isinstance(text, str):
                continue
            documents.append({
                "url": item["url"], "final_url": item.get("final_url"),
                "title": item.get("title"), "published_date": item.get("published_date"),
                "text": text[:200000], "truncated": len(text) > 200000,
                "tables": parse_tables(text[:200000]),
            })
        for document in documents:
            if document["truncated"]:
                continue
            for table in document["tables"]:
                plans = compare_plans(table)
                if plans:
                    table["plans"] = plans
                try:
                    table["comparison"] = compare_rates(table)
                except ValueError:
                    continue
        return {"documents": documents, "errors": output.get("errors", []), "receipt": receipt}
