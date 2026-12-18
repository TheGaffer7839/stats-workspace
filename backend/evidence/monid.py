"""Monid evidence adapters. No model-generated URLs, prices or statistics are trusted."""

import json
import ipaddress
import os
import time
from copy import deepcopy
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, HTTPRedirectHandler, build_opener
from .tables import parse_tables
from .comparison import compare_rates
from .plans import compare_plans
from .prices import money_mentions, product_price_mentions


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
    if not isinstance(value, str):
        return False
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
        self._cache = {}
        self._cache_lock = Lock()
        # Tests and custom transports always execute independently.
        self._cache_enabled = request is None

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

    def _cached(self, key):
        if not self._cache_enabled:
            return None
        with self._cache_lock:
            item = self._cache.get(key)
            if item is None or time.monotonic() - item[0] > 300:
                self._cache.pop(key, None)
                return None
            result = deepcopy(item[1])
            result["receipt"]["cache_hit"] = True
            return result

    def _remember(self, key, result):
        if self._cache_enabled:
            with self._cache_lock:
                if len(self._cache) >= 32:
                    self._cache.pop(next(iter(self._cache)))
                self._cache[key] = (time.monotonic(), deepcopy(result))
        return result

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
            details["_selection"] = {"discovery_rank": matches[0] if matches else None, "inspected_price": details["price"], "query": query, "considered": [{"provider": c.get("provider"), "endpoint": c.get("endpoint"), "free": is_free(c.get("price"))} for c in response.get("results", [])[:10] if isinstance(c, dict)]}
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

    def search(self, claim, purpose="tables"):
        cache_key = ("search", claim, purpose)
        cached = self._cached(cache_key)
        if cached is not None:
            return cached
        identity, details = self._select(
            ("free web search retail product prices and manufacturer pages for: " if purpose == "prices" else "free search public structured datasets and source tables for: " if purpose == "datasets" else "free web search primary sources for factual research: " if purpose == "research" else "free web search primary source HTML evidence tables for: ") + claim[:400],
            {("tinyfish", "/free/search"): "queryParams"},
        )
        fields = details["input"]["queryParams"].get("properties", {})
        if "query" not in fields:
            raise MonidError("Search schema changed; unable to safely run.")
        params = {"query": claim}
        if "purpose" in fields:
            params["purpose"] = ("Find official manufacturer or retailer pages showing the named product and current explicit price in the requested market. Prefer primary sellers, not reviews." if purpose == "prices" else "Find the original public source, Wikipedia tables, GitHub CSV datasets, open data portals, or official data tables. Prefer machine-readable observations relevant to the question, not opinions or unsourced summaries." if purpose == "datasets" else "Find authoritative primary or academic sources relevant to the question. Do not assume the premise is true." if purpose == "research" else "Find primary source pages that contain HTML tables with explicit original counts or official plan prices. Prefer the publisher or service provider over articles and calculators.")
        output, receipt = self._run(identity, {"queryParams": params}, details["_selection"])
        sources = []
        for item in output.get("results", []):
            if not isinstance(item, dict) or not public_url(item.get("url", "")):
                continue
            sources.append({key: item.get(key)[:1000] if isinstance(item.get(key), str) and key != "url" else item.get(key) if key == "url" else None for key in ("title", "url", "snippet", "site_name", "date")})
            if len(sources) >= 8:
                break
        return self._remember(cache_key, {"claim": claim, "sources": sources, "receipt": receipt}) if sources else {"claim": claim, "sources": sources, "receipt": receipt}

    def fetch(self, urls, *, dataset=False, prose=False):
        if not 1 <= len(urls) <= 3 or not all(public_url(url) for url in urls):
            raise MonidError("Provide one to three public HTTP(S) source URLs.")
        cache_key = ("prose-fetch" if prose else "dataset-fetch" if dataset else "fetch", tuple(urls))
        cached = self._cached(cache_key)
        if cached is not None:
            return cached
        identity, details = self._select(
            ("free fetch full HTML source passages from public source URLs: " if prose else "free fetch full HTML tables from public source URLs: ") + ", ".join(urls)[:400],
            {("tinyfish", "/free/fetch"): "body"},
        )
        fields = details["input"]["body"].get("properties", {})
        if not {"urls", "format", "per_url_timeout_ms"} <= fields.keys():
            raise MonidError("Fetch schema changed; unable to safely run.")
        body = {"urls": urls, "format": "html", "per_url_timeout_ms": 15000}
        if "include_selectors" in fields and not prose and not (dataset and any(urlsplit(url).path.lower().endswith(".csv") for url in urls)):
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
                "tables": parse_tables(text[:200000], require_header=dataset),
            })
        for document in documents:
            if dataset or prose or document["truncated"]:
                continue
            for table in document["tables"]:
                plans = compare_plans(table)
                if plans:
                    table["plans"] = plans
                try:
                    table["comparison"] = compare_rates(table)
                except ValueError:
                    continue
        result = {"documents": documents, "errors": output.get("errors", []), "receipt": receipt}
        return self._remember(cache_key, result) if documents and not result["errors"] else result

    def fetch_prices(self, urls):
        if not 1 <= len(urls) <= 3 or not all(public_url(url) for url in urls):
            raise MonidError("Provide one to three public source URLs.")
        key = ("price-fetch", tuple(urls))
        cached = self._cached(key)
        if cached is not None:
            return cached
        identity, details = self._select(
            "free fetch public page text with product price: " + ", ".join(urls)[:400],
            {("tinyfish", "/free/fetch"): "body"},
        )
        fields = details["input"]["body"].get("properties", {})
        if not {"urls", "format", "per_url_timeout_ms"} <= fields.keys():
            raise MonidError("Fetch schema changed; unable to safely run.")
        output, receipt = self._run(identity, {"body": {"urls": urls, "format": "markdown", "per_url_timeout_ms": 15000}}, details["_selection"])
        quotes = []
        for item in output.get("results", []):
            if not isinstance(item, dict) or not public_url(item.get("url", "")):
                continue
            text = item.get("text")
            if not isinstance(text, str):
                continue
            for mention in product_price_mentions(text):
                quotes.append({**mention,"url":item["url"],"title":str(item.get("title") or "")[:300],"provenance":"page","truncated":len(text)>200000})
        result = {"quotes": quotes, "errors": output.get("errors", []), "receipt": receipt}
        return self._remember(key, result) if quotes and not result["errors"] else result

    def shopping(self, query, country, confirm=False):
        """One explicitly authorized paid provider call, never automatic fallback."""
        if country not in {"us","in","gb"}:
            raise MonidError("Choose a supported shopping market.")
        key = ("shopping", query, country)
        cached = self._cached(key)
        if cached is not None and confirm:
            return cached
        query_text = "Google Shopping structured product search price retailer: " + query[:250]
        discovery = self.request("/v1/discover", {"query": query_text, "limit": 10})
        identity = {"provider":"litescrape","endpoint":"/google/shopping"}
        details = self.request("/v1/inspect", identity)
        if any(details.get(k,v)!=v for k,v in identity.items()):
            raise MonidError("Inspection returned a different shopping endpoint.")
        price=details.get("price",{})
        amount=price.get("amount",{}) if isinstance(price,dict) else {}
        value=amount.get("value") if isinstance(amount,dict) else None
        if not isinstance(price,dict) or price.get("type")!="PER_CALL" or type(value) not in (int,float) or not 0<=value<=0.002 or amount.get("currency")!="USD" or price.get("flatFee") or price.get("tiers"):
            raise MonidError("Shopping tool pricing exceeds the approved $0.002 per-call ceiling or is unverified.")
        matches=[(i+1,c) for i,c in enumerate(discovery.get("results",[])) if isinstance(c,dict) and all(c.get(k)==v for k,v in identity.items())]
        if matches and any(c.get("price")!=price for _,c in matches):
            # Compare numeric pricing, not unrelated metadata.
            candidate_price=matches[0][1].get("price",{})
            if candidate_price.get("type")!="PER_CALL" or candidate_price.get("amount")!=amount:
                raise MonidError("Catalog and inspected shopping price disagree.")
        schema=details.get("input",{})
        container=next((name for name in ("queryParams","body") if isinstance(schema.get(name),dict) and "q" in schema[name].get("properties",{})),None)
        if not container:
            raise MonidError("Shopping tool schema differs from the supported adapter.")
        fields=schema[container]["properties"]
        if "gl" not in fields:
            raise MonidError("Shopping tool does not expose a market parameter.")
        selection={"query":query_text,"discovery_rank":matches[0][0] if matches else None,"inspected_price":price,
                   "considered":[{"provider":c.get("provider"),"endpoint":c.get("endpoint"),"free":is_free(c.get("price"))} for c in discovery.get("results",[])[:10] if isinstance(c,dict)]}
        if not confirm:
            return {"quote":{**identity,"price":price,"selection":selection},"enabled":os.path.isfile("var/allow-paid-shopping-once")}
        # By default the paid route is disarmed. A local operator must explicitly
        # create a one-use marker; consume before calling upstream, even on failure.
        with self._cache_lock:
            try:
                os.unlink("var/allow-paid-shopping-once")
            except OSError:
                raise MonidError("Paid shopping is disarmed. Use free web search instead.") from None
        params={"q":query,"gl":country}
        if "num" in fields: params["num"]=10
        # This endpoint's price was checked immediately before execution. No paid fallback.
        result=self.request("/v1/run",{**identity,"input":{container:params}})
        if result.get("status")!="COMPLETED" or result.get("providerResponse",{}).get("httpStatus")!=200:
            raise MonidError("Shopping provider did not complete successfully; no retry was made.")
        billing=result.get("billing") or {}
        if not isinstance(billing,dict):
            raise MonidError("Invalid shopping billing response; paid mode remains disarmed.")
        costs=[c for c in (billing.get("reportedCost"),result.get("cost")) if c is not None]
        raw_cost=costs[0] if costs else None
        if not costs or any(not isinstance(c,dict) or type(c.get("value")) not in (float,int) or not 0<=c["value"]<=0.002 or c.get("currency","USD")!="USD" for c in costs):
            raise MonidError("Unknown or unexpected shopping cost; paid mode remains disarmed. Check Monid usage for the actual charge.")
        receipt={**identity,"run_id":result.get("runId"),"price":result.get("price"),"reported_cost":raw_cost,"completed_at":result.get("completedAt"),"selection":selection}
        output=result.get("output",{})
        rows=output.get("shopping_results",[]) if isinstance(output,dict) else []
        if not rows and isinstance(output,dict) and isinstance(output.get("data"),dict):
            rows=output["data"].get("shopping_results",[])
        offers=[]
        currency={"us":"USD","in":"INR","gb":"GBP"}[country]
        for item in rows[:30] if isinstance(rows,list) else []:
            if not isinstance(item,dict) or not isinstance(item.get("title"),str): continue
            mentions=money_mentions(str(item.get("price","")),limit=2)
            if len(mentions)!=1: continue
            m=mentions[0]
            if m["currency"] not in {currency, "DOLLAR_UNSPECIFIED" if country=="us" else currency}: continue
            url=next((item.get(k) for k in ("product_link","link","url") if public_url(item.get(k))),None)
            offers.append({**m,"currency":currency,"title":item["title"][:240],"merchant":str(item.get("source") or item.get("merchant") or "")[:120],"url":url,
                           "context":str(item.get("title"))[:240]+" · "+str(item.get("price"))[:100],"provenance":"shopping","truncated":False})
        response={"quotes":offers,"receipt":receipt,"errors":[] if offers else ["No compatible product rows returned"]}
        return self._remember(key,response)
