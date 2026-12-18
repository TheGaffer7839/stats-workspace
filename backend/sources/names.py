"""Resolve mentions from source values, declining ambiguous short names."""

import re
import unicodedata
from collections import defaultdict


def normalize(value):
    text = unicodedata.normalize("NFKD", str(value).casefold())
    return " ".join(
        re.findall(r"[^\W_]+", "".join(c for c in text if not unicodedata.combining(c)))
    )


def mentions(question, values, kind, codes=None):
    aliases = defaultdict(set)
    exact = defaultdict(set)
    for value in set(values):
        name = normalize(value)
        if not name:
            continue
        exact[name].add(value)
        if kind == "team":
            short = re.sub(r"\s*\(([A-Z0-9]{2,5})\)$", "", value)
            if short != value:
                code = value[len(short) :].strip(" ()")
                if re.search(r"(?<!\w)" + re.escape(code) + r"(?!\w)", question):
                    exact[normalize(code)].add(value)
                name = normalize(short)
            # Club designators can surround a distinctive club name.
            exact[name].add(value)
            core = re.sub(
                r"^(?:fc|cf|sc|ac|afc|rc|rcd) | (?:fc|cf|sc|ac|afc)$", "", name
            )
            exact[core].add(value)
            name = core
        words = name.split()
        if kind in ("team", "player") and len(words) > 1:
            # Only accept fragments unique within the actual table.
            for i in range(1, len(words)):
                for part in (" ".join(words[i:]), " ".join(words[:i])):
                    if len(part) >= 4 and part not in {
                        "best",
                        "most",
                        "least",
                        "more",
                        "last",
                        "season",
                        "away",
                        "home",
                        "wins",
                        "score",
                    }:
                        aliases[part].add(value)
    for code, value in (codes or {}).items():
        if re.search(r"(?<!\w)" + re.escape(str(code)) + r"(?!\w)", question):
            aliases[normalize(code)].add(value)
    aliases.update(exact)
    words = normalize(question).split()
    width = max((len(k.split()) for k in aliases), default=1)
    hits = []
    i = 0
    while i < len(words):
        for j in range(min(len(words), i + width), i, -1):
            options = aliases.get(" ".join(words[i:j]))
            if options:
                if len(options) > 1:
                    return None
                # An adjacent abbreviation may identify a different club.
                # Never silently take just the suffix of a disputed name.
                if kind == "team" and i and len(words[i - 1]) >= 4:
                    prefix = words[i - 1]
                    if any(
                        k.startswith(prefix) and not v <= options
                        for k, v in exact.items()
                    ):
                        return None
                hits.extend(options)
                i = j
                break
        else:
            i += 1
    return list(dict.fromkeys(hits))
