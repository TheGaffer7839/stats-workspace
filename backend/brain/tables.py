"""HTML tables as plain rows of cell text (standard library only). Used to read whole series from a page."""
from __future__ import annotations

from brain.markdown_numbers import unescape_numbers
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
                               "cls": a.get("class") or "", "carry": {}, "heads": []})
        elif not self.stack:
            return
        elif tag == "caption":
            self.stack[-1]["in_caption"] = True
        elif tag == "tr":
            self.stack[-1]["row"] = []
            self.stack[-1]["all_th"] = True
        elif tag in ("td", "th"):
            self.cell = []
            try:
                self.span = max(1, min(int(a.get("colspan") or 1), 20))
            except ValueError:
                self.span = 1
            try:
                self.rspan = max(1, min(int(a.get("rowspan") or 1), 50))
            except ValueError:
                self.rspan = 1
            if tag == "td":
                self.stack[-1]["all_th"] = False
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
            text = re.sub(r"\s+", " ", unescape_numbers("".join(self.cell))).strip()
            text = re.sub(r"\[\s*(\d+|[a-z]|note \d+|citation needed)\s*\]", "", text, flags=re.I).strip()
            if t["row"] is not None:
                self._fill(t)
                start = len(t["row"])
                t["row"] += [text] * self.span
                if self.rspan > 1:   # a cell spanning rows below fills the same columns there
                    for c in range(start, start + self.span):
                        t["carry"][c] = (text, self.rspan - 1)
            self.cell = None
        elif tag == "tr":
            t = self.stack[-1]
            if t["row"] is not None:
                self._fill(t, end=True)
            if t["row"]:
                t["rows"].append(t["row"])
                t["heads"].append(bool(t.get("all_th")))
            t["row"] = None
        elif tag == "table":
            t = self.stack.pop()
            if "navbox" not in t["cls"] and "metadata" not in t["cls"] and len(t["rows"]) >= 3:
                self.tables.append({"caption": t["caption"].strip(), "rows": t["rows"], "heads": t["heads"]})

    @staticmethod
    def _fill(t, end: bool = False):
        """Put in the cells that a rowspan above carries into this row."""
        while True:
            c = len(t["row"])
            if c in t["carry"]:
                text, left = t["carry"].pop(c)
                t["row"].append(text)
                if left > 1:
                    t["carry"][c] = (text, left - 1)
            elif end and t["carry"] and max(t["carry"]) > c:
                t["row"].append("")
            else:
                return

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
        heads = t.get("heads") or []
        n = 1
        while n < min(len(heads), 3) and heads[n] and heads[n - 1]:
            n += 1   # header rows stacked on top of each other ("Life expectancy" over "Female", "Male")
        header, body = rows[0], rows[n:]
        if n > 1:
            header = []
            for i in range(width):
                parts = []
                for r in rows[:n]:
                    if r[i] and r[i] not in parts:
                        parts.append(r[i])
                header.append(" · ".join(parts))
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
    text = unescape_numbers(cell or "").replace("−", "-").replace(" ", " ")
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
    return value * _scale(text[m.end():m.end() + 14])


# Bare "m"/"k" are left out on purpose: "443 m" is metres, not millions.
SCALES = (("trillion", 1e12), ("billion", 1e9), ("million", 1e6), ("thousand", 1e3),
          ("tn", 1e12), ("bn", 1e9), ("mn", 1e6))


def _scale(rest: str) -> float:
    rest = rest.lower().lstrip()
    for word, k in SCALES:
        if rest.startswith(word) and (len(word) > 3 or not rest[len(word):len(word) + 1].isalpha()):
            return k
    return 1.0


RANGE = re.compile(r"(?:between\s+)?(-?\d[\d,]*(?:\.\d+)?)\s*(?:–|—|-|to|and)\s*(-?\d[\d,]*(?:\.\d+)?)")


def range_of(cell: str) -> tuple[float, float] | None:
    """"between 17 and 21 million", "17–21 million", "17 to 21m" → (17e6, 21e6). The scale after the second number
    applies to both. Years ("2010–2020") are not ranges of a value."""
    text = unescape_numbers(cell or "").replace("−", "-").replace(" ", " ")
    m = RANGE.search(text)
    if not m or not re.fullmatch(r"[A-Za-z~≈\s.,:]{0,30}", text[:m.start()]):
        return None
    try:
        a, b = (float(x.replace(",", "")) for x in m.groups())
    except ValueError:
        return None
    yearish = 1600 <= a <= 2199 and a.is_integer() and "," not in m.group(1)
    if yearish and (1600 <= b <= 2199 or b < 100):      # "2010–2020", "2019–20" are periods
        return None
    k = _scale(text[m.end():m.end() + 14])
    lo, hi = sorted((a * k, b * k))
    return (lo, hi) if hi > lo else None


def _wide(t: dict) -> dict | None:
    """A table with years across the top (one row per series) turned into one row per year."""
    years = [year_of(c) for c in t["columns"]]
    if sum(y is not None for y in years) < 3:
        return None
    keep = [i for i, y in enumerate(years) if y is not None]
    names = [r[0] or f"row{k + 1}" for k, r in enumerate(t["rows"])]
    rows = [[t["columns"][i]] + [r[i] if i < len(r) else "" for r in t["rows"]] for i in keep]
    return {"caption": t["caption"], "columns": [t["columns"][0] or "Year"] + names, "rows": rows}


def series_tables(docs: list[dict]) -> list[tuple[int, int, dict]]:
    """Tables that look like a series: a column of years and at least one numeric column
    (wide tables with years across the top are turned round first)."""
    out = []
    for i, d in enumerate(docs):
        for j, t in enumerate(d.get("tables") or []):
            t = _wide(t) or t
            cols = list(zip(*t["rows"]))
            has_time = any(sum(year_of(c) is not None for c in col) >= max(3, len(col) // 2) for col in cols)
            has_num = sum(sum(number_of(c) is not None for c in col) >= max(3, len(col) // 2) for col in cols) >= 1 + has_time
            if has_time and has_num:
                out.append((i, j, t))
    return out
