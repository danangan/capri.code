# Settings

A user can set up the LLM providers without a saved key being shown again, and is warned before turning off the sandbox.

## Sub-features

- `settings-about` shows the running release version, or `Development build` for a source build, in the About section at the bottom.
- `settings-sections` lists the General page's sections at the top. Choosing one scrolls to it without changing the page.
- `settings-updates` turns the daily update checks off and on.
- `settings-blank` keeps the saved key when the key field is blank, and the API refuses a blank key or default model.
- `settings-provider` saves a provider's API key that the agent then uses.
- `settings-secret` encrypts the saved key and hides it in the UI.
- `settings-url` requires the key again when the provider's URL changes.
- `settings-provider-add` adds and deletes a provider, and its models appear and disappear with it.
- `settings-provider-type` fills in the name and URL for the chosen provider type, and the gateway sends that type its own headers (Anthropic's `x-api-key` and `anthropic-version`).
- `settings-sandbox` warns about turning off the sandbox.
- `settings-github` saves a GitHub token without showing it again.
- `settings-signature-ids` turns the task, run or chat id lines in a pull request signature off and on, and the choice survives a reload.
- `settings-agent` saves the default model that new chats and tasks start with while a provider lists it.
- `settings-worker` saves how many task runs happen at once, from 1 to 10.
- `settings-quit-warning` saves whether capri warns before quitting while work is running.

## How to get to it (user POV)

- Choose `Settings` at the bottom of the sidebar.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Only use the fake key below. The stub logs the keys it receives.

Steps:

- **Open the settings.** Choose `Settings`. Run `v click link "Settings"` and `v wait "LLM providers"`. The LLM providers, Agent, GitHub, Sandbox and About sections are shown, About last, under a row of section buttons. Run `v click button "About"`, `v wait "Development build"` and `v capture settings/about`. The page scrolls to About, and the address stays `#/settings`.
- **Turn off update checks.** Run `v wait "Updates"`, `v click-text "Check for updates automatically"`, `v click button "Save Updates"`, `v wait "Saved"`, `v capture settings/updates-off`, `v api GET /config`, `v reload`, `v wait "Updates"` and `v snapshot`. The API has `"updater":{"enabled":false`, and after the reload the `Check for updates automatically` checkbox is still unchecked. Check it and save again to turn them back on.
- **Check the version.** Run `v wait "Development build"`, `v capture settings/about` and `v api GET /healthz`. This source build has a null API version, which About shows as `Development build` instead of a blank label. A packaged build shows `v` followed by that API version.
- **Save a new key.** Edit the `verify` provider and enter a key. Run `v click button "Edit verify"`, `v fill "API key" "verify-key-2"`, `v capture settings/before`, `v click button "Save provider"`, `v wait "Saved"` and `v capture settings/saved`. `Saved` appears next to `Add provider`, the form closes, and the key is only ever shown as asterisks.
- **Check the key is hidden.** Reload the page. Run `v reload`, `v wait "LLM providers"`, `v capture settings/reloaded`, `v api GET /config` and `v db "SELECT config LIKE '%verify-key-2%' AS key_is_plaintext FROM user_config"`. The field only shows asterisks, the API doesn't return the key, and `key_is_plaintext` is 0.
- **Use the new key.** Send a chat message. Run `v click link "New chat"`, `v fill "Message" "Check the key"`, `v click button "Send"`, `v wait "Stub reply: ok" 30`, `v capture settings/key-used` and `v logs llm`. The chat gets a reply. Its `/v1/chat/completions` request has `Bearer verify-key-2`.
- **Choose the default model.** The stub must still list the models, so do this before the URL change below. Run `v click link "Settings"`, `v wait "Default model"`, `v click combobox "Default model"`, `v click option "verify-model-2"`, `v click button "Save Agent"`, `v wait "Saved"`, `v capture settings/agent-saved`, `v db "SELECT config LIKE '%\"default_model\":\"verify/verify-model-2\"%' AS model FROM user_config"`, `v click link "New chat"`, `v wait "verify/verify-model-2 (default)" 15` and `v capture settings/agent-new-chat`. `model` is 1, and the new chat's Model shows `verify/verify-model-2 (default)`. New task shows the same.
- **Add and delete a provider.** Run `v click button "Add provider"`, `v fill "Label" "extra"`, `v fill "API URL" "$(v url llm)"`, `v fill "API key" "extra-key"`, `v click button "Add provider"`, `v wait "Saved"`, `v capture settings/provider-added` and `v api GET /config`. The form closes with `Saved`, and the API lists `extra` after `verify`, without its key. Then run `v click button "Delete extra"`, `v wait "Delete extra?"`, `v click button "Delete"`, `v gone "extra"` and `v api GET /config`. Only `verify` is left.
- **Pick a provider type.** Run `v click button "Add provider"`, `v select "Provider" "Anthropic"` and `v capture settings/provider-type`. **Label** shows `anthropic` and **API URL** `https://api.anthropic.com/v1`. Then run `v fill "API URL" "$(v url llm)"`, `v fill "API key" "claude-key"`, `v click button "Add provider"`, `v wait "Saved"`, `v api POST /chats '{"message":"Check the headers","model":"anthropic/verify-model"}'` and `v logs llm`. The API lists `anthropic` with type `anthropic`, and the stub's chat request has `x-api-key: claude-key` and `anthropic-version: 2023-06-01`, without `auth`. Delete it with `v api DELETE /config/providers/anthropic`.
- **Change only the URL.** Enter another URL without a key and save. Run `v click link "Settings"`, `v wait "LLM providers"`, `v click button "Edit verify"`, `v fill "API URL" "http://127.0.0.1:9/v1"`, `v click button "Save provider"`, `v wait "Enter the API key"`, `v capture settings/url-needs-key` and `v api GET /config`. The form shows `Enter the API key, which is required for a new URL`, and the API still has the original URL. Run `v click button "Cancel"`.
- **See the sandbox warning.** Clear the checkbox, but don't save. Run `v click checkbox "Enable sandbox mode"`, `v wait "Without the sandbox, the agent runs directly on your computer"` and `v capture settings/sandbox-warning`. The warning is shown.
- **Discard the change.** Reload the page. Run `v reload`, `v wait "LLM providers"`, `v gone "Without the sandbox, the agent runs directly on your computer"`, `v capture settings/sandbox-on` and `v api GET /config`. The checkbox is selected again, and the API still has the sandbox on.
- **Set how many runs happen at once.** Run `v select "Tasks at once" "3"`, `v capture settings/worker-before`, `v click button "Save Task runs"`, `v wait "Saved"`, `v capture settings/worker-saved`, `v api GET /config` and `v db "SELECT config LIKE '%\"max_concurrent_runs\":3%' AS runs_is_3, config LIKE '%\"max_concurrent_runs\":1%' AS runs_is_1 FROM user_config"`. The API has 3, and so does `runs_is_3` in the database, with `runs_is_1` 0.
- **Check it stays.** Reload the page. Run `v reload`, `v wait "Tasks at once"`, `v capture settings/worker-reloaded`, `v select "Tasks at once" "1"`, `v click button "Save Task runs"`, `v wait "Saved"` and `v api GET /config`. `Tasks at once` shows 3 after the reload, and the API has 1 again, so the later steps run one task at a time.
- **Turn the quit warning off and on.** Run `v click checkbox "Warn me before quitting"`, `v click button "Save Quitting"`, `v wait "Saved"`, `v capture settings/quit-warning-off`, `v api GET /config` and `v db "SELECT config LIKE '%\"disabled\":true%' AS quit_warning_off FROM user_config"`. The API's `quit_warning.disabled` is `true` and `quit_warning_off` is 1. Then run `v click checkbox "Warn me before quitting"`, `v click button "Save Quitting"`, `v wait "Saved"`, `v capture settings/quit-warning-on` and `v api GET /config`. It's `false` again, so the later steps start from the default.
- **Check the status the warning reads.** Run `v api GET /status` and `v capture settings/status-idle`. `running` is `false` when nothing is in progress. The warning itself is in the Tauri shell, which this run replaces, so its dialog, the close button and Cmd+Q aren't reachable here; see the [SKILL](../SKILL.md#evidence) for what stays unverified.
- **Save a GitHub token.** Saving doesn't contact GitHub. Run `v fill "Personal access token" "verify-github-token"`, `v press Enter`, `v wait "Saved"`, `v capture settings/github-saved`, `v api GET /config`, `v db "SELECT config LIKE '%verify-github-token%' AS token_is_plaintext FROM user_config"`, `v reload`, `v wait "LLM providers"` and `v capture settings/github-reloaded`. The API has `github` as `{"signature_ids":true}`, without the token, and `token_is_plaintext` is 0. After the reload, the field only shows asterisks.
- **Turn the id lines off and on.** Saving doesn't contact GitHub. Run `v click checkbox "Task/Chat info in Pull Request"`, `v click button "Save GitHub"`, `v wait "Saved"`, `v capture settings/signature-ids-off`, `v api GET /config`, `v reload` and `v wait "LLM providers"`. The API's `github.signature_ids` is `false`, the token is still saved, and the checkbox is still clear after the reload. Then turn it back on, since the later journeys read the default, and `v api GET /config` is `true` again.
- **Keep the key when it's blank.** Run `v click link "Settings"`, `v wait "LLM providers"`, `v click button "Edit verify"`, `v fill "API key" "   "`, `v click button "Save provider"`, `v wait "Saved"`, `v click link "New chat"`, `v fill "Message" "Still works"`, `v press Enter` and `v wait "Stub reply: ok" 30`. The blank key isn't sent, so the saved one still works.
- **Refuse blank values in the API.** The form can't send them, so check the API. Run `v api PUT /config/providers/verify "{\"api_url\":\"$(v url llm)\",\"api_key\":\"   \"}"` and `v api PUT /config/agent '{"default_model":"   "}'`. Both are 422, with `Enter the API key` and `default_model must not be empty`.

## Gotchas

- **Never save with the sandbox off.** Commands would then run directly on the user's computer.
- Each `Save` button is named after its card, such as `Save Agent`. Pressing Enter in a field also saves its card.
- New chats and tasks need a saved provider. The default model is only preferred while a provider lists it; otherwise the first listed model is used.
- A provider's URL can't change without its key: the API refuses it, and the form says `Enter the API key, which is required for a new URL`. Check that the saved URL hasn't changed.
- Only use the fake token above.
