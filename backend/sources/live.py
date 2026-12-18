"""Shared catalogue registration and bounded, injectable reads of public tables."""

import csv
import io
import json
import time
import zipfile
from datetime import UTC, datetime
from functools import wraps
from threading import Lock
from urllib.error import URLError
from urllib.request import Request, urlopen

from pydantic import BaseModel, ConfigDict

from . import Entry, FetchResult, SourceFetchError, _guard_rows, default_http_get

EXTRA = []
CREDITS = {}
AGENT = "Breakpoint/1.0 (https://github.com/TheGaffer7839/stats-workspace)"
_music_lock = Lock()
_last_music = 0.0
_market_lock = Lock()
_market = None
_market_time = 0.0


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


def register(
    key,
    title,
    domain,
    description,
    shape,
    labels,
    quantities,
    primary,
    example,
    params,
    publisher,
    url,
    license,
    minimum=1,
    refresh="On request",
):
    """Keep public schema, returned columns, units and receipts in lockstep."""
    if shape == "entities":
        shape = "entities with attributes"
    credit = {
        "publisher": publisher,
        "url": url,
        "license": license,
        "refresh": refresh,
        "attribution": f"{publisher} — {url}. Selected and tabulated by Breakpoint.",
    }
    CREDITS[key] = credit
    columns = labels.split() + list(quantities)
    schema = [
        {
            "name": c,
            "kind": "quantity" if c in quantities else "category",
            "unit": quantities.get(c),
        }
        for c in columns
    ]

    def decorator(read):
        @wraps(read)
        def fetch(raw, http):
            args = params.model_validate(raw)
            try:
                rows, newest, meta = read(args, http)
                _guard_rows(rows, title)
                if any(len(row) != len(columns) for row in rows):
                    raise SourceFetchError("Unexpected column count.")
            except (
                ValueError,
                IndexError,
                KeyError,
                TypeError,
                AttributeError,
                csv.Error,
                zipfile.BadZipFile,
            ) as exc:
                raise SourceFetchError(
                    f"{title}: upstream format changed or incomplete."
                ) from exc
            return FetchResult(
                columns,
                rows,
                quantities,
                dict(
                    meta,
                    shape=shape,
                    newest=newest,
                    attribution=credit["attribution"],
                    fetched_at=datetime.now(UTC).isoformat(),
                ),
                credit,
            )

        EXTRA.append(
            Entry(
                key,
                title,
                domain,
                "live",
                description,
                schema,
                {"numeric": primary, "group": None, "outcome": None},
                {
                    "min_rows": minimum,
                    "note": f"At least {minimum} reported rows. {description}",
                },
                example,
                params,
                fetch,
                shape,
            )
        )
        return fetch

    return decorator


def get(http, url, *, text=False, binary=False, limit=8_000_000, prefix=False):
    if http is not default_http_get:
        status, body = http(url)
        if status != 200 or body is None:
            raise SourceFetchError(f"Source returned HTTP {status}.")
        return body
    global _market, _market_time
    # One fixed top-20 request shared between visitors; avoid bursts on the keyless plan.
    if url.startswith("https://api.coingecko.com/"):
        with _market_lock:
            if _market is None or time.monotonic() - _market_time > 120:
                _market = _retry(url, text, binary, limit, prefix)
                _market_time = time.monotonic()
            return _market
    return _retry(url, text, binary, limit, prefix)


def _retry(url, text, binary, limit, prefix):
    for attempt in range(2):
        try:
            return _read(url, text, binary, limit, prefix)
        except URLError as exc:
            if (
                attempt
                or not url.startswith("https://musicbrainz.org/")
                or getattr(exc, "code", 0) != 503
            ):
                raise SourceFetchError(
                    f"Public source unavailable ({getattr(exc, 'code', 'network error')})."
                ) from exc
            time.sleep(2)


def _read(url, text, binary, limit, prefix):
    global _last_music
    try:
        if url.startswith("https://musicbrainz.org/"):
            with _music_lock:
                time.sleep(max(0, 1.1 - (time.monotonic() - _last_music)))
                _last_music = time.monotonic()
        with urlopen(
            Request(url, headers={"User-Agent": AGENT}), timeout=25
        ) as response:
            raw = response.read(limit + 1)
        if len(raw) > limit:
            if not prefix:
                raise SourceFetchError("Source exceeds the download limit.")
            raw = raw.rsplit(b"\n", 1)[0]
        if binary:
            return raw
        return raw.decode("utf-8-sig") if text else json.loads(raw)
    except URLError:
        raise
    except (OSError, ValueError) as exc:
        raise SourceFetchError(
            f"Public source unavailable ({getattr(exc, 'code', 'invalid or timed out')})."
        ) from exc


def records(http, url, **kw):
    return csv.DictReader(io.StringIO(get(http, url, text=True, **kw)))


def numbers(names, unit="count"):
    return dict.fromkeys(names.split(), unit)
