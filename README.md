# capri

capri runs AI-powered automations that do your software engineering tasks in the background:

- **Routine bug fixing** — reproduce a failure, make the fix, and run the project's checks.
- **Routine software version patching** — bump dependencies, update APIs, and fix the fallout.
- **Pull request reviews** — read a change, look for problems, and report back.
- **Small maintenance tasks** — cleanups, test updates, and other work that keeps piling up.

Run a task once or on a cron schedule. Code changes go to an `agent/<short-name>` branch with a pull request for you to review, never to the default branch.

You can even use capri to build your own software factory: read your product backlog, pick a task, work on it, and release it.

## API-first integration

MCP is dead! capri only supports direct API integrations with a token, because loading MCP tool definitions into the model's context costs tokens on every call ([Anthropic: Code execution with MCP](https://www.anthropic.com/engineering/code-execution-with-mcp)). Add an API's name, description, base URL and bearer token, and the agent calls it with a curl-based tool.

The agent never sees the token: the tool adds it, and only sends it to URLs under the base URL. Tokens are encrypted on your machine.

## Isolation

Every session, task or chat, gets its own sandbox VM to do its work in. The VM sees only that session's folder, not your home folder, and is deleted when the session ends. See [docs/sandbox.md](docs/sandbox.md).

## Platform and requirements

- **macOS on Apple silicon (arm64).** Apple silicon is the supported and tested platform; Intel Macs are untested.
- Any OpenAI-compatible LLM server.
- A GitHub personal access token for your repositories.

## Dependencies

- [Lima](https://lima-vm.io), for the sandbox VMs.

## Further documentation

- [docs/sandbox.md](docs/sandbox.md) — what the sandbox isolates, and turning it off
- [docs/development.md](docs/development.md) — running from source and building the app
- [docs/architecture.md](docs/architecture.md) — app components, database models, sandbox design
- [ui/README.md](ui/README.md) — desktop app, settings, sidecars
- [backend/README.md](backend/README.md) — API, worker, evals, sandbox cleanup
- [build/README.md](build/README.md) — packaging, signing, notarization, releases
