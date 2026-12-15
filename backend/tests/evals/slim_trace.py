"""Trace metrics send the whole trace to the judge. LangGraph spans (graph,
middleware, node) and LLM span inputs each replay the conversation so far,
file contents included, so a coding agent's trace grows quadratically and blows
past the judge's context and rate limits (~1M chars for one 13-call run)."""

import json
import os
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from deepeval.metrics import StepEfficiencyMetric, TaskCompletionMetric
from deepeval.test_case import LLMTestCase
from deepeval.utils import serialize_to_json
from settings import JUDGE

MAX_SPAN_CHARS = 2000
MIN_SPAN_CHARS = 250
_KEPT_KEYS = ("name", "type", "input", "output", "error", "tools_called")


def truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}… [{len(text) - max_chars} chars truncated]"


def _truncate_value(value: Any, max_chars: int) -> Any:
    text = value if isinstance(value, str) else serialize_to_json(value)
    return value if len(text) <= max_chars else truncate(text, max_chars)


def _slim_children(span: dict, max_chars: int) -> list[dict]:
    children = []
    for child in span.get("children") or []:
        if "Middleware" in str(child.get("name")):
            children.extend(_slim_children(child, max_chars))
        else:
            children.append(_slim_span(child, max_chars))
    return children


def _slim_span(span: dict, max_chars: int) -> dict:
    """Keeps what the agent decided (LLM outputs) and did (tool I/O)."""
    span_type = str(span.get("type", "")).lower()
    out = {k: span[k] for k in _KEPT_KEYS if span.get(k) not in (None, "", [])}
    if not span_type.endswith("tool"):
        out.pop("input", None)
    if not span_type.endswith(("tool", "llm")):
        out.pop("output", None)
    if not span_type.endswith("llm"):
        out.pop("tools_called", None)
    for key in ("input", "output", "error", "tools_called"):
        if key in out:
            out[key] = _truncate_value(out[key], max_chars)
    out["children"] = _slim_children(span, max_chars)
    return out


def slim(trace: dict, max_span_chars: int = MAX_SPAN_CHARS) -> dict:
    """The root span (task + PR diff) is kept whole."""
    out = {k: trace[k] for k in _KEPT_KEYS if trace.get(k) not in (None, "", [])}
    out.pop("tools_called", None)
    out["children"] = _slim_children(trace, max_span_chars)
    return out


def _size(trace: dict) -> int:
    # The metrics send the trace in this format.
    return len(serialize_to_json(trace, indent=2))


def _child_lists(span: dict) -> Iterator[list[dict]]:
    yield span["children"]
    for child in span["children"]:
        yield from _child_lists(child)


def slim_to_fit(trace: dict, max_chars: int) -> dict:
    """Shortens every span first, then drops steps from the middle of the run."""
    max_span_chars = MAX_SPAN_CHARS
    slimmed = slim(trace, max_span_chars)
    while _size(slimmed) > max_chars and max_span_chars > MIN_SPAN_CHARS:
        max_span_chars //= 2
        slimmed = slim(trace, max_span_chars)

    steps = max(_child_lists(slimmed), key=len)
    all_steps = steps.copy()
    keep = len(all_steps)
    while _size(slimmed) > max_chars and keep > 2:
        keep -= 1
        tail = keep // 2
        omitted = {"name": f"[{len(all_steps) - keep} steps omitted]", "children": []}
        steps[:] = [*all_steps[: keep - tail], omitted, *all_steps[-tail:]]
    return slimmed


def _slim_test_case(test_case: LLMTestCase) -> None:
    trace = test_case._trace_dict
    if not isinstance(trace, dict) or trace.get("_slim"):
        return
    slimmed = {**slim_to_fit(trace, JUDGE.max_input_chars), "_slim": True}
    test_case._trace_dict = slimmed
    if trace_dir := os.environ.get("EVAL_TRACE_DIR"):
        path = Path(trace_dir) / f"{uuid.uuid4().hex[:8]}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(slimmed, indent=2, default=str))


class _SlimTraceMixin:
    _template_class: str
    """Prompt templates are looked up by class name; reuse the parent's."""

    def _get_prompt(self, method, *, template_class=None, **kwargs) -> str:
        return super()._get_prompt(  # ty: ignore[missing-attribute]
            method, template_class=template_class or self._template_class, **kwargs
        )

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        _slim_test_case(test_case)
        return super().measure(test_case, *args, **kwargs)  # ty: ignore[missing-attribute]

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        _slim_test_case(test_case)
        return await super().a_measure(test_case, *args, **kwargs)  # ty: ignore[missing-attribute]


class SlimTraceTaskCompletionMetric(_SlimTraceMixin, TaskCompletionMetric):
    _template_class = "TaskCompletionMetric"


class SlimTraceStepEfficiencyMetric(_SlimTraceMixin, StepEfficiencyMetric):
    _template_class = "StepEfficiencyMetric"
