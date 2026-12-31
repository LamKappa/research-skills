"""Measure the JSON actually emitted by the CLI, including its envelope."""
from __future__ import annotations

import json
from typing import Any, Callable

from .common import require


def response_chars(engine: Any, result: Any) -> int:
    return len(json.dumps(engine.envelope(result), ensure_ascii=False, indent=2) + "\n")


def require_response_budget(engine: Any, result: Any, budget: int) -> None:
    size = response_chars(engine, result)
    require(size <= budget,
            f"response needs {size} characters including its JSON envelope; budget is {budget}; "
            "increase --budget (maximum 128000) or select a smaller view")


def fit_text_prefix(engine: Any, build: Callable[[int], dict[str, Any]], length: int,
                    budget: int, *, minimum: int = 0) -> dict[str, Any]:
    """Fit source characters, measuring escaped JSON rather than raw text.

    Callers must make incomplete prefixes monotonic in encoded size. Check the
    complete prefix first because completion can replace an offset with null.
    """
    result = build(length)
    if response_chars(engine, result) <= budget:
        return result
    result = build(minimum)
    require_response_budget(engine, result, budget)
    low, high = minimum, length - 1
    while low < high:
        middle = (low + high + 1) // 2
        candidate = build(middle)
        if response_chars(engine, candidate) <= budget:
            low = middle
            result = candidate
        else:
            high = middle - 1
    return result
