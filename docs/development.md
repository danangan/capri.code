# Hacking on capri

## Run it from source

You'll need Node.js, [uv](https://docs.astral.sh/uv/), Rust, [Lima](https://lima-vm.io), the Xcode command line tools, and a `backend/.env` (copy `backend/.env.example` to start). Then:

```sh
./run.sh
```

## Build the Mac app

```sh
cd build
uv run package   # drops a .dmg and a .pkg in build/dist
```

Signing, notarization and GitHub releases live in [build/README.md](../build/README.md).

## Good to know

- The worker runs as a launchd agent, so your schedules keep going after you close the window. It naps when your Mac sleeps or you log out.
- Schedules run at most once a minute. If your Mac was asleep when a run was due, it runs once when it wakes up, with no pile of catch-up runs.
- One run at a time, no juggling.
- Tasks, chats and settings live in an encrypted SQLite database ([SQLCipher](https://github.com/sqlcipher/sqlcipher)) under `~/.capri/data`, with its key right next to it. Running from source uses `~/.capri-dev` instead, so dev never touches the installed app's data — and both can run at once.
- Logs are in `~/.capri/logs` (`api.log`, `worker.log`, `migrate.log`), or `~/.capri-dev/logs` from source. From source they also stream to your terminal.
- The dev worker is its own launchd agent, so opening the dev app doesn't replace the installed app's worker.

Want the deep dive? Try [architecture.md](architecture.md), [ui/README.md](../ui/README.md) and [backend/README.md](../backend/README.md).
