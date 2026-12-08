# loom.code

loom.code is a coding agent harness that runs software engineering tasks in the background. Hand it a bug fix, a dependency bump, a review, or a maintenance chore, and it works in an isolated VM on your Mac, then leaves the result on a branch and pull request for you to review.

It's built for the small, repetitive work you'd rather not context-switch for.

## What you can hand off

- **Routine bug fixing** — reproduce a failure, make the fix, and run the project's checks.
- **Routine software version patching** — bump dependencies, update APIs, and fix the fallout.
- **Pull request reviews** — read a change, look for problems, and report back.
- **Small maintenance tasks** — cleanups, test updates, and other work that keeps piling up.

Run a task once, or give it a cron schedule. Schedules can run at most hourly and only while the app's worker is running. A run missed while the Mac was asleep or busy happens once, not as a backlog.

## Work from your tracker

API integrations let the agent call the systems you already use with its own HTTP requests, which takes fewer tokens than dedicated tools or MCP servers. Add an API's name, description, base URL and bearer token, and the agent can, for example:

- scan a Jira project, pick up issues, implement them, and open pull requests;
- triage issues, summarizing user impact and estimating the effort to fix them.

The agent never sees the token: its `authenticated_curl` tool adds it, and only sends it to URLs under the base URL. Tokens are encrypted on your machine. GitHub repositories are connected with a personal access token.

## Isolation

Every task and chat gets its own [Lima](https://lima-vm.io) VM, cloned from a Debian 13 base image with Python, Go, Node.js, Rust, and common build tools. The VM mounts only the run's workspace folder, runs the agent as root inside the VM, and is stopped and deleted when the run ends. Your home folder is not mounted.

The sandbox can be turned off, but then commands run directly on your Mac. Only do that for repositories and models you trust.

## Platform and requirements

- **macOS on Apple silicon (arm64).** Apple silicon is the supported and tested platform; Intel Macs are untested.
- Lima for the sandbox.
- Any OpenAI-compatible LLM server.
- The worker runs as a launchd agent, so scheduled work keeps running after you close the window. It pauses while the Mac is asleep or you're logged out.
- Tasks, chats, and settings are stored locally in an encrypted SQLite database ([SQLCipher](https://github.com/sqlcipher/sqlcipher)) under `~/.loom-code/data`, with its key file next to it. Task files stay in `~/.loom-code/sandbox`.

## How it works

A task names a repository and what to do. The worker checks out the repository in the sandbox, runs the agent with your LLM server and enabled tools, and verifies the change. Code changes go to an `agent/<short-name>` branch, never the default branch, with a pull request for you to review. One run happens at a time. There's also a chat for interactive work, with the same sandbox and tools.

## Run it

Requires Node.js, [uv](https://docs.astral.sh/uv/), Rust, Lima, Xcode command line tools, and a `backend/.env` (see `backend/.env.example`).

```sh
./run.sh
```

To build an installable macOS app:

```sh
cd build
uv run package   # build/dist/*.dmg and *.pkg
```

## Documentation

- [docs/architecture.md](docs/architecture.md) — app components, database models, sandbox design
- [ui/README.md](ui/README.md) — desktop app, settings, sandbox, sidecars
- [backend/README.md](backend/README.md) — API, worker, evals, sandbox cleanup
- [build/README.md](build/README.md) — packaging, signing, notarization
