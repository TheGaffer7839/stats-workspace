"""Bounded, server-issued evidence previews. Never accept client-supplied rows
or receipts as live evidence. Only a confirmed preview becomes a dataset."""
import csv
import io
import time
from threading import Lock
from uuid import uuid4
from urllib.parse import urlsplit

from .monid import public_url

MAX_ROWS = 500
MAX_COLS = 24
MAX_CELL = 600


def validated_rows(rows):
    if not isinstance(rows, list) or not 2 <= len(rows) <= MAX_ROWS + 1:
        return None
    if not isinstance(rows[0], list) or not 2 <= len(rows[0]) <= MAX_COLS:
        return None
    n = len(rows[0])
    if any(not isinstance(row, list) or len(row) != n or any(not isinstance(cell, str) or len(cell) > MAX_CELL or '\x00' in cell for cell in row) for row in rows):
        return None
    header = [s.strip().casefold() for s in rows[0]]
    if any(not s for s in header) or len(set(header)) != n:
        return None
    if any(not any(cell.strip() for cell in row) for row in rows[1:]):
        return None
    return rows


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    csv.writer(stream, lineterminator="\n").writerows(rows)
    return stream.getvalue().encode("utf-8")


def tables_for(document):
    if document.get("truncated"):
        return []
    result = []
    for index, table in enumerate(document.get("tables", []), 1):
        if table.get("simple") and not table.get("nested") and not table.get("complex_rows"):
            rows = validated_rows(table.get("rows"))
            if rows:
                result.append((str(index), rows, "HTML table"))
    # Some providers return a CSV URL's literal body. Accept only complete,
    # rectangular CSV text; never guess delimiters or reconstruct rows from prose.
    if not result and urlsplit(document.get("url", "")).path.lower().endswith(".csv"):
        try:
            text = document.get("text", "")
            if text.lstrip().startswith("<"):
                return []
            rows = validated_rows(list(csv.reader(io.StringIO(text), strict=True)))
            if rows:
                result.append(("csv", rows, "CSV"))
        except (csv.Error, TypeError):
            pass
    return result[:8]


class Discovery:
    def __init__(self, monid, *, clock=time.monotonic):
        self.monid = monid
        self.clock = clock
        self.lock = Lock()
        self.searches = {}
        self.previews = {}

    def _put(self, cache, value, maximum):
        with self.lock:
            now = self.clock()
            for key, (created, _) in list(cache.items()):
                if now - created > 900:
                    del cache[key]
            while len(cache) >= maximum:
                cache.pop(next(iter(cache)))
            key = uuid4().hex
            cache[key] = (now, value)
            return key

    def _get(self, cache, key):
        with self.lock:
            item = cache.get(key)
            if item is None or self.clock() - item[0] > 900:
                raise LookupError("Evidence preview expired; search again.")
            return item[1]

    def search(self, question):
        reply = self.monid.search(question, purpose="datasets")
        sources = []
        for source in reply.get("sources", []):
            if not public_url(source.get("url")) or any(s["url"] == source["url"] for s in sources):
                continue
            sources.append(source)
        sources = sources[:8]
        value = {"question": question, "sources": sources, "receipt": reply["receipt"]}
        return {**value, "search_id": self._put(self.searches, value, 32)}

    def preview(self, search_id, index):
        search = self._get(self.searches, search_id)
        if not 0 <= index < len(search["sources"]):
            raise LookupError("Source not found in this search.")
        src = search["sources"][index]
        fetched = self.monid.fetch([src["url"]], dataset=True)
        receipt = fetched["receipt"]
        previews = []
        for doc in fetched.get("documents", []):
            if doc.get("url") != src["url"]:
                continue
            url = doc.get("final_url") or src["url"]
            if not public_url(url):
                continue
            for table, rows, kind in tables_for(doc):
                provenance = {"url": url, "title": str(doc.get("title") or src.get("title") or url)[:300],
                              "table": table, "format": kind, "receipts": [search["receipt"], receipt]}
                data = {"rows": rows, "meta": provenance, "question": search["question"]}
                key = self._put(self.previews, data, 48)
                previews.append({"preview_id": key, "columns": rows[0], "sample": rows[1:7],
                                 "n": len(rows)-1, "table": table, "format": kind, "url": url})
        return {"previews": previews, "receipt": receipt, "title": src.get("title"), "url": src["url"]}

    def get(self, preview_id):
        return self._get(self.previews, preview_id)
