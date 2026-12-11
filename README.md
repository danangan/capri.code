# capri

capri is your background coding buddy. Give it the boring stuff and get back to the fun stuff:

- **Routine bug fixing** — it reproduces the failure, fixes it, and runs your checks.
- **Version patching** — it bumps dependencies, updates APIs, and cleans up whatever breaks.
- **Pull request reviews** — it reads the change, pokes at it, and tells you what it found.
- **Small maintenance chores** — cleanups, test updates, all the stuff that keeps piling up.

Run a task once, or put it on a cron schedule and forget about it. capri never touches your default branch: changes land on a `capri/<short-name>` branch with a pull request waiting for you.

Feeling ambitious? Build your own little software factory: capri reads your backlog, picks a task, works on it, and ships it.

## API-first integration

MCP is dead! Okay, maybe not dead, but it's hungry: every MCP tool definition sits in the model's context and eats tokens on every call ([Anthropic wrote about it](https://www.anthropic.com/engineering/code-execution-with-mcp)). So capri skips MCP. Give it an API's name, description, base URL and token, and the agent just curls it.

Don't worry, the agent never sees your token. The tool adds it for you, and only sends it to URLs under that base URL. Tokens stay encrypted on your Mac.

## Isolation

Every task and chat gets its own little sandbox VM to play in. It only sees its own folder (not your home folder), and it's put away when the session ends: a finished task's VM is kept for a day, so a retry picks up where it left off. More in [docs/sandbox.md](docs/sandbox.md).

## What you need

- **A Mac**, with Apple silicon or Intel. We test on Apple silicon; the Intel build is newer.
- An OpenAI-compatible LLM server.
- A GitHub personal access token.
- [Lima](https://lima-vm.io), for the sandbox VMs.

## More docs

- [docs/get-started.md](docs/get-started.md) — install, set up, and your first chat and task
- [docs/sandbox.md](docs/sandbox.md) — what the sandbox keeps out, and how to turn it off
- [docs/development.md](docs/development.md) — running from source and building the app
- [docs/architecture.md](docs/architecture.md) — how the pieces fit together
- [docs/lifecycle.md](docs/lifecycle.md) — the states chats, tasks and their sandbox VMs move through
- [ui/README.md](ui/README.md) — the desktop app
- [backend-go/README.md](backend-go/README.md) — the API, worker and evals
- [build/README.md](build/README.md) — packaging, signing and releases

## License

MIT, so go wild. See [LICENSE](LICENSE).
