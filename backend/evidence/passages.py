"""Select literal passages for review, not model-generated answers."""
import re
from html.parser import HTMLParser

BLOCKS = {"p", "li", "blockquote", "h1", "h2", "h3"}
SKIP = {"script", "style", "nav", "footer", "aside", "noscript", "form", "svg", "head", "table"}
QUANTITY = re.compile(
    r"(?<![\w.])(?:[₹£€$]\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:/|per\s+)(?:mo(?:nth)?|yr|year|day|week))?"
    r"|(?:INR|USD|GBP|EUR)\s+\d[\d,]*(?:\.\d+)?"
    r"|\d+(?:\.\d+)?\s*(?:%|percent\b|percentage points\b|hours?\b|minutes?\b|months?\b|years?\b|screens?\b|GB\b|TB\b|km\b))",
    re.I,
)
STOP = set("what which who when where how why is are was were does do did the a an of in for on to and or vs versus than better more less with over past compare please".split())


class Passages(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.skip = []
        self.active = None
        self.current = []
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skip.append(tag)
        if not self.skip and tag in BLOCKS and self.active is None:
            self.active = tag
            self.current = []

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
            return
        if tag == self.active:
            value = re.sub(r"\s+", " ", "".join(self.current)).strip()
            if 35 <= len(value) <= 3000:
                self.blocks.append(value)
            self.active = None
            self.current = []

    def handle_data(self, data):
        if self.active and not self.skip:
            self.current.append(data)


def tokens(text):
    return set(re.findall(r"[^\W_]+", text.casefold())) - STOP


def quantity_matches(text, query):
    # The fixed units are useful for prices/time, but data questions also ask
    # for counts of arbitrary things. Match only literal numbers beside a
    # whole query term, without inferring or converting any quantity.
    words = sorted((w for w in query if len(w) >= 3 and not w.isdigit()), key=lambda w: (-len(w), w))
    matches = list(QUANTITY.finditer(text))
    if words:
        count = re.compile(r"(?<![\w.])[-+]?\d+(?:,\d{3})*(?:\.\d+)?\s+(?:" + "|".join(map(re.escape, words)) + r")\b", re.I)
        matches.extend(count.finditer(text))
    return sorted(matches, key=lambda m: (m.start(), -(m.end() - m.start())))


def passages(text, question):
    parser = Passages()
    parser.feed(text)
    parser.close()
    blocks = parser.blocks
    if not blocks and not re.search(r"<[a-zA-Z/]", text):
        blocks = [" ".join(line.split()) for line in text.splitlines() if 35 <= len(line.strip()) <= 3000]
    query = tokens(question)
    matches = []
    seen = set()
    for block in blocks:
        if block in seen:
            continue
        seen.add(block)
        overlap = query & tokens(block)
        if not overlap:
            continue
        # Choose a bounded literal window containing a matching token.
        # Quoted text is verbatim apart from HTML decoding and whitespace.
        first = next((m.start() for m in re.finditer(r"[^\W_]+", block) if m.group().casefold() in overlap), 0)
        candidates = quantity_matches(block, query)
        # Prefer a quantity that names a requested term. The first mention
        # of a title may be hundreds of characters before the observation.
        relevant = [m for m in candidates if query & tokens(m.group())]
        if relevant:
            first = relevant[0].start()
        start = max(0, first-90)
        if start:
            start = block.find(" ", start)+1
        end = min(len(block), start+240)
        if end < len(block):
            boundary = block.rfind(" ", start, end)
            if boundary > start:
                end = boundary
        quote = block[start:end]
        quantities = list(dict.fromkeys(m.group().strip() for m in quantity_matches(quote, query)))[:8]
        matches.append((len(overlap), {"quote": quote, "quantities": quantities,
                                        "clipped": start>0 or end<len(block)}))
    matches.sort(key=lambda v: (-v[0], -len(v[1]["quantities"])))
    # Cap verbatim passage volume per source and never synthesize facts.
    return [record for _, record in matches[:4]]
