"""Discovery: teach the app how to find data for any question.

- ``playbook/``: one YAML per area of life. Each file says what tables answer
  the area's questions, where such tables live (ranked source types), how to
  search for them, how to recognise a usable one, and what to try next.
- ``planner.py``: ``plan(question)`` turns a question into a data need,
  table-finding queries, ranked source types and fallbacks — before any
  search runs.

The planner is rules-first and deterministic; an LLM may fill gaps but its
output is validated against the exact plan structure and discarded on any
mismatch. See ``planner.py`` for the output contract and
``playbook/LIVE_RESULTS.md`` for the live search-round results.
"""

from .playbook import (
    SHAPES,
    PlaybookError,
    load_all,
    load_playbook,
    parse_yaml,
    playbook_files,
)
from .planner import plan, sanity_flags

__all__ = [
    "SHAPES",
    "PlaybookError",
    "load_all",
    "load_playbook",
    "parse_yaml",
    "playbook_files",
    "plan",
    "sanity_flags",
]