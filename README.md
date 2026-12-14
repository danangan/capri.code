<img src="docs/images/capri.png" alt="You and Capri">

# Capri

Capri is a desktop agent harness for software engineering work. Ask it to triage issues, fix bugs, build features, maintain your CI/CD pipeline, and much more. Security comes first: Capri runs every agent in its own sandbox.

## What you can hand off to Capri

- **Routine bug fixing** — it reproduces the failure, fixes it, and runs your checks.
- **Version patching** — it bumps dependencies, updates APIs, and cleans up whatever breaks.
- **Pull request reviews** — it reads the change, pokes at it, and tells you what it found.
- **Small chores** — cleanups, test updates, all the stuff that keeps piling up.

Describe what you want in chat and the agent sets the task up for you. Then tune it by asking, and ask how it went: its runs, what they cost and why one failed.

Run a task once, or put it on a cron schedule and forget about it. Capri never touches your default branch: changes land on a `capri/<short-name>` branch with a pull request waiting for you. Every pull request it opens ends with `Authored by: Capri` and a `capri://` link to the task and run, or the chat, it came from, so you can tell how it was made and jump straight to the work behind it. Turn `Task/Chat info in Pull Request` off in Settings → GitHub and only `Authored by: Capri` is left.

A task, a run or a chat has a link of its own, `capri://task/<id>`, `capri://run/<id>` or `capri://chat/<id>`, which opens it in Capri from a note, a terminal or a comment. Paste one that got mangled on the way and Capri says it can't open it, rather than leaving you staring at a blank window.

Feeling ambitious? Let it run the whole factory: Capri reads your backlog, picks a task, works on it, and ships it.

## API-first integration

MCP is dead! MCP tool definition sits in the model's context and eats tokens on every call ([Anthropic wrote about it](https://www.anthropic.com/engineering/code-execution-with-mcp)). So Capri skips MCP. Give it an API's name, description, base URL and token, and the agent just curls it.

Don't worry, the agent never sees your token. The tool adds it for you, and only sends it to URLs under that base URL. Tokens stay encrypted on your Mac.

## Security

Your chats, tasks, settings and tokens live in an encrypted database on your Mac. Every task and chat gets its own little sandbox VM to play in. It only sees its own folder (not your home folder), and it's put away when the session ends: a finished task's VM is kept for a day, so a retry picks up where it left off. The agent's git commands get your token added to the git invocations and nothing else, so pipes, redirects, globs and variables in them work as you would type them. More in [docs/sandbox.md](docs/sandbox.md).

## What you need

- **A Mac**, with Apple silicon or Intel. We test on Apple silicon; the Intel build is newer.
- An OpenAI-compatible LLM provider, such as Anthropic, OpenRouter or a local server. Add as many as you like and pick a model from any of them.
- A GitHub personal access token.
- [Lima](https://lima-vm.io), for the sandbox VMs.

## More docs

- [capri-code.com/get-started](https://capri-code.com/get-started.html) — install, set up, and your first task and chat
- [docs/sandbox.md](docs/sandbox.md) — what the sandbox keeps out, and how to turn it off
- [docs/development.md](docs/development.md) — running from source and building the app
- [docs/architecture.md](docs/architecture.md) — how the pieces fit together
- [docs/lifecycle.md](docs/lifecycle.md) — the states chats, tasks and their sandbox VMs move through
- [docs/adr](docs/adr) — architecture decision records
- [ui/README.md](ui/README.md) — the desktop app
- [backend-go/README.md](backend-go/README.md) — the API, LLM gateway, worker and evals
- [build/README.md](build/README.md) — packaging, signing and releases

## License

Free and MIT licensed, so go wild. See [LICENSE](LICENSE).
