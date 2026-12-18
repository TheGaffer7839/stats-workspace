"""Parse simple source HTML tables, preserving cells without inferential interpretation."""
from html.parser import HTMLParser


class TableParser(HTMLParser):
    def __init__(self, *, require_header=False):
        super().__init__(convert_charrefs=True)
        self.require_header = require_header
        self.tables = []
        self.table = None
        self.row = None
        self.cell = None
        self.depth = 0
        self.complex = False
        self.complex_rows = []

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.depth += 1
            if self.depth == 1:
                self.table = []
                self.complex = False
                self.complex_rows = []
                self.nested = False
                self.first_row_header = False
                self.presentation = (dict(attrs).get("role") or "").lower() in {"presentation", "none"}
            else:
                self.complex = True
                self.nested = True
        elif self.depth == 1 and tag == "tr":
            self.row = []
            self.row_complex = False
            self.row_header = True
        elif self.depth == 1 and tag in {"td", "th"} and self.row is not None:
            if tag != "th":
                self.row_header = False
            # A year header may span the count and its displayed rate.
            self.paired = self.table == [] and bool(self.row) and dict(attrs).get("colspan") == "2"
            if any((k == "rowspan" or (k == "colspan" and not self.paired)) and v != "1" for k, v in attrs):
                self.complex = True
            if any(k in {"rowspan", "colspan"} and v != "1" for k, v in attrs):
                self.row_complex = True
            self.cell = []

    def handle_data(self, data):
        if self.depth == 1 and self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if self.depth == 1 and tag in {"td", "th"} and self.cell is not None:
            if self.row is not None:
                self.row.append(" ".join("".join(self.cell).split()))
                if self.paired:
                    self.row.append("")
            self.cell = None
        elif self.depth == 1 and tag == "tr" and self.row is not None:
            if self.table is not None and self.row:
                if not self.table:
                    self.first_row_header = self.row_header
                if self.row_complex:
                    self.complex_rows.append(len(self.table))
                self.table.append(self.row)
            self.row = None
        elif tag == "table" and self.depth:
            self.depth -= 1
            if self.depth == 0:
                if self.table and (not self.require_header or (self.first_row_header and not self.presentation)):
                    rectangular = len({len(row) for row in self.table}) == 1
                    self.tables.append({"rows": self.table, "simple": rectangular and not self.complex})
                    if self.complex_rows:
                        self.tables[-1]["complex_rows"] = self.complex_rows
                    if self.nested:
                        self.tables[-1]["nested"] = True
                self.table = None
                self.row = None
                self.cell = None


def parse_tables(html, *, require_header=False):
    parser = TableParser(require_header=require_header)
    parser.feed(html)
    parser.close()
    return parser.tables
