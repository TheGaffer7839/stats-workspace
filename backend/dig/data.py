"""The data worker: whole datasets (every country, every year) for the claim's measures, as rows.

The model names the measures and picks from the real World Bank / Our World in Data catalogues;
it never writes an indicator id from memory. Besides the measures that test the claim it picks
"companions": measures worth relating to them, so the brain can run correlations at once.
"""
from __future__ import annotations

import csv
import http.client
import io
import json
import math
import re
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, wait

from . import llm, tools

MEASURES = (
    "You choose DATASETS for a claim checker. Name up to 3 measures that directly test the claim (both sides "
    "when it compares two groups, both variables when it relates two things) and up to 2 companion measures an "
    "analyst would correlate them with. For each give search words as a statistics catalogue would title it "
    "(for example the formal indicator name and synonyms). Only country-level or long-running national "
    "statistics exist here: if the claim is about something such catalogues never hold, return an empty list. "
    "JSON: {\"measures\": [{\"measure\": str, \"words\": [str], \"role\": \"main\"|\"companion\"}], "
    "\"fred_ids\": [exact FRED series ids, only for US claims and only if certain]}.")

CHOOSE = (
    "Pick the catalogue entries that really are the wanted measures. Read titles literally: same quantity, same "
    "subgroup, right unit (a level is not a growth rate). Take both sides of a comparison from the same provider. "
    "Prefer one entry per measure and leave a measure out when nothing fits. "
    "JSON: {\"pick\": [{\"n\": entry number, \"measure\": str, \"role\": \"main\"|\"companion\"}]} (at most 5).")


def _shortlist(names: dict[str, str], words: list[str], limit: int = 10) -> list[str]:
    """Catalogue ids whose titles share the rarest words with the request."""
    tokens = {k: tools._words(v) for k, v in names.items()}
    common = Counter(w for t in tokens.values() for w in t)
    total = len(tokens) or 1
    want = set().union(*(tools._words(w) for w in words)) if words else set()
    score = {k: sum(math.log(total / common[w]) for w in want & t) - 0.15 * len(t - want) for k, t in tokens.items() if want & t}
    return sorted(score, key=lambda k: -score[k])[:limit]


def _doc(title: str, url: str, columns: list[str], rows: list[list], role: str, provider: str) -> dict:
    return {"title": title, "url": url, "columns": columns, "rows": rows, "role": role, "provider": provider}


_REAL: set[str] = set()


def _countries() -> set[str]:
    """ISO3 codes of real countries, so World Bank regions and income groups never count as places."""
    if not _REAL:
        data = json.loads(tools._cached_get("wb_countries.json", "https://api.worldbank.org/v2/country?format=json&per_page=400"))
        _REAL.update(c["id"] for c in data[1] if (c.get("region") or {}).get("id") != "NA")
    return _REAL


def _dataset(name: str, url: str) -> bytes:
    """A whole dataset, kept on disk for a day. These servers stall now and then, so one quick second try."""
    f = tools.CACHE / ("data_" + re.sub(r"[^A-Za-z0-9_.-]", "_", name))
    if f.exists() and time.time() - f.stat().st_mtime < 86400:
        return f.read_bytes()
    try:
        data = tools._get(url, 12, 12_000_000)
    except (OSError, http.client.HTTPException):
        data = tools._get(url, 18, 12_000_000)
    if data[:1] in (b"[", b"{", b"E"):    # JSON, or a CSV starting "Entity": never keep an error page
        tools.CACHE.mkdir(parents=True, exist_ok=True)
        part = f.with_name(f"{f.name}.{threading.get_ident()}")
        part.write_bytes(data)
        part.replace(f)
    return data


def worldbank(ind: str, name: str, role: str) -> list[dict]:
    raw = _dataset(f"wb_{ind}", f"https://api.worldbank.org/v2/country/all/indicator/{ind}?format=json&per_page=20000&date=1960:2030")
    real = _countries()
    rows = [[d["country"]["value"], str(d["date"]), repr(float(d["value"]))] for d in json.loads(raw)[1] or []
            if d.get("value") is not None and (d.get("countryiso3code") in real or d.get("countryiso3code") == "WLD")]
    return [_doc(f"World Bank: {name}", f"https://data.worldbank.org/indicator/{ind}", ["place", "year", name], rows, role, "World Bank")] if len(rows) > 2 else []


def _owid_columns(slug: str, url: str, heads: list[str]) -> list[tuple[str, dict]]:
    """What each value column really measures, with its unit.

    OWID's CSV headers are bare ("Solar"): the same word is a share (%) in one chart, generation (TWh) in
    another and capacity (GW) in a third. A bare "Solar" once let 135.5 GW of capacity be read as a 135.5%
    share. The chart's metadata names the quantity and unit, so the column is labelled from it.
    """
    try:
        meta = json.loads(_dataset(f"owid_{slug}.metadata.json", url + ".metadata.json")).get("columns") or {}
    except Exception:  # noqa: BLE001 - no metadata: keep the bare headers
        meta = {}
    cols = list(meta.items())
    out = []
    for j, h in enumerate(heads):
        m = meta.get(h)
        if m is None and len(cols) == len(heads):
            key, cand = cols[j]
            # metadata lists columns in CSV order; still check it is the same thing before trusting the position
            stem = re.sub(r"[^a-z]", "", h.lower())[:5]
            if stem and stem in re.sub(r"[^a-z]", "", (key + str(cand.get("titleShort") or "")).lower()):
                m = cand
        if m is None:
            hits = [v for k, v in cols if h.lower() in k.lower() or h.lower() in str(v.get("titleShort") or "").lower()]
            m = hits[0] if len(hits) == 1 else None
        if not isinstance(m, dict):
            out.append((h, {}))
            continue
        title = str(m.get("titleShort") or h).strip()
        unit = str(m.get("shortUnit") or m.get("unit") or "").strip()
        out.append((f"{title} ({unit})" if unit and unit.lower() not in title.lower() else title, m))
    return out


