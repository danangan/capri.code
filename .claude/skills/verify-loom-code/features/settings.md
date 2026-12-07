# Settings

A user can set up the LLM server without its saved key being shown again, and is warned before turning off the sandbox.

## Sub-features

- `settings-llm` saves an API key that the agent then uses.
- `settings-secret` encrypts the saved key and hides it in the UI.
- `settings-url` requires the key again when the URL changes.
- `settings-sandbox` warns about turning off the sandbox.
- `settings-github` saves a GitHub token without showing it again. Saving a GitHub App isn't covered.

## How to get to it (user POV)

- Choose `General` in the `Settings` submenu.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Only use the fake key below. The stub logs the keys it receives.

Steps:

- **Open the settings.** Choose `General`. Run `v click link "General"` and `v wait "LLM server"`. The LLM server, GitHub and Sandbox sections are shown. GitHub offers `GitHub App` or `API token`.
- **Save a new key.** Enter a key and press Enter. Run `v fill "API key" "verify-key-2"`, `v capture settings/before`, `v press Enter`, `v wait "Saved"` and `v capture settings/saved`. `Saved` appears and the key field is empty.
- **Check the key is hidden.** Reload the page. Run `v reload`, `v wait "LLM server"`, `v capture settings/reloaded`, `v api GET /config` and `v db "SELECT config LIKE '%verify-key-2%' AS key_is_plaintext FROM user_config"`. The field only shows asterisks, the API doesn't return the key, and `key_is_plaintext` is 0.
- **Use the new key.** Send a chat message. Run `v click link "New chat"`, `v fill "Message" "Check the key"`, `v click button "Send"`, `v wait "Stub reply: ok" 30`, `v capture settings/key-used` and `v logs llm`. The chat gets a reply. Its `/v1/chat/completions` request has `Bearer verify-key-2`.
- **Change only the URL.** Enter another URL without a key and press Enter. Run `v click link "General"`, `v wait "LLM server"`, `v fill "API URL" "http://127.0.0.1:9/v1"`, `v press Enter`, `v capture settings/url-needs-key` and `v api GET /config`. The key field no longer has asterisks, and the API still has the original URL.
- **See the sandbox warning.** Clear the checkbox, but don't save. Run `v click checkbox "Enable sandbox mode"`, `v wait "Without the sandbox, the agent runs directly on your computer"` and `v capture settings/sandbox-warning`. The warning is shown.
- **Discard the change.** Reload the page. Run `v reload`, `v wait "LLM server"`, `v gone "Without the sandbox, the agent runs directly on your computer"`, `v capture settings/sandbox-on` and `v api GET /config`. The checkbox is selected again, and the API still has the sandbox on.
- **Save a GitHub token.** Saving doesn't contact GitHub. Run `v click button "API token"`, `v fill "Personal access token" "verify-github-token"`, `v press Enter`, `v wait "Saved"`, `v capture settings/github-saved`, `v api GET /config`, `v db "SELECT config LIKE '%verify-github-token%' AS token_is_plaintext FROM user_config"`, `v reload`, `v wait "LLM server"` and `v capture settings/github-reloaded`. The API has `auth_type` `token` but not the token, and `token_is_plaintext` is 0. After the reload, `API token` is still chosen and the field only shows asterisks.

## Gotchas

- **Never save with the sandbox off.** Commands would then run directly on the user's computer.
- All three `Save` buttons have the same name. To save the LLM server, press Enter in one of its fields.
- The browser blocks the save if a new URL has no key, so the app doesn't show an error. Screenshots may not include the browser's message. Check that the saved URL hasn't changed.
- Only use the fake token above, and don't enter a real GitHub App key. Saving a GitHub App isn't verified.
