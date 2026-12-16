import threading
from dataclasses import dataclass
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult


@dataclass(frozen=True)
class TokenUsage:
    """The tokens of an agent's model calls, including summaries."""

    input_tokens: int = 0
    output_tokens: int = 0
    context_tokens: int = 0
    """The conversation's size at the last call: its input and output."""

    def since(self, earlier: TokenUsage) -> TokenUsage:
        """What was used after `earlier`, with the latest context size."""
        return TokenUsage(
            self.input_tokens - earlier.input_tokens,
            self.output_tokens - earlier.output_tokens,
            self.context_tokens,
        )


def usage_of(message: Any) -> TokenUsage:
    usage = getattr(message, "usage_metadata", None) or {}
    input_tokens = usage.get("input_tokens", 0)
    output_tokens = usage.get("output_tokens", 0)
    return TokenUsage(input_tokens, output_tokens, input_tokens + output_tokens)


class TokenCounter(BaseCallbackHandler):
    """Adds up the usage of every model call it's a callback of."""

    def __init__(self):
        self._lock = threading.Lock()
        self.tokens = TokenUsage()

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        for generations in response.generations:
            for generation in generations:
                if isinstance(generation, ChatGeneration) and isinstance(
                    generation.message, AIMessage
                ):
                    self.add(usage_of(generation.message))

    def add(self, usage: TokenUsage):
        if not (usage.input_tokens or usage.output_tokens):
            return
        with self._lock:
            self.tokens = TokenUsage(
                self.tokens.input_tokens + usage.input_tokens,
                self.tokens.output_tokens + usage.output_tokens,
                usage.context_tokens,
            )
