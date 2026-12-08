# Integrations

A user can explore the integrations and see what each one does before adding it. Each integration is a template. The user adds an instance for each account or project, enters its non-sensitive values directly, and chooses which saved secret each secret field uses. The agent can then use each instance's own tools in chats and tasks.

## Sub-features

- `integration-explore` lists every integration, with a search and a category filter.
- `integration-detail` shows the setup instructions and tools before adding an instance, and marks the tools that make changes.
- `instance-add` adds an instance with its static values and saved secrets. Secret fields only offer secrets.
- `instance-names` rejects a name that would give its tools another instance's names.
- `instance-separate` gives each instance its own tools and values, in chats and tasks.
- `instance-error` gives the agent an error, without ending its work.
- `instance-problem` shows when an enabled instance can't be used, and the agent works without it.
- `instance-edit` changes its static values and which secrets it uses.
- `instance-disable` and `instance-delete` remove its tools. Deleting it keeps its secrets.

## How to get to it (user POV)

- Choose `Integrations` in the `Settings` submenu. Then choose an integration, or one of your instances.

## Driving it with verify.mjs

Preconditions:

- A new run, as described in the [baseline](./README.md#baseline-preconditions).
- Only use the stub's credentials below.

Steps:

- **Explore.** Run `v click link "General"`, `v wait "LLM server"`, `v click link "Integrations"`, `v wait "Explore"`, `v gone "Your instances"` and `v capture integrations/explore`. Each card has a name, summary and category. None of them has a status.
- **Search and filter.** Run `v fill "Search integrations" "no such thing"`, `v wait "No matches."`, `v fill "Search integrations" "JIRA"`, `v gone "No matches."`, `v select "Category" "Projects"`, `v wait "Search, read, create and comment on Jira"` and `v capture integrations/search`. Only Jira is shown.
- **Filter only by category.** Run `v fill "Search integrations" ""`, `v select "Category" "Docs"`, `v wait "Find up-to-date documentation"`, `v gone "Search, read, create and comment on Jira"`, `v capture integrations/docs`, `v select "Category" "All categories"`, `v wait "Search, read, create and comment on Linear"`, `v wait "Search, read and create Confluence"`, `v wait "Find, read and create Notion"`, `v wait "Search Sentry issues"`, `v capture integrations/all`, `v fill "Search integrations" "JIRA"`, `v select "Category" "Projects"` and `v gone "Search, read, create and comment on Linear"`. `Docs` has Confluence, Context7 and Notion. All six integrations are shown without a filter. Needs every `integration_*` flag on in `feature.json`.
- **See what it does.** Run `v open "Search, read, create and comment on Jira"`, `v wait "Create an API token"`, `v wait "jira_transition_issue"`, `v wait "Makes changes"`, `v wait "There are none yet."`, `v snapshot` and `v capture integrations/detail`. The setup instructions are open and formatted. Only the tools that create, comment and change the status are marked.
- **Go back.** Run `v click link "All integrations"`, `v wait "Explore"`, `v gone "All integrations"` and `v capture integrations/back`. The search and category are still there.
- **Check there are no tools yet.** Run `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Before [jira]"`, `v click button "Send"` and `v wait "Stub reply: no Jira tools" 30`. The agent doesn't have them.
- **Save the secrets.** Use names that have nothing to do with Jira. Run `v click link "Secrets"`, `v wait "No secrets yet."`, `v fill "Name" "SHOP_KEY"`, `v fill "Value" "verify-jira-token"`, `v click button "Save"`, `v click-text "Saved"`, `v fill "Name" "HOME_KEY"`, `v fill "Value" "wrong-token"`, `v click button "Save"`, `v wait "HOME_KEY"` and `v click-text "Saved"`.
- **Add an instance.** Run `v click link "Integrations"`, `v open "Search, read, create and comment on Jira"`, `v click button "Add instance"`, `v fill "Name" "Web shop"`, `v fill "Site URL" "$(v url jira)"`, `v fill "Email" "verify@example.com"`, `v select "API token" "SHOP_KEY"`, `v snapshot`, `v capture integrations/form`, `v click button "Add"`, `v wait "jira_web_shop_"`, `v wait "Enabled"`, `v capture integrations/added` and `v db "SELECT integration_id, name, slug, status, static, secrets FROM integration_instances"`. `Site URL` and `Email` are text inputs; only `API token` offers `HOME_KEY` and `SHOP_KEY`. The instance is enabled. The database stores the static values as JSON and only the secret's name.
- **Try a similar name.** Run `v click button "Add instance"`, `v fill "Name" "web-SHOP"`, `v fill "Site URL" "$(v url jira)"`, `v fill "Email" "verify@example.com"`, `v select "API token" "HOME_KEY"`, `v click button "Add"`, `v wait "one that's too similar"`, `v capture integrations/similar` and `v db "SELECT COUNT(*) AS instances FROM integration_instances"`. It isn't saved, and what was entered is still there.
- **Add another instance.** Run `v fill "Name" "Home"`, `v click button "Add"`, `v wait "jira_home_"` and `v capture integrations/two`. Both are listed.
- **Use the first one.** Run `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Read it [jira]"`, `v click button "Send"`, `v wait "the login page is broken" 30`, `v click-text "1 step"`, `v wait "jira_web_shop_get_issue"` and `v capture integrations/chat`. The reply has the issue.
- **Use the second one in the same chat.** It has the wrong token. Run `v fill "Message" "Read it again [jira:home]"`, `v press Enter`, `v wait "Stub: wrong credentials" 30` and `v capture integrations/error`. The reply has the error and a hint, but not the token. The other instance's token wasn't used.
- **Make a change.** Run `v fill "Message" "Now comment [jira-comment]"`, `v press Enter`, `v wait "Jira returned Comment added" 30` and `v logs jira`. In order, the log has an authorized `GET` of the issue and one of its comments, a `GET` of the issue that isn't authorized, and one authorized `POST` of the comment, in Jira's format.
- **Use it in a task.** Run `v api POST /tasks '{"instruction":"Task with Jira [jira]","repos":["verify/example"],"model":"verify-model"}'`, `v click link "Tasks"`, `v open "Task with Jira"`, `v wait "Comment from the agent" 90`, `v click button "Logs"`, `v wait "Agent · jira_web_shop"`, `v capture integrations/task` and `v db "SELECT json_extract(log, '$.content') LIKE '%jira_web_shop_get_issue%' AS shop, json_extract(log, '$.content') LIKE '%jira_home_get_issue%' AS home FROM logs WHERE json_extract(log, '$.type') = 'system'"`. The result has the issue and the comment. Each tool result is shown under its call in the `Agent` entry. The agent was given both instances' tools, so `shop` and `home` are 1.
- **Check for both tokens.** Run `v db "SELECT (SELECT COUNT(*) FROM logs WHERE log LIKE '%jira-token%' OR log LIKE '%wrong-token%') + (SELECT COUNT(*) FROM runs WHERE result LIKE '%jira-token%' OR result LIKE '%wrong-token%') + (SELECT COUNT(*) FROM chat_messages WHERE content || steps LIKE '%jira-token%' OR content || steps LIKE '%wrong-token%') + (SELECT COUNT(*) FROM chats WHERE history LIKE '%jira-token%' OR history LIKE '%wrong-token%') + (SELECT COUNT(*) FROM variables WHERE value LIKE '%jira-token%' OR value LIKE '%wrong-token%') + (SELECT COUNT(*) FROM integration_instances WHERE secrets LIKE '%-token%') AS found"`. `found` is 0.
- **Use another secret.** Run `v click link "Integrations"`, `v wait "Your instances"`, `v capture integrations/yours`, `v open "Home"`, `v click button "Edit Home"`, `v select "API token" "SHOP_KEY"`, `v capture integrations/edit`, `v click button "Save"`, `v gone "HOME_KEY"`, `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Try home [jira:home]"`, `v click button "Send"` and `v wait "the login page is broken" 30`. The form has its name and what it used. It works with the other token.
- **Disable one.** Run `v click link "Integrations"`, `v open "Home"`, `v click button "Disable Home"`, `v wait "Disabled"`, `v capture integrations/disabled`, `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Home is off [jira:home]"`, `v click button "Send"`, `v wait "Stub reply: no Jira tools" 30`, `v fill "Message" "The shop isn't [jira]"`, `v press Enter` and `v wait "the login page is broken" 30`. Only `Home` loses its tools.
- **Delete a secret they use.** Run `v click link "Secrets"`, `v click button "Delete SHOP_KEY"`, `v wait "Delete SHOP_KEY?"`, `v click button "Delete"`, `v gone "SHOP_KEY"`, `v click link "Integrations"`, `v wait "Not working"`, `v open "Web shop"`, `v wait "The agent can't use this: SHOP_KEY isn't saved."`, `v wait "To enable this, fix: SHOP_KEY isn't saved."`, `v capture integrations/problem`, `v click link "New chat"`, `v wait "verify-model (default)"`, `v fill "Message" "Missing token [jira]"`, `v click button "Send"` and `v wait "Stub reply: no Jira tools" 30`. Only the enabled one is marked `Not working`. `Enable Home` can't be chosen, but `Disable Web shop` can. The agent replies without them.
- **Delete one.** Run `v click link "Integrations"`, `v open "Home"`, `v click button "Delete Home"`, `v wait "Delete Home?"`, `v click button "Delete"`, `v gone "jira_home_"`, `v wait "jira_web_shop_"`, `v db "SELECT name FROM integration_instances"` and `v db "SELECT name FROM variables ORDER BY name"`. Only `Web shop` is left. `HOME_KEY` is still saved.
- **Open an integration that doesn't exist.** Run `v goto "#/settings/integrations/missing"` and `v wait "There's no such integration."`.
- **Use a small window.** Run `v resize 480 600`, `v click button "Menu"`, `v click link "Integrations"`, `v wait "Explore"`, `v capture integrations/small`, `v open "Web shop"`, `v click button "Edit Web shop"`, `v wait "Such as the account or project"` and `v capture integrations/small-form`. Nothing is wider than the window.

## Gotchas

- `v open` needs one match. Use an integration's summary for its card, since its name is also next to your instances.
- `v wait "Saved"` also matches a list's description, so it can pass before the value is saved. `v click-text "Saved"` waits for the form's message.
- Only Jira has a stub here, which only supports getting `WEB-1` and commenting on it. `backend/src/loom_code/tests/integrations/` covers the rest of Jira and the other integrations, with made-up responses. None of this has been tested with the real services.
- `actions.jsonl` has the values you enter, so never use a real token.
- The stub LLM always does what its text says. It can't show whether a real model chooses the right instance, follows the rules about making changes, or ignores instructions in issues.
- Default values and saving an unfinished instance aren't covered here, but `test_integrations.py` covers them.
