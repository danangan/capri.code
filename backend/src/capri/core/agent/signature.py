"""The signature at the end of each pull request the agent opens."""

from .prompts import PR_SIGNATURE_PROMPT, fill_prompt

SIGNATURE_AUTHOR = "Authored by: Capri"
# For the eye only: the link itself has the full id
SIGNATURE_ID_LENGTH = 5

SIGNATURE_ONLY_RULE = (
    "The signature belongs on a pull request you open, and nowhere else: don't add it"
    " to an issue, a comment, a commit message, a branch name or a pull request you"
    " didn't open."
)
SIGNATURE_ID_RULE = (
    "Keep the lines exactly as written: the label, the 5-character link text, and the"
    " item's full id in the link. The links are `capri://` deep links that open the"
    " item in the app. " + SIGNATURE_ONLY_RULE
)


def signature_id(id: str) -> str:
    return id[:SIGNATURE_ID_LENGTH]


def task_run_signature(task_id: str, run_id: str, ids: bool) -> str:
    if not ids:
        return _signature()
    return _signature(
        f"Task: [{signature_id(task_id)}](capri://tasks/{task_id})",
        f"Run: [{signature_id(run_id)}](capri://runs/{run_id})",
    )


def chat_signature(chat_id: str, ids: bool) -> str:
    if not ids:
        return _signature()
    return _signature(f"Chat: [{signature_id(chat_id)}](capri://chats/{chat_id})")


def _signature(*lines: str) -> str:
    text = "\n".join([SIGNATURE_AUTHOR, *lines])
    rule = SIGNATURE_ID_RULE if lines else SIGNATURE_ONLY_RULE
    return fill_prompt(PR_SIGNATURE_PROMPT, {"signature": text, "rule": rule})
