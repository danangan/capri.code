# Development

## Run from source

Requires Node.js, [uv](https://docs.astral.sh/uv/), Rust, [Lima](https://lima-vm.io), Xcode command line tools, and a `backend/.env` (see `backend/.env.example`).

```sh
./run.sh
```

## Build the macOS app

```sh
cd build
uv run package   # build/dist/*.dmg and *.pkg
```

Signing, notarization and GitHub releases: [build/README.md](../build/README.md).

## How the app runs

- The worker runs as a launchd agent, so scheduled work keeps running after you close the window. It pauses while the Mac is asleep or you're logged out.
- Schedules run at most hourly. A run missed while the Mac was asleep or busy happens once, not as a backlog. One run happens at a time.
- Tasks, chats, and settings are stored in an encrypted SQLite database ([SQLCipher](https://github.com/sqlcipher/sqlcipher)) under `~/.capri/data`, with its key file next to it.

More: [architecture.md](architecture.md), [ui/README.md](../ui/README.md), [backend/README.md](../backend/README.md).
