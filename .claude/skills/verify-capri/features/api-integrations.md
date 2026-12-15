# API integrations

A user saves the APIs the agent may call: a name and description the agent reads, a base URL, and a bearer token. The token is saved encrypted and never shown again. The agent lists them with `discover_api_integrations`, and calls them with `authenticated_curl`, which adds the token and only sends it to URLs under the base URL.

## Sub-features

- `api-empty` shows an empty page with a `New API integration` button when there are none.
- `api-create` saves one from the form: name, description, base URL, `Bearer token` as the only authentication method, and the secret.
- `api-secret` never returns the secret, and stores it encrypted.
- `api-duplicate` refuses a name another one has.
- `api-delete` deletes one, after confirmation.
- `api-agent` gives the agent `discover_api_integrations` and `authenticated_curl` while there's at least one.

## How to get to it (user POV)

- Choose `Settings` at the bottom of the sidebar, then the `API integrations` tab.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Only use the fake secret below.

Steps:

- **See the empty page.** Run `v click link "API integrations"`, `v wait "No API integrations yet"` and `v capture api-integrations/empty`.
- **Check there are no tools yet.** Run `v click link "New chat"`, `v fill "Message" "Before [api]"`, `v click button "Send"`, `v wait "Stub reply: no API integrations" 60` and `v capture api-integrations/no-tools`.
- **Add one.** Run `v click link "API integrations"`, `v click link "New API integration"`, `v wait "Authentication method"`, `v fill "Name" "GitLab"`, `v fill "Description" "Issues and merge requests"`, `v fill "Base URL" "https://gitlab.example.com/api/v4/"`, `v fill "Secret" "glpat-verify-secret"`, `v capture api-integrations/form`, `v click button "Save New API integration"`, `v wait "Issues and merge requests"` and `v capture api-integrations/list`. It's listed with `https://gitlab.example.com/api/v4 · Bearer token`, without the trailing slash.
- **Check the secret.** Run `v api GET /api-integrations` and `v db "SELECT name, secret LIKE '%glpat%' AS plaintext FROM api_integrations"`. The API has no `secret`, and `plaintext` is 0.
- **Use it in a chat.** Run `v click link "New chat"`, `v fill "Message" "Which APIs [api]"`, `v click button "Send"`, `v wait "Stub reply: APIs" 60`, `v capture api-integrations/discovered` and `v logs llm`. The reply lists GitLab with its description and base URL, but not its secret, and the request's `tools` include `discover_api_integrations` and `authenticated_curl`.
- **Try the same name.** Run `v click link "API integrations"`, `v click link "New API integration"`, `v fill "Name" "GitLab"`, `v fill "Description" "Again"`, `v fill "Base URL" "https://a.example.com"`, `v fill "Secret" "x"`, `v click button "Save New API integration"`, `v wait "Another API integration has this name"` and `v capture api-integrations/duplicate`.
- **Delete it.** Run `v click link "All API integrations"`, `v click button "Delete GitLab"`, `v wait "Delete GitLab?"`, `v click button "Delete"`, `v wait "No API integrations yet"`, `v capture api-integrations/deleted` and `v db "SELECT COUNT(*) AS n FROM api_integrations"`. `n` is 0.

## Gotchas

- The stub never calls `authenticated_curl`, since it needs the sandbox. `test_urls_are_under_the_base_url`, `test_other_urls_are_refused` and `test_bad_requests_are_refused` in `backend/tests/api_integration/test_api_integration.py` cover its refused URLs and requests. Report it as not verified live.
- The confirmation's `Delete` button has the same name as the button that opens it. Wait for the question before choosing it.
- Each `Save` button is named after its card, so the form's is `Save New API integration`.
