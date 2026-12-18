"""Playbook loading for the discovery planner.

The playbook files are YAML, but the backend virtualenv has no YAML library
and this project installs nothing, so this module parses the strict subset
the playbooks use:

- mappings and sequences nested by two-space indentation
- whole-line ``#`` comments (no trailing comments, no multi-line scalars)
- scalars: single/double-quoted strings, integers, floats, ``true``/``false``,
  ``null``/``~``/empty, and bare strings
- a sequence item may be a scalar or the first key of a mapping (``- key: ...``)
  whose remaining keys align under ``key``

Anything outside the subset (tabs, anchors, flow collections, trailing
comments, duplicate keys) is a hard error: a playbook that cannot be parsed
must never load half-way, because the planner would silently plan searches
for a table shape it only half understood.
"""

from __future__ import annotations

import re
from pathlib import Path

SHAPES = (
    "over time",
    "entities with attributes",
    "events",
    "counts by category",
    "rankings",
)

PLAYBOOK_DIR = Path(__file__).resolve().parent / "playbook"

_AREA_RE = re.compile(r"^_?[a-z0-9]+(?:-[a-z0-9]+)*$")
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_MAP_ENTRY_RE = re.compile(r"^([a-z][a-z0-9_]*)[ \t]*:(?:[ \t]+(.*))?$")

_EMPTY = object()


class PlaybookError(ValueError):
    """A playbook file is missing, malformed, or incomplete."""


# --------------------------------------------------------------------------
# parser (strict subset)
# --------------------------------------------------------------------------


def _scalar(text: str, source: str, line: int):
    text = text.strip()
    if not text or text in ("~", "null"):
        return None
    if text[0] in "\"'":
        if len(text) < 2 or text[-1] != text[0]:
            raise PlaybookError(f"{source}:{line}: unterminated quoted string")
        return text[1:-1]
    if text == "true":
        return True
    if text == "false":
        return False
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _split_entry(text: str, source: str, line: int):
    """Split ``key: value`` into (key, value-or-_EMPTY). Raises on bad keys."""
    match = _MAP_ENTRY_RE.match(text)
    if match is None:
        raise PlaybookError(f"{source}:{line}: expected 'key: value', got {text!r}")
    key, rest = match.group(1), match.group(2)
    if not _KEY_RE.match(key):
        raise PlaybookError(f"{source}:{line}: bad key {key!r}")
    if rest is None:
        return key, _EMPTY
    if rest[0] in "\"'":
        # Quoted values may contain ': ' and '#'; they must end the line.
        if len(rest) < 2 or rest[-1] != rest[0]:
            raise PlaybookError(f"{source}:{line}: unterminated quoted value")
        return key, rest[1:-1]
    return key, _scalar(rest, source, line)


def _tokenize(text: str, source: str):
    lines = []
    for number, raw in enumerate(text.splitlines(), 1):
        if "\t" in raw:
            raise PlaybookError(f"{source}:{number}: tab character (use spaces)")
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        if indent % 2:
            raise PlaybookError(f"{source}:{number}: indentation must be a multiple of 2")
        lines.append((number, indent, stripped))
    return lines


def _parse_block(lines, i, indent, source):
    if lines[i][2] == "-" or lines[i][2].startswith("- "):
        return _parse_seq(lines, i, indent, source)
    return _parse_map(lines, i, indent, source)


def _value_for_key(lines, i, key_indent, source):
    """Value belonging to a key whose line ended with ':'.

    Accepts a deeper-indented block, or a sequence at the same indentation
    (standard YAML style). Returns (value, next_index).
    """
    if i < len(lines):
        _, indent, content = lines[i]
        if indent > key_indent:
            return _parse_block(lines, i, indent, source)
        if indent == key_indent and (content == "-" or content.startswith("- ")):
            return _parse_seq(lines, i, key_indent, source)
    return None, i


def _parse_map(lines, i, indent, source, dash_stops=False):
    result = {}
    while i < len(lines):
        number, ind, content = lines[i]
        if ind < indent:
            break
        if ind > indent:
            raise PlaybookError(f"{source}:{number}: unexpected indentation")
        if content == "-" or content.startswith("- "):
            if dash_stops:
                break
            raise PlaybookError(f"{source}:{number}: sequence item inside a mapping")
        key, value = _split_entry(content, source, number)
        if key in result:
            raise PlaybookError(f"{source}:{number}: duplicate key {key!r}")
        if value is _EMPTY:
            result[key], i = _value_for_key(lines, i + 1, indent, source)
        else:
            result[key] = value
            i += 1
    return result, i


