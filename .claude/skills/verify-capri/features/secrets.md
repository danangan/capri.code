# Secrets

A user saves values under environment variable names, with what each is for, so the agent's commands can find them without the user pasting them into a task. The value is saved encrypted and never shown again. The agent's commands then find each one in the environment of its sandbox.

## Sub-features

- `secret-empty` shows an empty page with a `New secret` button when there are none.
- `secret-create` saves one from the form: a name like an environment variable, a description and a value.
- `secret-value` never returns the value, and stores it encrypted.
- `secret-edit` changes the name and the description without a value, and replaces the value with one.
- `secret-duplicate` refuses a name another one has.
- `secret-agent` lets the agent list the saved secrets' names and descriptions with `list_secrets`, never their values, and only when there are some.
- `secret-delete` deletes one, after confirmation.
- `secret-needs-sandbox` says the secrets aren't used while the sandbox is off, and turns off with it on.

## How to get to it (user POV)

- Choose `Settings` at the bottom of the sidebar, then the `Secrets` tab.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Only use the fake value below.

Steps:

- **See the empty page.** Run `v click link "Secrets"`, `v wait "No secrets yet"` and `v capture secrets/empty`.
- **Add one.** Run `v click link "New secret"`, `v wait "New secret"`, `v fill "Name" "OPENAI_API_KEY"`, `v fill "Description" "The OpenAI key the evals run with"`, `v fill "Value" "sk-verify-secret-value"`, `v capture secrets/form`, `v click button "Save"`, `v wait "The OpenAI key the evals run with"` and `v capture secrets/list`. It's listed under `OPENAI_API_KEY`, without its value.
- **Check the value.** Run `v api GET /secrets` and `v db "SELECT name, value LIKE '%sk-verify%' AS plaintext FROM agent_secrets"`. The API has no `value`, and `plaintext` is 0.
- **Change the name without a value.** Run `v click link "Edit OPENAI_API_KEY"`, `v wait "Edit OPENAI_API_KEY"`, `v fill "Name" "OPENAI_KEY"`, `v click button "Save"`, `v wait "OPENAI_KEY"` and `v db "SELECT name, value LIKE '%sk-verify%' AS plaintext FROM agent_secrets"`. The new name is listed, and the value wasn't written in plaintext again.
- **Let the agent list them.** Run `v click link "New chat"`, `v fill "Message" "Which keys [secrets]"`, `v press Enter`, `v wait "Stub reply: secrets" 30`, `v capture secrets/agent` and `v db "SELECT content LIKE '%OPENAI_KEY%' AS lists_name, content LIKE '%sk-verify%' AS leaks_value FROM chat_messages WHERE content LIKE 'Stub reply: secrets%'"`. `lists_name` is 1 and `leaks_value` is 0. Then run `v click link "Secrets"`.
- **Try the same name.** Run `v click link "New secret"`, `v fill "Name" "OPENAI_KEY"`, `v fill "Description" "Again"`, `v fill "Value" "x"`, `v click button "Save"`, `v wait "Another secret has this name"` and `v capture secrets/duplicate`.
- **Refuse a name that isn't a variable's.** Run `v click link "All secrets"`, `v click link "New secret"`, `v fill "Name" "not a name"`, `v fill "Description" "Bad"`, `v fill "Value" "x"`, `v click button "Save"`, `v wait "The name must be an environment variable’s name"` and `v capture secrets/bad-name`.
- **Delete it.** Run `v click link "All secrets"`, `v click button "Delete OPENAI_KEY"`, `v wait "Delete OPENAI_KEY?"`, `v click button "Delete"`, `v wait "No secrets yet"`, `v capture secrets/deleted` and `v db "SELECT COUNT(*) AS n FROM agent_secrets"`. `n` is 0.

## Gotchas

- The page's warning shows only while the sandbox is off, so check it with the sandbox off, then on.
- A task's commands finding a secret is the agent's prompting, not this page: this page covers the saved data and the UI.
- The confirmation's `Delete` button has the same name as the button that opens it. Wait for the question before choosing it.
- A saved secret's field shows the saved-value placeholder. Leaving it empty keeps the value; it isn't cleared.
