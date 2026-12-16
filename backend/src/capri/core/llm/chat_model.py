import errno
import time
from collections.abc import Iterator
from typing import Any

import httpx
import openai
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI

from .gateway import SESSION_HEADER, Endpoint

TIMEOUT_SECONDS = 600
RETRIES = 3
"""A connection the OS kept can fail the next request, such as after the computer
sleeps. Sending it again is safe, since nothing was answered."""


TRANSIENT_RETRIES = 3
TRANSIENT_RETRY_DELAY_SECONDS = 0.5
_TRANSIENT_TEXT = (
    "connection reset by peer",
    "broken pipe",
    "server closed idle connection",
    "use of closed network connection",
    "stream error",
    "goaway",
    "server disconnected",
    "incomplete chunked read",
    "peer closed connection",
)


def is_transient(error: BaseException) -> bool:
    """Whether the connection died, so the request can be sent again."""
    for cause in _causes(error):
        if isinstance(cause, (httpx.TimeoutException, openai.APITimeoutError)):
            return False
        if isinstance(
            cause,
            (
                httpx.RemoteProtocolError,
                httpx.ReadError,
                httpx.WriteError,
                ConnectionResetError,
                ConnectionAbortedError,
                BrokenPipeError,
                EOFError,
            ),
        ):
            return True
        if isinstance(cause, OSError) and cause.errno in (
            errno.ECONNRESET,
            errno.ECONNABORTED,
            errno.EPIPE,
        ):
            return True
        if any(text in str(cause).lower() for text in _TRANSIENT_TEXT):
            return True
    return False


def _causes(error: BaseException) -> Iterator[BaseException]:
    seen: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__ or current.__context__


def _reasoning(values: Any) -> str:
    if not isinstance(values, dict):
        return ""
    reasoning = values.get("reasoning_content") or values.get("reasoning")
    return reasoning if isinstance(reasoning, str) else ""


class GatewayChatModel(ChatOpenAI):
    """Keeps the model's reasoning, which ChatOpenAI drops, in additional_kwargs, and
    sends a stream again if its connection died before it streamed anything."""

    def _convert_chunk_to_generation_chunk(
        self,
        chunk: dict,
        default_chunk_class: type,
        base_generation_info: dict | None,
    ) -> ChatGenerationChunk | None:
        generation = super()._convert_chunk_to_generation_chunk(
            chunk, default_chunk_class, base_generation_info
        )
        choices = chunk.get("choices") or []
        if (
            generation
            and choices
            and isinstance(generation.message, AIMessageChunk)
            and (reasoning := _reasoning(choices[0].get("delta")))
        ):
            generation.message.additional_kwargs["reasoning"] = reasoning
        return generation

    def _create_chat_result(
        self, response: Any, generation_info: dict | None = None
    ) -> ChatResult:
        result = super()._create_chat_result(response, generation_info)
        values = response if isinstance(response, dict) else response.model_dump()
        for generation, choice in zip(
            result.generations, values.get("choices") or [], strict=False
        ):
            if not isinstance(generation.message, AIMessage):
                continue
            if reasoning := _reasoning(choice.get("message")):
                generation.message.additional_kwargs["reasoning"] = reasoning
        return result

    def _stream(self, *args: Any, **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        attempt = 0
        while True:
            streamed = False
            try:
                for chunk in super()._stream(*args, **kwargs):
                    streamed = True
                    yield chunk
                return
            except Exception as e:
                # Streaming it again would show it twice
                if streamed or attempt >= TRANSIENT_RETRIES or not is_transient(e):
                    raise
            attempt += 1
            time.sleep(attempt * TRANSIENT_RETRY_DELAY_SECONDS)


def create_chat_model(
    endpoint: Endpoint,
    model: str,
    session_id: str,
    timeout: float = TIMEOUT_SECONDS,
    max_retries: int = RETRIES,
) -> GatewayChatModel:
    """A "provider/model" through the gateway. No temperature is sent, so every model
    gets the provider's default, as some reject any value."""
    return GatewayChatModel(
        model=model,
        base_url=endpoint.url,
        api_key=endpoint.token,
        default_headers={SESSION_HEADER: session_id},
        timeout=timeout,
        max_retries=max_retries,
        stream_usage=True,
    )


def describe_error(error: BaseException, model: str) -> str:
    """Names the status and model of a provider's error, as settings and runs show it."""
    if isinstance(error, openai.APIStatusError):
        detail = _detail(error) or "no error detail in the response"
        return (
            f"the LLM provider returned HTTP {error.status_code} for model {model}:"
            f" {detail}"
        )
    if isinstance(error, openai.APIConnectionError) and not isinstance(
        error, openai.APITimeoutError
    ):
        return f"the connection to the LLM gateway failed: {error.__cause__ or error}"
    return str(error)


def _detail(error: openai.APIStatusError) -> str | None:
    body = error.body
    if isinstance(body, dict):
        # The SDK passes the "error" object, or the whole body if it has none
        message = body.get("message")
        if isinstance(message, str) and message:
            return message
        nested = body.get("error")
        if isinstance(nested, dict) and isinstance(nested.get("message"), str):
            return nested["message"]
    return None