def _parse_seq(lines, i, indent, source):
    items = []
    while i < len(lines):
        number, ind, content = lines[i]
        if ind < indent:
            break
        if ind > indent:
            raise PlaybookError(f"{source}:{number}: unexpected indentation in sequence")
        if not (content == "-" or content.startswith("- ")):
            break
        rest = content[1:].strip()
        if not rest:
            value, i = _value_for_key(lines, i + 1, indent, source)
            items.append(value)
            continue
        if _MAP_ENTRY_RE.match(rest):
            # Mapping item: first key sits at indent + 2; sibling keys align there.
            item_indent = indent + 2
            key, value = _split_entry(rest, source, number)
            item = {}
            if value is _EMPTY:
                first, i = _value_for_key(lines, i + 1, item_indent, source)
                item[key] = first
            else:
                item[key] = value
                i += 1
            siblings, i = _parse_map(lines, i, item_indent, source, dash_stops=True)
            item.update(siblings)
            items.append(item)
        else:
            items.append(_scalar(rest, source, number))
            i += 1
    return items, i


def parse_yaml(text: str, source: str = "<string>"):
    """Parse the documented subset of YAML into plain Python values."""
    lines = _tokenize(text, source)
    if not lines:
        raise PlaybookError(f"{source}: playbook is empty")
    if lines[0][1] != 0:
        raise PlaybookError(f"{source}: top level must not be indented")
    value, i = _parse_block(lines, 0, 0, source)
    if i != len(lines):
        raise PlaybookError(f"{source}:{lines[i][0]}: unexpected content")
    if not isinstance(value, dict):
        raise PlaybookError(f"{source}: top level must be a mapping")
    return value


# --------------------------------------------------------------------------
# validation
# --------------------------------------------------------------------------


def _check(condition, message):
    if not condition:
        raise PlaybookError(message)


def _check_text_list(value, where, minimum=1):
    _check(isinstance(value, list) and len(value) >= minimum,
           f"{where}: expected a list of at least {minimum} strings")
    for item in value:
        _check(isinstance(item, str) and item.strip(),
               f"{where}: every entry must be a non-empty string, got {item!r}")


def _check_shapes(value, where):
    _check(isinstance(value, list) and len(value) >= 1,
           f"{where}: expected at least one shape")
    for shape in value:
        _check(shape in SHAPES, f"{where}: unknown shape {shape!r} (allowed: {', '.join(SHAPES)})")


