# Backend (Go)

A user can run the app's API and worker on the Go backend instead of Python. The UI,
data and settings behave the same, and the Go backend keeps its own encrypted database.

## Sub-features

- `backend-go-api` serves the token-protected API: health, config, chats, tasks, skills and API integrations.
- `backend-go-chat` streams a chat reply from the Go API, including a tool step and its saved chat.
- `backend-go-worker` runs a task and writes its run, result and logs.
- `backend-go-settings` saves an LLM key through the UI, keeps it out of the API, and uses it for replies.
- `backend-go-restart` keeps chats and tasks after the API or worker restarts.
- `backend-select` chooses Python or Go with `CAPRI_BACKEND`, the app's `.env`, or the `backend` file in the app's data folder. **This needs the Tauri shell, so it can't be driven here.**

## How to get to it (user POV)

- Start the app with `CAPRI_BACKEND=go` (or `CAPRI_BACKEND=go` in its `.env`, or `go` in the `backend` file in `~/.capri` or `~/.capri-dev`), then restart it.
- The app looks the same: chats, tasks, settings, skills and API integrations are in the same places.

## Driving it with verify.mjs

Preconditions:

- A new run with `v up --backend go`, not plain `v up`. Go 1.26 is on the `PATH`.
- `v doctor` with every check `ok`, including `backend is the built Go binary`.
- The Tauri shell is replaced by [tauri-shim.js](../scripts/tauri-shim.js). The backend-selection code itself isn't driven here.
- Go runs use `capri-go.db`, so `v db` isn't available. Check side effects with `v api` and `v logs` instead.

Steps:

- **Check the Go API.** Run `v api GET /config`, `v url api`, `v logs api` and `v logs worker`. The config has the stub LLM server, the API log names the Go run's port, and the worker log has `Worker ready`. Save `v capture backend/api`.
- **Chat through Go.** Run `v click link "New chat"`, `v fill "Message" "[calc]"`, `v click button "Send"`, `v wait "Stub reply: calculator returned 42" 30`, `v wait "1 step"` and `v capture backend/chat`. Then run `v api GET /chats`, `v api GET "/chats?limit=10"` and `v logs llm`. There's one chat, its reply is saved, and the last LLM request went to the stub with `verify-key`.
- **Run a task through the Go worker.** Run `v api POST /tasks '{"instruction":"Go task [calc]","model":"verify-model"}'`. The response has status 202 and an `id`. Run `v click link "Tasks"`, `v open "Go task [calc]"`, `v wait "Stub reply: calculator returned 42" 90` and `v capture backend/task`. The task succeeded, and `v logs worker` has the run.
- **Save and use a key through Go.** Run `v click link "General"`, `v wait "LLM server"`, `v fill "API key" "verify-go-key"`, `v press Enter`, `v wait "Saved"`, `v reload`, `v wait "LLM server"` and `v api GET /config`. The field only shows asterisks, and the API doesn't return the key. Send `v click link "New chat"`, `v fill "Message" "Go key check"`, `v click button "Send"`, `v wait "Stub reply: ok" 30` and `v logs llm`; the last request has `Bearer verify-go-key`.
- **Restart the Go API.** Run `v restart api`, `v reload`, `v wait "Go task [calc]" 30` and `v api GET /chats`. The existing chats are still there, and replies still work.
- **Restart the Go worker.** Run `v api POST /tasks '{"instruction":"After restart [calc]","model":"verify-model"}'`, `v restart worker`, `v click link "Tasks"`, `v open "After restart [calc]"`, `v wait "Stub reply: calculator returned 42" 90` and `v capture backend/restarted`. The worker starts, finds the pending run and finishes it; the task list still has the earlier task.
- **Check the separate database.** Run `v doctor` again, and `v logs worker`. Doctor's `run database exists` check passes for `capri-go.db`, while the Python run's `capri.db` wasn't used. `v db` reports that it supports the Python backend only. Record that.
- **Try the selector's source path.** The Tauri shell reads `CAPRI_BACKEND`, the app's `.env` and the `backend` file. Run `(cd ui/src-tauri && cargo test --locked parses_the_backend_choice runs_the_selected_backend_from_the_checkout reads_the_backend_from_an_env_file)` and `v capture backend/selector-tests`. Report `backend-select` as verified only for parsing and command construction here; starting the app with the selector needs the Tauri shell, which is unverified.

## Gotchas

- This runs the Go backend directly. It doesn't prove that the Tauri shell starts it instead of Python on the user's Mac; that selection is in the Tauri shell, which the skill doesn't drive.
- Go's database is `capri-go.db`, next to Python's `capri.db`, with its own key. `v db` reads Python's database only.
- `--old-database` is Python only; the Go backend has no Alembic revisions and starts a new database when the API first opens it.
- The Go worker checks for pending tasks every 60 seconds, like Python's, so allow 90 seconds for a run.
- `v restart` stops the Go process with SIGTERM and starts the same binary again. A run in progress continues when the worker starts, as with Python.
- The stub's `[slow]` reply takes 2 minutes. Don't use it here.
