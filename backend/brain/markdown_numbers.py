"""Normalize only Markdown punctuation inside page numbers."""
import re

_ESCAPE = re.compile(r"(?<=\d)\\+([.,])(?=\d)|\\+([+-])(?=\d)")


def unescape_numbers(text: str) -> str:
    return _ESCAPE.sub(r"\1\2", text) if "\\" in text else text
