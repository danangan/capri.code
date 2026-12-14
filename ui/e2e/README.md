# End-to-end tests

[Playwright](https://playwright.dev/docs/intro) tests that drive the real UI, API, LLM gateway, worker and SQLite database. From `ui/`:

```sh
pnpm test:e2e                      # every spec, 4 at a time (E2E_WORKERS=n to change)
pnpm test:e2e skills               # specs whose file name matches
pnpm test:e2e --grep "deletes it"  # tests whose title matches
pnpm exec playwright show-report e2e/report
```

Needs Node 22.19+, Google Chrome, Go and [Lima](https://lima-vm.io/) (chats and tasks check for `limactl`, though nothing starts a VM).

## How it works

Each `*.e2e.ts` file is one journey. `setUpApp()` gives it an isolated app from the [verify-capri](../../.claude/skills/verify-capri/SKILL.md) harness: its own home folder, database, LLM gateway, API, worker, Vite server and [stub LLM provider](../../.claude/skills/verify-capri/scripts/fake-llm.mjs), which never touch `~/.capri`. The provider is saved as `verify`, so models are `verify/verify-model` and `verify/verify-model-2`. Files run in parallel; a file's tests run in order and share its app and page, so a failure skips the rest of the file.

The page talks to the API through [bridge.mjs](../../.claude/skills/verify-capri/scripts/bridge.mjs), which stands in for the Tauri shell. The native window, Tauri plugins and packaged builds aren't covered.

The message or instruction picks the stub's reply, such as `[calc]`, `[slow]` or `[fail]`: see the table in verify-capri's SKILL.md.

## Writing a test

- Use the fixtures from [support/test.ts](support/test.ts): `page`, and `app` for setup and checks the page can't show, such as `app.api(...)`, `app.db(sql)`, `app.llmRequests()`, `app.restart('worker')`, and `app.fail`, `app.delay` or `app.respond` for the page's next request to a path.
- Find elements as a user would: `page.getByRole(role, { name, exact: true })`, `page.getByLabel(label, { exact: true })`, or `text(page, 'Some text')` for the first visible match.
- Use web-first assertions (`await expect(locator).toBeVisible()`), and `expect.poll` for state the page or worker saves asynchronously.
- Every test fails if the page sends more than 30 API requests a second, which catches refetch loops.
- On failure, the report has a screenshot and the page's ARIA tree.
