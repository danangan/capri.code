"""The agent's prompts, in the text files next to this module."""

from collections.abc import Mapping, Sequence
from pathlib import Path

from ...agent_secret.dto import SecretEnv
from ...api_integration.dto import ApiIntegration
from ...skills.dto import Skill


def _prompt(name: str) -> str:
    return (Path(__file__).parent / f"{name}.txt").read_text()


BASE_PROMPT = _prompt("BASE_PROMPT")
TASK_PROMPT = _prompt("TASK_PROMPT")
USER_INSTRUCTIONS_START = _prompt("USER_INSTRUCTIONS_START")
USER_INSTRUCTIONS_END = _prompt("USER_INSTRUCTIONS_END")
DELIVERY_RULE = _prompt("DELIVERY_RULE")
TASK_RULES_PROMPT = _prompt("TASK_RULES_PROMPT")
RESUME_PROMPT = _prompt("RESUME_PROMPT")
RESULTS_PROMPT = _prompt("RESULTS_PROMPT")
INTEGRATION_PROMPT = _prompt("INTEGRATION_PROMPT")
SKILL_PROMPT = _prompt("SKILL_PROMPT")
SECRET_PROMPT = _prompt("SECRET_PROMPT")
RUN_CONTEXT_PROMPT = _prompt("RUN_CONTEXT_PROMPT")
TASK_DISCOVERY_PROMPT = _prompt("TASK_DISCOVERY_PROMPT")
TASK_TOOLS_PROMPT = _prompt("TASK_TOOLS_PROMPT")
PR_SIGNATURE_PROMPT = _prompt("PR_SIGNATURE_PROMPT")
TASK_REPO_PROMPT = _prompt("TASK_REPO_PROMPT")
TASK_REPOS_PROMPT = _prompt("TASK_REPOS_PROMPT")
CHAT_PROMPT = _prompt("CHAT_PROMPT")
CHAT_REPO_PROMPT = _prompt("CHAT_REPO_PROMPT")
CHAT_NO_REPO_PROMPT = _prompt("CHAT_NO_REPO_PROMPT")
CHAT_REPOS_PROMPT = _prompt("CHAT_REPOS_PROMPT")
TITLE_PROMPT = _prompt("TITLE_PROMPT")


def fill_prompt(template: str, values: Mapping[str, str]) -> str:
    """Substitutes the {name} placeholders, and leaves other braces alone."""
    for name, value in values.items():
        template = template.replace("{" + name + "}", value)
    return template


def secrets_prompt(secrets: Sequence[SecretEnv]) -> str:
    """Names the variables the sandbox's commands find, without their values."""
    if not secrets:
        return ""
    return fill_prompt(
        SECRET_PROMPT, {"names": ", ".join(secret.name for secret in secrets)}
    )


def secrets_prompt_for(provider: object, secrets: Sequence[SecretEnv]) -> str:
    """Only when the sandbox's commands get them, which the workspace provider's
    don't."""
    if not callable(getattr(provider, "set_secret_env", None)):
        return ""
    return secrets_prompt(secrets)


def join_prompts(
    mode: Sequence[str],
    sandbox: str,
    integrations: Sequence[ApiIntegration],
    skills: Sequence[Skill],
    end: Sequence[str] = (),
) -> str:
    """BASE_PROMPT comes first and states its own precedence, so later parts, such as
    the user's own instructions, can't remove it."""
    parts = [BASE_PROMPT, *mode, sandbox]
    if integrations:
        parts.append(INTEGRATION_PROMPT)
    if skills:
        # The agent searches them with its tools, so the prompt doesn't list them
        parts.append(SKILL_PROMPT)
    parts.extend(end)
    return "\n\n".join(part.strip() for part in parts if part.strip())
