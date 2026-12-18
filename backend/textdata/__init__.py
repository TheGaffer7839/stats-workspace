"""Plain-text data entry: the model copies cells, Python reads the numbers."""

import io
import re
from typing import Literal
from uuid import uuid4

import pandas as pd
from pydantic import Field

from contract import Model
from llm.client import structured
from textdata.units import fmt, resolve

MAX_TEXT = 5000
EXTRACT_MAX_TOKENS = 1500


class TextRequest(Model):
    text: str = Field(min_length=1, max_length=MAX_TEXT)
    session_id: str | None = None


class Column(Model):
    name: str = Field(min_length=1, max_length=40)
    kind: Literal["category", "quantity", "text"]


class Extraction(Model):
    columns: list[Column] = Field(max_length=12)
    rows: list[dict[str, str | None]] = Field(max_length=500)


EXTRACT_INSTRUCTION = (
    "Turn the user's text into a table. Return columns (snake_case names; kind is "
    "category for labels such as days or names, quantity for anything measured or "
    "counted, text otherwise) and rows mapping every column name to a cell. "
    "Copy each cell exactly as written in the text, e.g. '1h30', 'nothing', '2 hours'. "
    "Never convert units, compute, correct typos, normalize or fill gaps: use null when "
    "the text gives no value. If the text holds no data, return empty columns and rows."
)


def squash(s):
    return re.sub(r"\s+", " ", s.strip().lower())


def snake(name):
    name = re.sub(r"[^a-z0-9]+", "_", name.strip().lower()).strip("_")
    return name or "column"


def uncovered_numbers(text, cells):
    """Numbers in the text that no extracted cell accounts for."""
    plain = squash(text)
    mask = [False] * len(plain)
    for cell in cells:
        c = squash(cell)
        if not c:
            continue
        for m in re.finditer(re.escape(c), plain):
            for k in range(m.start(), m.end()):
                mask[k] = True
    missed = []
    for m in re.finditer(r"\d+(?:[.,:]\d+)?", plain):
        if not all(mask[m.start():m.end()]):
            missed.append(m.group())
    return missed


def build_preview(text, extraction):
    """Verify the model's cells against the text and parse every quantity."""
    plain = squash(text)
    columns, issues, conversions = [], [], []
    seen = set()
    for col in extraction.columns:
        name = snake(col.name)
        base, k = name, 2
        while name in seen:
            name, k = f"{base}_{k}", k + 1
        seen.add(name)
        columns.append((col, name))
    raw_rows = []
    for i, row in enumerate(extraction.rows):
        clean = {}
        for col, name in columns:
            cell = row.get(col.name)
            if isinstance(cell, str) and cell.strip() and squash(cell) not in plain:
                issues.append({"row": i, "column": name, "raw": cell,
                               "reason": "the model returned a value that is not in your text; removed"})
                cell = None
            clean[name] = cell.strip() if isinstance(cell, str) and cell.strip() else None
        extra = set(row) - {c.name for c, _ in columns}
        if extra:
            issues.append({"row": i, "reason": f"ignored cells for unknown columns {sorted(extra)}"})
        raw_rows.append(clean)
    out_cols, table = [], [{} for _ in raw_rows]
    for col, name in columns:
        cells = [r[name] for r in raw_rows]
        if col.kind == "quantity":
            values, unit, conv, iss = resolve(cells)
            final = name if unit is None or name.endswith("_" + unit) else f"{name}_{unit}"
            if final in {c["name"] for c in out_cols} | {n for _, n in columns if n != name}:
                final = name
            for c in conv:
                conversions.append({**c, "column": final})
            for x in iss:
                issues.append({**x, "column": final})
            readable = sum(v is not None for v in values)
            if cells and not readable:
                issues.append({"column": final, "reason": "no readable numbers in this column"})
            for t, v in zip(table, values):
                t[final] = v
            out_cols.append({"name": final, "source": name, "kind": "quantity",
                             "unit": unit, "n_readable": readable})
        else:
            for t, c in zip(table, cells):
                t[name] = c
            out_cols.append({"name": name, "source": name, "kind": col.kind, "unit": None})
    for n in uncovered_numbers(text, [c for r in raw_rows for c in r.values() if c]):
        issues.append({"raw": n, "reason": f"'{n}' appears in your text but is not in the table"})
    numeric = any(c["kind"] == "quantity" and c["n_readable"] for c in out_cols)
    status = "unreadable" if not table or not numeric else "needs_review" if issues else "ok"
    if status == "unreadable":
        issues.append({"reason": "no measurable values found; nothing to analyse"})
    return {
        "columns": out_cols,
        "rows": table,
        "conversions": conversions,
        "issues": issues,
        "status": status,
    }


def extract(client, text):
    return structured(
        client, Extraction, EXTRACT_INSTRUCTION, {"text": text}, EXTRACT_MAX_TOKENS
    )


def make_preview(client, body):
    preview = build_preview(body.text, extract(client, body.text))
    return {"preview_id": uuid4().hex, "text": body.text,
            "session_id": body.session_id, **preview}


def to_csv(preview):
    names = [c["name"] for c in preview["columns"]]
    df = pd.DataFrame(preview["rows"], columns=names)
    buf = io.StringIO()
    df.to_csv(buf, index=False, float_format=lambda x: fmt(x))
    return buf.getvalue().encode()


def units(preview):
    return {c["name"]: c["unit"] for c in preview["columns"] if c.get("unit")}
