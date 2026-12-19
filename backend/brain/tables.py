"""HTML tables as plain rows of cell text (standard library only). Used to read whole series from a page."""
from __future__ import annotations

import html as htmllib
import re
from html.parser import HTMLParser


class _Tables(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables: list[dict] = []
        self.stack: list[dict] = []          # nested tables
        self.cell: list[str] | None = None
        self.skip = 0                        # inside <sup>, <style>, <script>

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("sup", "style", "script"):
            self.skip += 1
        elif tag == "table":
            self.stack.append({"rows": [], "caption": "", "row": None, "in_caption": False,
                               "cls": a.get("class") or ""})
        elif not self.stack:
            return
        elif tag == "caption":
            self.stack[-1]["in_caption"] = True
        elif tag == "tr":
            self.stack[-1]["row"] = []
        elif tag in ("td", "th"):
            self.cell = []
            try:
                self.span = max(1, min(int(a.get("colspan") or 1), 20))
            except ValueError:
                self.span = 1
        elif tag == "br" and self.cell is not None:
            self.cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("sup", "style", "script"):
            self.skip = max(0, self.skip - 1)
        elif not self.stack:
            return
        elif tag == "caption":
            self.stack[-1]["in_caption"] = False
        elif tag in ("td", "th") and self.cell is not None:
            t = self.stack[-1]
            text = re.sub(r"\s+", " ", "".join(self.cell)).strip()
            text = re.sub(r"\[\s*(\d+|[a-z]|note \d+|citation needed)\s*\]", "", text, flags=re.I).strip()
            if t["row"] is not None:
                t["row"] += [text] * self.span
            self.cell = None
        elif tag == "tr":
            t = self.stack[-1]
            if t["row"]:
                t["rows"].append(t["row"])
            t["row"] = None
        elif tag == "table":
            t = self.stack.pop()
            if "navbox" not in t["cls"] and "metadata" not in t["cls"] and len(t["rows"]) >= 3:
                self.tables.append({"caption": t["caption"].strip(), "rows": t["rows"]})

    def handle_data(self, data):
        if self.skip or not self.stack:
            return
        if self.cell is not None:
            self.cell.append(data)
        elif self.stack[-1]["in_caption"]:
            self.stack[-1]["caption"] += data


def tables(html: str, limit: int = 15) -> list[dict]:
    """[{caption, columns, rows}] with the first row as header, longest first rows padded."""
    p = _Tables()
    try:
        p.feed(html[:2_000_000])
    except Exception:
        return []
    out = []
    for t in p.tables:
        rows = t["rows"]
        width = max(len(r) for r in rows)
        rows = [r + [""] * (width - len(r)) for r in rows]
        header, body = rows[0], rows[1:]
        if len(body) < 2:
            continue
        cols = [c or f"col{i + 1}" for i, c in enumerate(header)]
        out.append({"caption": htmllib.unescape(t["caption"])[:160], "columns": cols, "rows": body[:400]})
    return out[:limit]


YEAR = re.compile(r"(?<!\d)(1[6-9]\d\d|20\d\d|21\d\d)(?!\d)")
NUM = re.compile(r"[-−]?\d[\d,\s ]*(?:\.\d+)?")


def year_of(cell: str) -> int | None:
    m = YEAR.search(cell or "")
    return int(m.group(1)) if m else None


def number_of(cell: str) -> float | None:
    """The leading number in a cell ("38,263,303", "1.2 million", "−0.5%"); None if there is none."""
    text = (cell or "").replace("−", "-").replace(" ", " ")
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", text)
    if not m:
        return None
    raw = m.group(0)
    if re.fullmatch(r"-?\d+,\d{1,2}", raw):          # decimal comma ("8,7 millions")
        raw = raw.replace(",", ".")
    try:
        value = float(raw.replace(",", ""))
    except ValueError:
        return None
    rest = text[m.end():m.end() + 12].lower()
    for word, k in (("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3)):
        if rest.strip().startswith(word):
            value *= k
    return value


def series_tables(docs: list[dict]) -> list[tuple[int, int, dict]]:
    """Tables that look like a series: a column of years and at least one numeric column."""
    out = []
    for i, d in enumerate(docs):
        for j, t in enumerate(d.get("tables") or []):
            cols = list(zip(*t["rows"]))
            has_time = any(sum(year_of(c) is not None for c in col) >= max(3, len(col) // 2) for col in cols)
            has_num = sum(sum(number_of(c) is not None for c in col) >= max(3, len(col) // 2) for col in cols) >= 2
            if has_time and has_num:
                out.append((i, j, t))
    return out