def validate_playbook(doc, source: str = "<playbook>"):
    """Raise PlaybookError unless doc is a complete, well-formed playbook."""
    _check(isinstance(doc, dict), f"{source}: top level must be a mapping")

    area = doc.get("area")
    _check(isinstance(area, str) and _AREA_RE.match(area),
           f"{source}: 'area' must be a lowercase slug, got {area!r}")
    _check(isinstance(doc.get("label"), str) and doc["label"].strip(),
           f"{source}: 'label' must be a non-empty string")
    primary = doc.get("primary_entity")
    if area == "_generic":
        # A generic question has no subject of its own; queries fall back to
        # the question's content words.
        _check(isinstance(primary, str), f"{source}: 'primary_entity' must be a string")
    else:
        _check(isinstance(primary, str) and primary.strip(),
               f"{source}: 'primary_entity' must be a non-empty string")

    _check_text_list(doc.get("keywords"), f"{source} keywords", 3)
    _check_text_list(doc.get("typical_questions"), f"{source} typical_questions", 3)
    questions = doc["typical_questions"]
    _check(len(set(q.lower() for q in questions)) == len(questions),
           f"{source}: typical_questions must be unique")

    entities = doc.get("entities")
    _check(isinstance(entities, list) and len(entities) >= 1,
           f"{source}: entities must list at least one entity")
    for entity in entities:
        _check(isinstance(entity, dict) and isinstance(entity.get("name"), str)
               and entity["name"].strip(), f"{source}: each entity needs a name")
        _check_shapes(entity.get("shapes"), f"{source} entity {entity.get('name')!r}")

    measures = doc.get("measures")
    _check(isinstance(measures, list) and len(measures) >= 1,
           f"{source}: measures must list at least one measure")
    for measure in measures:
        _check(isinstance(measure, dict) and isinstance(measure.get("name"), str)
               and measure["name"].strip(), f"{source}: each measure needs a name")
        _check(isinstance(measure.get("unit"), str) and measure["unit"].strip(),
               f"{source}: measure {measure.get('name')!r} needs a unit")
        _check_shapes(measure.get("shapes"), f"{source} measure {measure.get('name')!r}")

    need = doc.get("data_need")
    _check(isinstance(need, dict), f"{source}: data_need must be a mapping")
    _check(need.get("shape") in SHAPES, f"{source}: data_need.shape must be one of {SHAPES}")
    _check_text_list(need.get("columns"), f"{source} data_need.columns", 2)

    types = doc.get("source_types")
    _check(isinstance(types, list) and len(types) >= 3,
           f"{source}: source_types must rank at least three kinds of source")
    for position, entry in enumerate(types, 1):
        _check(isinstance(entry, dict), f"{source}: source_types[{position}] must be a mapping")
        _check(entry.get("rank") == position,
               f"{source}: source_types ranks must run 1..n in order (at {position}: {entry.get('rank')!r})")
        _check(isinstance(entry.get("type"), str) and entry["type"].strip(),
               f"{source}: source_types[{position}] needs a type")
        _check_text_list(entry.get("examples"), f"{source} source_types[{position}] examples", 1)
        _check(isinstance(entry.get("finds"), str) and entry["finds"].strip(),
               f"{source}: source_types[{position}] needs a 'finds' description")

    patterns = doc.get("query_patterns")
    _check(isinstance(patterns, list) and len(patterns) >= 3,
           f"{source}: at least three query_patterns are required")
    for entry in patterns:
        _check(isinstance(entry, dict) and isinstance(entry.get("pattern"), str)
               and entry["pattern"].strip(), f"{source}: each query_pattern needs a pattern")
        _check(isinstance(entry.get("note"), str),
               f"{source}: each query_pattern needs a note (may be empty)")

    good = doc.get("good_table")
    _check(isinstance(good, dict), f"{source}: good_table must be a mapping")
    _check_text_list(good.get("signals"), f"{source} good_table.signals", 2)
    _check_text_list(good.get("expected_columns"), f"{source} good_table.expected_columns", 1)

    _check_text_list(doc.get("red_flags"), f"{source} red_flags", 3)

    fallbacks = doc.get("fallbacks")
    _check(isinstance(fallbacks, list) and len(fallbacks) >= 2,
           f"{source}: at least two fallbacks are required")
    for entry in fallbacks:
        _check(isinstance(entry, dict) and isinstance(entry.get("when"), str)
               and entry["when"].strip(), f"{source}: each fallback needs a 'when'")
        _check(isinstance(entry.get("try"), str) and entry["try"].strip(),
               f"{source}: each fallback needs a 'try'")
    return doc


def playbook_files(directory: Path | None = None):
    directory = directory or PLAYBOOK_DIR
    return sorted(directory.glob("*.yaml"))


def load_playbook(path: Path | str, *, validate: bool = True):
    path = Path(path)
    if not path.is_file():
        raise PlaybookError(f"{path}: playbook file not found")
    doc = parse_yaml(path.read_text(encoding="utf-8"), source=path.name)
    doc["_path"] = str(path)
    if validate:
        validate_playbook(doc, source=path.name)
    return doc


_ALL = None


def load_all(*, reload: bool = False):
    """Every playbook keyed by area; _generic must exist. Cached per process."""
    global _ALL
    if _ALL is not None and not reload:
        return _ALL
    docs = {}
    for path in playbook_files():
        doc = load_playbook(path)
        area = doc["area"]
        if area in docs:
            raise PlaybookError(f"{path.name}: duplicate area {area!r}")
        docs[area] = doc
    if "_generic" not in docs:
        raise PlaybookError("playbook directory must contain _generic.yaml")
    _ALL = docs
    return docs