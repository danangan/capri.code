# Hacking on capri

## Run it from source

You'll need Node.js, [uv](https://docs.astral.sh/uv/), Go 1.26, Rust, [Lima](https://lima-vm.io), the Xcode command line tools, and a `backend/.env` (copy `backend/.env.example` to start). Then:

```sh
./run.sh
```

The app runs the Go backend. The old Python one is still around: set `CAPRI_BACKEND=python`
to run it instead:

```sh
CAPRI_BACKEND=python ./run.sh
```

You can also put `CAPRI_BACKEND=python` in the app's `.env` (or `CAPRI_ENV_FILE`), or write
`python` to the `backend` file in the app's data folder:

```sh
echo CAPRI_BACKEND=python >> backend/.env   # from source
echo python > ~/.capri-dev/backend          # the same, without an env file
```

For the installed app, the `.env` is at `~/Library/Application Support/com.capri.desktop/.env`.

The app reads the choice when it starts the API and worker, so restart it after changing
it. Both backends use the same data folder, but each keeps its own encrypted database:
`data/capri.db` for Python and `data/capri-go.db` for Go, so switching never upgrades,
reads or changes the other one's data. Heads up: that also means chats, tasks and settings
from before the switch to Go stay in the Python database, so they don't show up in the Go one.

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
- Tasks, chats and settings live in an encrypted SQLite database ([SQLCipher](https://github.com/sqlcipher/sqlcipher)) under `~/.capri/data`, with its key right next to it (`capri.db`/`capri.key` for Python, `capri-go.db`/`capri-go.key` for Go). Running from source uses `~/.capri-dev` instead, so dev never touches the installed app's data — and both can run at once.
- Logs are in `~/.capri/logs` (`api.log`, `worker.log`, `migrate.log`), or `~/.capri-dev/logs` from source. From source they also stream to your terminal.
- The dev worker is its own launchd agent, so opening the dev app doesn't replace the installed app's worker.

Want the deep dive? Try [architecture.md](architecture.md), [ui/README.md](../ui/README.md), [backend/README.md](../backend/README.md) and [backend-go/README.md](../backend-go/README.md).
