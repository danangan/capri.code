import openai
from langchain_openai import ChatOpenAI

from .gateway import SESSION_HEADER, Endpoint

TIMEOUT_SECONDS = 600
RETRIES = 3
"""A connection the OS kept can fail the next request, such as after the computer
sleeps. Sending it again is safe, since nothing was answered."""


def create_chat_model(
    endpoint: Endpoint,
    model: str,
    session_id: str,
    timeout: float = TIMEOUT_SECONDS,
    max_retries: int = RETRIES,
) -> ChatOpenAI:
    """A "provider/model" through the gateway. No temperature is sent, so every model
    gets the provider's default, as some reject any value."""
    return ChatOpenAI(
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
