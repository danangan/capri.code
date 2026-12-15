"""Tools for the user's API integrations: the agent writes the request, and the tool adds
the secret, so the agent never sees it."""

import json
import re
from collections.abc import Sequence
from urllib.parse import urlsplit

from ...agent_secret.dto import SecretEnv
from ...api_integration.dto import ApiIntegration
from ...git.guard import shell_quote
from ..binding import ToolBinding, binding, string_arg
from ..context import AgentContext
from .sandbox import ensure_sandbox

METHODS = ("GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS")
TIMEOUT_SECONDS = 120
HEADER = re.compile(r"^[A-Za-z0-9-]+:[^\r\n]*$")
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


API_AUTH_ENV = "CAPRI_API_INTEGRATION_BEARER"


def build_command(
    integration: ApiIntegration,
    url: str,
    method: str,
    headers: list[str],
    body: str | None,
) -> str:
    """The secret is in API_AUTH_ENV, which the sandbox sets from stdin, so it's never
    in the command or the host's process arguments."""
    method = method.upper()
    if method not in METHODS:
        raise IntegrationError(f"Use one of these methods: {', '.join(METHODS)}")
    for header in headers:
        if not HEADER.match(header):
            raise IntegrationError(
                f"Not a header: {_go_quote(header)}. Use 'Name: value'"
            )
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
    ]
    quoted = [shell_quote(arg) for arg in args]
    # Double-quoted so the shell expands it. The name is a constant, so nothing can be
    # injected.
    quoted += ["--header", f'"Authorization: Bearer ${{{API_AUTH_ENV}}}"']
    for header in headers:
        quoted += ["--header", shell_quote(header)]
    if body is not None:
        quoted += ["--data-binary", shell_quote(body)]
    quoted += [
        "--write-out",
        shell_quote(STATUS_MARKER + "%{http_code}\n"),
        "--",
        shell_quote(url),
    ]
    return " ".join(quoted)


def _go_quote(text: str) -> str:
    """As Go's %q prints a string."""
    return json.dumps(text, ensure_ascii=False)


def _redact(text: str, secret: str) -> str:
    return text.replace(secret, "[secret]") if secret else text


def create_api_tools(integrations: Sequence[ApiIntegration]) -> list[ToolBinding]:
    """None without integrations."""
    if not integrations:
        return []
    by_name = {integration.name: integration for integration in integrations}

    def discover_api_integrations(context: AgentContext, args: dict) -> str:
        return json.dumps(
            [
                {"name": i.name, "description": i.description, "base_url": i.base_url}
                for i in integrations
            ],
            ensure_ascii=False,
            separators=(",", ":"),
        )

    def authenticated_curl(context: AgentContext, args: dict) -> str:
        name = string_arg(args, "name")
        integration = by_name.get(name)
        if integration is None:
            raise IntegrationError(
                f"There's no API integration named {_go_quote(name)}. Choose one of:"
                f" {', '.join(by_name)}"
            )
        url = build_url(integration, string_arg(args, "path"))
        headers = [h for h in args.get("headers") or [] if isinstance(h, str)]
        body = args.get("body") if isinstance(args.get("body"), str) else None
        method = string_arg(args, "method") or "GET"
        command = build_command(integration, url, method, headers, body)
        ensure_sandbox(context)
        result = context.sandbox_provider.run_command(
            context.task_id, command, [SecretEnv(API_AUTH_ENV, integration.secret)]
        )
        output = result.stdout
        if result.returncode != 0:
            output += (
                f"\ncurl failed with exit code {result.returncode}: {result.stderr}"
            )
        return _redact(output, integration.secret)

    return [
        binding("discover_api_integrations", discover_api_integrations),
        binding("authenticated_curl", authenticated_curl),
    ]
