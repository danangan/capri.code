"""Tools for the user's API integrations: the agent writes the request, and the tool adds
the secret, so the agent never sees it."""

import re
import shlex
from urllib.parse import urlsplit

from langchain.tools import BaseTool, ToolRuntime, tool

from ...api_integration.dto import ApiIntegration
from ..context import AgentContext
from .sandbox import ensure_sandbox

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
TIMEOUT_SECONDS = 120
HEADER = re.compile(r"^[A-Za-z0-9-]+:[^\r\n]*$")
TOOL_NAMES = ("discover_api_integrations", "authenticated_curl")
STATUS_MARKER = "\nHTTP status: "


class IntegrationError(Exception):
    """Its message is returned to the agent."""


def build_url(integration: ApiIntegration, path: str) -> str:
    """`path` is under the base URL, or a full URL under it. Raises IntegrationError for
    any other host, so the secret is only sent to the API it's for."""
    base = integration.base_url
    url = path if "://" in path else base + "/" + path.lstrip("/")
    parts, base_parts = urlsplit(url), urlsplit(base)
    same_origin = (parts.scheme, parts.netloc.lower()) == (
        base_parts.scheme,
        base_parts.netloc.lower(),
    )
    under_base = parts.path == base_parts.path or parts.path.startswith(
        base_parts.path.rstrip("/") + "/"
    )
    escapes = any(segment in (".", "..") for segment in parts.path.split("/"))
    if not same_origin or not under_base or escapes or parts.fragment:
        raise IntegrationError(
            f"Refused: {integration.name} only accepts URLs under {base}"
        )
    return url


def build_command(
    integration: ApiIntegration,
    url: str,
    method: str,
    headers: list[str],
    body: str | None,
) -> str:
    method = method.upper()
    if method not in METHODS:
        raise IntegrationError(f"Use one of these methods: {', '.join(METHODS)}")
    for header in headers:
        if not HEADER.match(header):
            raise IntegrationError(f"Not a header: {header!r}. Use 'Name: value'")
        if header.split(":", 1)[0].strip().lower() == "authorization":
            raise IntegrationError("The tool adds the Authorization header itself")
    args = [
        "curl",
        # Ignores ~/.curlrc, which could send the request elsewhere
        "-q",
        "--silent",
        "--show-error",
        # [] and {} in URLs are literal, instead of making several requests
        "--globoff",
        "--max-time",
        str(TIMEOUT_SECONDS),
        "--request",
        method,
        "--header",
        f"Authorization: Bearer {integration.secret}",
    ]
    for header in headers:
        args += ["--header", header]
    if body is not None:
        args += ["--data-binary", body]
    args += ["--write-out", STATUS_MARKER + "%{http_code}\\n", "--", url]
    return " ".join(shlex.quote(arg) for arg in args)


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[secret]") if secret else text


def create_api_tools(integrations: list[ApiIntegration]) -> list[BaseTool]:
    """None without integrations."""
    if not integrations:
        return []
    by_name = {integration.name: integration for integration in integrations}

    @tool
    def discover_api_integrations() -> list[dict]:
        """List the APIs the user connected: each one's name, description and base URL. Call them with authenticated_curl."""
        return [
            {"name": i.name, "description": i.description, "base_url": i.base_url}
            for i in integrations
        ]

    @tool
    def authenticated_curl(
        runtime: ToolRuntime[AgentContext],
        name: str,
        path: str,
        method: str = "GET",
        headers: list[str] | None = None,
        body: str | None = None,
    ) -> str:
        """Send an HTTP request with curl, in the sandbox, to an API from discover_api_integrations, and return its response body and HTTP status. The tool adds the API's authentication, so never add an Authorization header. `name` is the integration's name, `path` is relative to its base URL (such as /projects?per_page=5) or a full URL under it, `headers` are 'Name: value' strings (such as 'Content-Type: application/json'), and `body` is sent as is. Only make changes through the API if the user or the task asks for them."""
        integration = by_name.get(name)
        if integration is None:
            raise IntegrationError(
                f"There's no API integration named {name!r}. Choose one of:"
                f" {', '.join(by_name)}"
            )
        url = build_url(integration, path)
        command = build_command(integration, url, method, headers or [], body)
        ensure_sandbox(runtime.context)
        result = runtime.context.sandbox_provider.run_command(
            runtime.context.task_id, command
        )
        output = result.stdout
        if result.returncode != 0:
            output += (
                f"\ncurl failed with exit code {result.returncode}: {result.stderr}"
            )
        return _redact(output, integration.secret)

    return [discover_api_integrations, authenticated_curl]