def owid(slug: str, role: str, claim: str = "") -> list[dict]:
    url = f"https://ourworldindata.org/grapher/{slug}"
    table = list(csv.reader(io.StringIO(_dataset(f"owid_{slug}", url + ".csv").decode("utf-8", "ignore"))))
    head, body = table[0], table[1:]
    if len(head) < 4 or head[0] != "Entity" or head[2] not in ("Year", "Day"):
        return []
    names = _owid_columns(slug, url, head[3:])
    # Wide charts hold one column per source or group ("Coal, Gas, ..., Solar"): keep the ones the claim is
    # about, not simply the first few, or a solar question gets coal, gas and hydro.
    want = tools._words(claim) if claim else set()
    order = sorted(range(3, len(head)), key=lambda i: -len(want & tools._words(head[i] + " " + names[i - 3][0])))
    out = []
    for i in order[:4]:
        name, meta = names[i - 3]
        rows = []
        for r in body:
            # A country has a plain ISO code; OWID's own aggregates carry OWID_ codes or none.
            if len(r) > i and r[i] and (r[0] == "World" or (r[1] and not r[1].startswith("OWID_"))):
                try:
                    rows.append([r[0], r[2], repr(float(r[i]))])
                except ValueError:
                    break
        # A share of a whole can't pass 100%: such a column is mislabelled upstream, so it never becomes evidence.
        if str(meta.get("unit") or "").strip() == "%" and "share" in name.lower() and any(float(r[2]) > 100.5 for r in rows):
            continue
        if len(rows) > 2:
            out.append(_doc(f"Our World in Data: {name}", url, ["place", "year", name], rows, role, "Our World in Data"))
    return out[:3]


def fred(sid: str) -> list[dict]:
    found = tools.fred(sid)
    if not found:
        return []
    raw = tools._get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={re.sub(r'[^A-Za-z0-9_]', '', sid)}").decode("utf-8", "ignore")
    rows = [["United States", r[0], r[1]] for r in csv.reader(io.StringIO(raw)) if len(r) > 1 and re.match(r"\d{4}-", r[0]) and r[1] not in ("", ".")]
    return [_doc(f"FRED: {sid}", f"https://fred.stlouisfed.org/series/{sid}", ["place", "year", sid], rows, "main", "FRED")]


def collect(claim: str, reading: dict, timeout: float = 45) -> tuple[list[dict], str]:
    """(datasets, what happened). An empty list is normal: most everyday claims have no country dataset."""
    asked = llm.ask(MEASURES, {"claim": claim, "breakpoint_reading": reading}, 700, 25)
    wanted = [m for m in asked.get("measures") or [] if isinstance(m, dict)][:5]
    sids = [s for s in asked.get("fred_ids") or [] if isinstance(s, str)][:3]
    entries: list[tuple[str, str, str]] = []
    if wanted:
        wb, slugs = tools.wb_catalogue(), {s: s.replace("-", " ") for s in tools.owid_catalogue()}
        for m in wanted:
            words = [str(m.get("measure") or "")] + [str(w) for w in m.get("words") or []]
            entries += [("wb", k, wb[k]) for k in _shortlist(wb, words, 9)] + [("owid", k, slugs[k]) for k in _shortlist(slugs, words, 7)]
        entries = list(dict.fromkeys(entries))[:60]
    jobs_for = []
    if entries:
        picked = llm.ask(CHOOSE, {"claim": claim, "wanted": wanted, "entries": [
            {"n": i, "provider": {"wb": "World Bank", "owid": "Our World in Data"}[p], "title": t} for i, (p, _, t) in enumerate(entries)]}, 500, 25)
        seen = set()
        for c in picked.get("pick") or []:
            i = c.get("n") if isinstance(c, dict) else None
            if isinstance(i, int) and 0 <= i < len(entries) and i not in seen:
                seen.add(i)
                provider, key, title = entries[i]
                role = "companion" if c.get("role") == "companion" else "main"
                jobs_for.append((worldbank, (key, title, role)) if provider == "wb" else (owid, (key, role, claim)))
    jobs_for = jobs_for[:5] + [(fred, (s,)) for s in sids]
    if not jobs_for:
        return [], "no country or national dataset fits this claim"
    pool = ThreadPoolExecutor(5)
    try:
        jobs = [pool.submit(fn, *args) for fn, args in jobs_for]
        done, _ = wait(jobs, timeout=timeout)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    out, failed = [], []
    for j, (_, args) in zip(jobs, jobs_for):
        if j in done and j.exception() is None:
            out += j.result()
        else:
            failed.append(f"{args[0]}: " + (type(j.exception()).__name__ if j in done else "out of time"))
    return out, f"{len(out)} datasets loaded" + (f", {len(failed)} failed ({'; '.join(failed)})" if failed else "")
