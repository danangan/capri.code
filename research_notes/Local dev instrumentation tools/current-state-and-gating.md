# Local dev instrumentation tools

Scope: a read-only review of the Capri checkout (`backend-go/`, `ui/src-tauri/`, `ui/src/`, `docs/`) on 2026-12-13. Claims about the code cite `file:line`; claims about external tooling cite the official docs. No product code was changed.

## What observes the app today?

### Takeaway

Capri's only observability is structured `slog` output to stderr, which the Rust shell redirects into per-process text files. There are no metrics, traces, profiles, request logs or SQL logs. GORM's logger is explicitly discarded.

### Cited Findings

**Logging setup**
- `logging.Setup(w, component, debug)` builds a `slog.TextHandler` on `w`, defaulting to `LevelInfo` and switching to `LevelDebug` only when `debug` is true (`backend-go/pkg/logging/logging.go:13-24`).
- It always enables source locations (`AddSource: true`) and tags every line with `component=<subcommand>` (`backend-go/pkg/logging/logging.go:18-23`).
- `shortSource` rewrites the source attribute to `folder/file.go:line` (`backend-go/pkg/logging/logging.go:26-37`).
- The process entry point calls it with `os.Stderr`, the first CLI arg as component, and `config.Load().Debug` (`backend-go/cmd/capri/run.go:16-23`); `main` only exits with its code (`backend-go/cmd/capri/main.go:5-7`).

**Every `slog` call site (production code)**
- Worker: `backend-go/pkg/worker/worker.go:65,84,87,116,228,246,342,362,366,395,433,446,455,464,472,477,481`.
- Cleanup worker: `backend-go/pkg/worker/cleanup.go:50,72,101,106,110,133`.
- API lifecycle: `backend-go/pkg/api/api.go:82,188,194,198,203,222,226,249`.
- API error sink: `backend-go/pkg/api/router/router.go:102` (inside `WriteInternalError`, `router.go:101-105`).
- Agent/sandbox lifecycle: `backend-go/pkg/agent/context.go:97,107`; `backend-go/pkg/worker/worker.go:366`.
- Chats: `backend-go/pkg/chats/service.go:132,134,307,338,549,642,650`.
- Settings/secrets/integrations: `backend-go/pkg/settings/store.go:68,90,99,107,290`; `backend-go/pkg/agent_secret/store.go:112`; `backend-go/pkg/agent_secret/service.go:44`; `backend-go/pkg/api_integration/store.go:47`.
- LLM context window: `backend-go/pkg/llm/context_window.go:178`.
- CLI/database/legacy: `backend-go/cmd/capri/db.go:29,34`; `backend-go/cmd/capri/legacy.go:36,60,68`.
- Tests only: `backend-go/pkg/logging/logging_test.go:17,19`; `backend-go/pkg/api/router/internal_error_test.go:144-146`.

**Log files**
- The Rust shell owns the files: `logs::create` writes `<name>.log` under the data dir's `logs` folder (`ui/src-tauri/src/logs.rs:13-27`).
- API and `db migrate` get their stdout/stderr redirected to the file (`ui/src-tauri/src/sidecar/utils.rs:33-38`; `ui/src-tauri/src/sidecar/api.rs:86`; `ui/src-tauri/src/migrate.rs:16`).
- Worker and cleanup worker are launchd agents whose plist sets `StandardOutPath` and `StandardErrorPath` to the same file (`ui/src-tauri/src/sidecar/worker.rs:106-109,123-124`).
- The data root is `~/.capri-dev` in development and `~/.capri` in a built app (`ui/src-tauri/src/sidecar/utils.rs:164-171`; `backend-go/pkg/config/config.go:46-50`).

**Debug config**
- `Config.Debug` is a bool (`backend-go/pkg/config/config.go:16`) filled from `DEBUG` through `truthy` (`backend-go/pkg/config/config.go:87,137-143`).
- `DEBUG=true` is in both `backend-go/.env:1` and `backend-go/.env.example:1`.

**GORM / SQL**
- The engine imports `gorm.io/gorm/logger` (`backend-go/pkg/db/engine.go:16`) and configures `Logger: logger.Discard` (`backend-go/pkg/db/engine.go:112-116`, specifically line 115). No SQL is logged.

**HTTP middleware**
- The API handler is a host check plus CORS (`backend-go/pkg/api/api.go:146-176`), then the bearer-token check (`backend-go/pkg/api/token.go:30-44`), assembled at `backend-go/pkg/api/api.go:132-142`.
- There is no request-logging, request-id or timing middleware; the only per-request log is the error path in `WriteInternalError` (`backend-go/pkg/api/router/router.go:101-105`).
- The `http.Server` sets only `Addr`, `Handler` and `ReadHeaderTimeout` (`backend-go/pkg/api/api.go:206-210`), so it uses the default error logger.

**Panic handling**
- API: no recover middleware. `net/http` itself recovers a handler panic, logs a stack trace to the server error log and closes the connection ([net/http Server.ServeHTTP](https://pkg.go.dev/net/http#Server.ServeHTTP)). It is not turned into a JSON error.
- Worker recovery of a run: `backend-go/pkg/worker/worker.go:363-370`.
- Cleanup scan: `backend-go/pkg/worker/cleanup.go:99-103`.
- Sandbox close: `backend-go/pkg/agent/context.go:95-99`.
- Tool call: the panic is converted to an error result, not logged (`backend-go/pkg/agent/base.go:295-302`).

**Metrics, traces, profiles**
- `backend-go/go.mod:5-15` lists no OpenTelemetry, Prometheus, expvar or pprof dependency, and a repo-wide grep for `pprof|expvar|otel|opentelemetry|prometheus` in `backend-go`, `ui/src-tauri/src` and `ui/src` returns nothing. There are no metric or span hooks.

**UI console**
- Only two console calls exist in `ui/src`: `console.error` when the window theme fails (`ui/src/lib/theme.ts:29-34`) and `console.warn` when an update check fails (`ui/src/components/app/updater.ts:25-29`).
- There is no error boundary; `docs/development.md:34` records that a throw blanks the window.

**Rust shell logging**
- The shell uses `eprintln!` only: `ui/src-tauri/src/main.rs:76,81,86,91`; `ui/src-tauri/src/sidecar/utils.rs:75,76,87,92`; `ui/src-tauri/src/sidecar/worker.rs:151`.
- `ui/src-tauri/Cargo.toml:1-30` has no `log` or `tracing` crate, and no `[features]` section.

**Product run logs (separate from process logs)**
- Agent messages are stored in the `logs` table and served by `GET /runs/{id}/logs` and `/logs/latest` (`docs/architecture.md:130-136`; `backend-go/pkg/api/router/tasks.go:190,217`).
- They are redacted before insert (`backend-go/pkg/tasks/run_store.go:181-188`).

### Inferences

- The process-log surface is entirely "human reads a text file". There is no machine-readable output (`slog` text handler, not JSON), no levels beyond info/debug, and no correlation fields beyond ad-hoc `run`/`chat` keys.
- Because `slog.SetDefault` also routes the standard `log` package through the slog handler ([log/slog SetDefault](https://pkg.go.dev/log/slog#SetDefault)), anything that logs through `log` (including `net/http`'s default error log) lands in the same stderr stream. That is the only reason API panics are visible at all.

### Gaps

- launchd's own messages about the worker agents (crash loops, exit status) were not investigated; they may go to the unified system log rather than `worker.log`.

## Where do the process logs go, how are they rotated, and who reads them?

### Takeaway

Each backend process writes one text file under `<data dir>/logs` (`api.log`, `worker.log`, `cleanup-worker.log`, `migrate.log`). Rotation is a single rename to `<name>.old.log` performed by the Rust shell when it (re)creates a log, so there is exactly one previous generation and no size limit.

### Cited Findings

- Root: `~/.capri-dev` from source, `~/.capri` for the installed app (`ui/src-tauri/src/sidecar/utils.rs:164-171`; `docs/architecture.md:50`).
- Files: `api.log`, `worker.log`, `cleanup-worker.log`, `migrate.log` (`docs/architecture.md:50`; `docs/development.md:40`). `ui/README.md:157` lists only three (it omits `cleanup-worker.log`).
- Creation and rotation: if `<name>.log` exists it is renamed to `<name>.old.log`, then a new file is created (`ui/src-tauri/src/logs.rs:13-18`).
- In development, a thread tails the new file and copies it to stdout with a colored `[name]` prefix (`ui/src-tauri/src/logs.rs:19-24,29-56`).
- API: `utils::log_to_file` creates the file and points the child's stdout and stderr at it (`ui/src-tauri/src/sidecar/utils.rs:33-38`; `ui/src-tauri/src/sidecar/api.rs:86`). The Rust supervisor restarts it with exponential backoff, logging restarts with `eprintln!` (`ui/src-tauri/src/sidecar/utils.rs:43-96`).
- Worker/cleanup: launchd's plist carries the same path for stdout and stderr (`ui/src-tauri/src/sidecar/worker.rs:123-124`), and the plist lives in `~/Library/LaunchAgents` (`ui/src-tauri/src/sidecar/worker.rs:133-144,161-164`).
- Migration: its own `migrate.log` (`ui/src-tauri/src/migrate.rs:14-20`).

### Inferences

- Rotation happens when the shell calls `logs::create`, not when a process starts. For the API and migration that is every app launch (`ui/src-tauri/src/sidecar/api.rs:77-98`; `ui/src-tauri/src/migrate.rs:14-20`). For worker/cleanup it is every time the launchd agent is installed (`ui/src-tauri/src/sidecar/worker.rs:84-109`): in development `is_current` always returns false (`ui/src-tauri/src/sidecar/worker.rs:179-182`), so each app launch reinstalls and rotates; in production it returns early when the binary and command match (`ui/src-tauri/src/sidecar/worker.rs:89-91,186-198`), so a plain app restart does not rotate them.
- A crash loop is bounded only by `max_attempts` in the Rust supervisor (`ui/src-tauri/src/sidecar/api.rs:14`, `utils.rs:86-89`); a launchd agent is kept alive by `KeepAlive` (`ui/src-tauri/src/sidecar/worker.rs:125-126`) and can grow `worker.log` without bound between app launches.

### Who reads them

- Humans, per the docs (`docs/development.md:40`; `ui/README.md:157`; `docs/architecture.md:50`).
- The UI tells the user to check `migrate.log` and `api.log` when startup is slow (`ui/src/components/app/BackendGate.tsx:41-48`).
- The `verify-capri` harness parses `worker.log` for the `Worker ready` line (`​.claude/skills/verify-capri/scripts/supervisor.mjs:107`).
- The developer's terminal in development, via the tail thread (`ui/src-tauri/src/logs.rs:19-24`).

### Gaps

- No in-app log viewer was found; the only UI reference is the startup hint at `ui/src/components/app/BackendGate.tsx:47`.
- Retention was not measured; nothing in the code deletes `.old.log` files (grep for `old.log` only finds the rename at `ui/src-tauri/src/logs.rs:16`).

## What does `Debug` do today, and how is it set?

### Takeaway

`Debug` is read once from `DEBUG` (environment, then `CAPRI_ENV_FILE`/`.env`) and today its only effect is choosing `slog.LevelDebug` instead of `LevelInfo`. It is threaded into the agent structs but never read there, so it has no agent-level behavior.

### Cited Findings

- Source of the value: `Config.Debug` (`backend-go/pkg/config/config.go:16`) from `truthy(get("DEBUG"))` (`backend-go/pkg/config/config.go:87`). `get` prefers the process environment, then the env file (`backend-go/pkg/config/config.go:33-43`); `truthy` accepts `1`, `true`, `yes`, `on` (`backend-go/pkg/config/config.go:137-143`).
- Shipped defaults: `DEBUG=true` in `backend-go/.env:1` and `backend-go/.env.example:1`.
- Consumer 1, log level: `logging.Setup(os.Stderr, component, config.Load().Debug)` (`backend-go/cmd/capri/run.go:23`) → `LevelDebug` (`backend-go/pkg/logging/logging.go:14-17`).
- Consumer 2, API/chat path: `CreateApp` passes `configuration.Debug` into `NewChatService` (`backend-go/pkg/api/api.go:102-105`) → `ChatService.Debug` (`backend-go/pkg/chats/service.go:71,99`) → `ChatAgentConfig.Debug` (`backend-go/pkg/chats/service.go:518`) → `Agent.Debug` (`backend-go/pkg/agent/chat.go:29,117`).
- Consumer 3, worker/task path: `NewTaskAgent(..., w.Config.Debug, ...)` (`backend-go/pkg/worker/worker.go:320-326`) → `debugMode` → `Agent.Debug` (`backend-go/pkg/agent/task.go:104-107`).
- `Agent.Debug` is declared at `backend-go/pkg/agent/base.go:37`. A repo-wide grep for `.Debug` finds only those assignments and the declaration; no code reads it in `Run`, `Plan` or the tool loop (`backend-go/pkg/agent/base.go:48-69,106-140`).
- The Rust shell never sets `DEBUG`. In development the backend's working directory is `backend-go` (`ui/src-tauri/src/sidecar/utils.rs:204-210`; `ui/src-tauri/src/sidecar/worker.rs:94-99`), so `.env` is found. In production the working directory is the app config dir and `CAPRI_ENV_FILE` points at its `.env` (`ui/src-tauri/src/sidecar/utils.rs:184-190`; `ui/src-tauri/src/sidecar/worker.rs:271-279`).
- Worker agents get a filtered environment: only `PATH`, `CAPRI_DATA_DIR`, optionally `CAPRI_VERSION`, and inherited `CAPRI_ENV_FILE`/`CAPRI_GO_DATABASE_PATH` (`ui/src-tauri/src/sidecar/worker.rs:256-280`); `DEBUG` is not forwarded, so dev relies on the working-directory `.env`.

### Inferences

- `DEBUG=true` is effectively a development setting because `backend-go/.env` exists only in the checkout. It is not structurally dev-only: a user could put `DEBUG=true` in the installed app's config `.env` and get debug-level logs in production.
- The `Debug` fields on `Agent`, `ChatAgentConfig` and `ChatService` are dead weight today. Any future use of `Agent.Debug` (e.g. logging LLM payloads) should be redaction-aware before it is wired up.

### Gaps

- No test asserts what `Debug` changes beyond the logging test (`backend-go/pkg/logging/logging_test.go:11-20`).

## How do secrets and code get into logs today, and what redaction exists?

### Takeaway

Redaction is best-effort regex plus exact-value replacement, and it is applied at some sinks but not at the process-log sink. Today's `slog` calls mostly log ids and errors; the risky ones are raw error logging and any future logging of LLM/tool payloads.

### Cited Findings

- The package states it is best-effort and cannot find encoded or unlabelled secrets (`backend-go/pkg/security/redaction.go:1-3`).
- `Redact` applies high-confidence patterns: private keys, well-known token formats, OpenAI/Anthropic keys, JWTs, Authorization headers, URL passwords, `KEY=value` style secrets (`backend-go/pkg/security/redaction.go:12-27,37-40`).
- `RedactValues` replaces exact saved secret values (`backend-go/pkg/security/redaction.go:42-50`).
- `RedactLog` is the aggressive variant for human-read text/JSON: it also applies likely-secret patterns and replaces string values whose map key looks like a secret name (`backend-go/pkg/security/redaction.go:52-76,30-35`).
- Applied at these sinks:
  - Run logs before insert: `backend-go/pkg/tasks/run_store.go:181-188`.
  - Tool-call description and tool output: `backend-go/pkg/agent/base.go:247-248,307-311`.
  - Sandbox stdout/stderr: `backend-go/pkg/sandbox/lima.go:156-157`.
  - Chat error messages saved or logged: `backend-go/pkg/chats/service.go:308,358,650`.
  - Run result: `backend-go/pkg/worker/worker.go:230,232`.
  - Browser page text: `backend-go/pkg/agent/tools/browser.go:269`.
- Not redacted at the process-log sink: `slog.Warn("Run failed", ..., "err", runErr)` (`backend-go/pkg/worker/worker.go:228`), `slog.Error(... "err", err)` in `WriteInternalError` (`backend-go/pkg/api/router/router.go:101-104`), settings errors (`backend-go/pkg/settings/store.go:290`), and API startup errors (`backend-go/pkg/api/api.go:188,194,203`).
- `WriteInternalError` deliberately logs the raw error with method and path because the response is generic (`backend-go/pkg/api/router/router.go:98-105`; `docs/architecture.md:80`).
- What enters logs today: ids (`run`, `task`, `chat`, `sandbox id`), secret *names* (`backend-go/pkg/agent_secret/store.go:112`; `backend-go/pkg/settings/store.go:68`), error strings, and signal names. No prompt or model output is logged via `slog`; it goes to the run-log table instead.

### What new instrumentation would risk leaking

- **LLM request/response bodies**: prompts embed user code, file contents, and the system prompt; the API key is a client field and becomes the bearer token (`backend-go/pkg/llm/openai.go:25,36-38,48`). Logging them raw would leak both.
- **Tool arguments and shell commands**: `run_command` arguments can contain tokens, and secrets are exported into the sandbox shell (`docs/architecture.md:265`).
- **SQL with bound arguments**: the database holds encrypted secrets, but the plaintext values are bound as parameters before encryption and could appear in a GORM log.
- **HTTP headers/query strings**: the bearer token is in `Authorization` (`backend-go/pkg/api/token.go:30-44`).
- **Environment dumps**: `agent_secret.Environment()` returns secret values; never log it.
- **File paths and repo content**: less sensitive but still user data.

### Recommended redaction for new instrumentation

- Redact at the sink, not at each call site: wrap the `slog.Handler` so every attr goes through `security.RedactLog` (and `RedactValues` when the agent's secret list is in scope). `RedactLog` already handles strings, `[]any` and `map[string]any` (`backend-go/pkg/security/redaction.go:53-76`) but not structs, `[]byte`, numbers or `slog.Group`, so the handler must also handle those (convert to string/map first, or drop them).
- Log metadata, not content: model name, token counts, duration, status, request id, content length/hash. That is enough to debug without ever touching a prompt.
- Keep full payload capture behind a separate, explicit opt-in (e.g. `CAPRI_DEBUG_PAYLOADS`) that still passes through `Redact`/`RedactValues`, writes only to the dev log, and is documented as unsafe for pasted user data.
- Never log `Authorization`, API keys, secret values, or `agent_secret.Environment()`; prefer key names.
- Wrap raw errors with `security.Redact(err.Error())` before logging, as `chats/service.go:650` does.

### Gaps

- No test covers what `RedactLog` does with a nested slog group or a struct, since the current callers pass maps.

## Which gating pattern is least invasive, and how do we guarantee release builds are unchanged?

### Takeaway

Use the existing `tauri::is_dev()` as the single source of truth, pass it to the Go processes as one environment variable, and keep anything that adds a dependency behind a Go build tag. That needs no new build system, matches how `CAPRI_DATA_DIR` is already plumbed, and leaves the release command untouched.

### Cited Findings

- Tauri's `is_dev()` is documented as "Whether we are running in development mode or not" ([docs.rs tauri::is_dev](https://docs.rs/tauri/latest/tauri/fn.is_dev.html)).
- Capri already branches on it in twelve places: `ui/src-tauri/src/logs.rs:19`; `ui/src-tauri/src/main.rs:62`; `ui/src-tauri/src/sidecar/utils.rs:110,165,176,195`; `ui/src-tauri/src/sidecar/worker.rs:94,157,180,262,268,276`.
- The dev/prod data split is already an env var: `CAPRI_DATA_DIR` (`ui/src-tauri/src/sidecar/utils.rs:164-171,193`; `ui/src-tauri/src/sidecar/worker.rs:266`; `docs/architecture.md:50`).
- `DEBUG` is already an env-file setting (`backend-go/.env:1`; `backend-go/pkg/config/config.go:87`).
- Go build constraints: a `//go:build` line excludes a file unless the tag is satisfied, and `-tags` adds tags for `go build`/`go test`/`go run` ([cmd/go build constraints](https://pkg.go.dev/cmd/go#hdr-Build_constraints)).
- Capri already uses one: `//go:build evals` at `backend-go/tests/evals/evals_test.go:1`, run with `-tags evals` (`backend-go/README.md:42-44,62-66`).
- The release sidecar build passes no tags: `go build -trimpath -o "$OUTPUT/capri-backend-$TARGET" ./cmd/capri` (`ui/scripts/build-sidecar.sh:24`).
- Cargo features are off by default unless listed in `default`, and are enabled with `--features` ([Cargo Book: Features](https://doc.rust-lang.org/cargo/reference/features.html)). `ui/src-tauri/Cargo.toml:1-30` defines none.
- Vite exposes `import.meta.env.DEV`, and replaces it statically at build time so dead branches can be tree-shaken ([Vite: Env Variables and Modes](https://vite.dev/guide/env-and-mode)). `ui/src` does not use it today.

### Comparison

| Pattern | Invasiveness here | Release-build guarantee | Verdict |
| --- | --- | --- | --- |
| `CAPRI_DEBUG`/`CAPRI_DEV` env var | Low: mirrors `CAPRI_DATA_DIR` (`utils.rs:193`, `worker.rs:266`) and the existing `DEBUG` (`config.go:87`) | Runtime only: the code and its dependencies still ship; a user could set it in production unless the shell strips it | Use for zero-dependency instrumentation |
| Go build tags | Medium: the dev command must add `-tags` (`ui/src-tauri/src/sidecar/utils.rs:204-210`), and tests/lint need the tag too | Strong: the untagged release build never compiles those files (`build-sidecar.sh:24`) | Use for anything that adds a dependency |
| Separate debug router | Low: mount it only when the flag is on (`backend-go/pkg/api/api.go:132-142`) | Runtime; a stdlib `pprof` import is linked either way unless it lives in a tagged file | Use for `/debug/*` endpoints |
| Cargo features | High for little gain: `is_dev` already exists and Rust logging is only `eprintln!` | Strong for Rust dependencies only | Skip |
| Vite mode | Very low: `import.meta.env.DEV` is already available | Strong: the branch is replaced in the production bundle | Use for UI-only instrumentation |
| Tauri dev detection | Zero: already used in twelve places | It is the source of truth; the Go side cannot see it unless passed | Use as the origin of the flag |

### Recommended design

1. **One origin.** In `ui/src-tauri/src/sidecar/utils.rs:175-201` and `worker.rs:256-280`, set `CAPRI_DEV=1` only inside the existing `tauri::is_dev()` branches, and `env_remove("CAPRI_DEV")` in the production branch. This copies the `CAPRI_DATA_DIR` pattern exactly.
2. **One Go gate.** Add `Dev bool` to `backend-go/pkg/config/config.go:13-29`, filled like `Debug` (`config.go:87`). Keep `Debug` as the log-level switch; `Dev` enables developer tooling. Default false.
3. **Runtime-gated, stdlib-only instrumentation.** In `api.go`, wrap the handler with a dev-only request-id/timing logger and mount a `/debug/` router (`net/http/pprof`) only when `Dev`. The server already binds `127.0.0.1` (`backend-go/pkg/config/config.go:89`), and the debug routes should stay behind the bearer check (`backend-go/pkg/api/token.go:30-44`) rather than a bare mux.
4. **Build-tag anything with a dependency.** Files such as `debug_pprof_dev.go` get `//go:build devtools`; `debug_pprof_release.go` gets `//go:build !devtools` with no-op stubs. Only the dev run path adds `-tags devtools`; `build-sidecar.sh:24` stays as it is. If OTEL is ever wanted, it goes here, never in the default build.
5. **UI.** Use `import.meta.env.DEV` for console/debug-panel code; Vite removes it from the production bundle.
6. **Rust.** Keep `tauri::is_dev()`; do not add a Cargo feature.

### How to guarantee release builds are unchanged

- Keep `CAPRI_DEV` default false, and have the shell set it only in `is_dev` branches plus remove it in production (defense in depth).
- Keep every new import in a `//go:build devtools` file so `go build ./cmd/capri` at `ui/scripts/build-sidecar.sh:24` cannot link it.
- Add tests: `config.Load` with no `CAPRI_DEV` returns `Dev == false`; the debug router returns 404 when `Dev` is false; `go list -deps ./cmd/capri` contains no `otel`/`prometheus` package.
- Caveat: `go mod tidy` considers all build tags except `ignore`, so a tagged file's module still lands in `go.mod`/`go.sum` even though the release binary never links it ([Go Modules reference: go mod tidy](https://go.dev/ref/mod#go-mod-tidy)). If "dependencies unchanged" must include `go.mod`, avoid new modules entirely (pprof, expvar, request ids and GORM logging all use stdlib/current deps) or put the debug tooling in a separate module.

### Gaps

- No CI check today asserts the default build's dependency set; one would have to be added.

## What is missing that would help most in local development?

### Takeaway

The highest-value additions are cheap and stdlib-only: request ids with structured request logs, context-carried correlation ids, GORM slow-query logging, and pprof on loopback. Metrics/tracing are lower value for a local desktop app.

### Cited Findings

- No request logging or request id exists; the middleware chain is host check + CORS + token (`backend-go/pkg/api/api.go:132-176`; `backend-go/pkg/api/token.go:30-44`).
- No correlation ids: `slog` calls pass ad-hoc keys such as `"run"` (`backend-go/pkg/worker/worker.go:228`), `"chat"` (`backend-go/pkg/chats/service.go:307`) or none.
- No SQL logging: `logger.Discard` (`backend-go/pkg/db/engine.go:115`).
- No pprof/expvar/metrics: `backend-go/go.mod:5-15` and the repo-wide grep (none).
- No API panic recovery middleware: `backend-go/pkg/api/api.go:206-210` leaves it to `net/http` ([net/http](https://pkg.go.dev/net/http#Server.ServeHTTP)).
- The run-log table already gives per-run history with redaction (`backend-go/pkg/tasks/run_store.go:181-188`; `docs/architecture.md:130-136`), so process logs are the gap, not run logs.
- The UI has almost no console instrumentation (`ui/src/lib/theme.ts:33`; `ui/src/components/app/updater.ts:27`) and no error boundary (`docs/development.md:34`).

### Inferences (ranked by value for this codebase)

1. **Request id + request logging middleware.** One line per API request with method, path, status, duration and id; redact query values. Cheap, and it makes the API log usable.
2. **Context-carried correlation ids.** A `slog.Handler` that pulls `request_id`, `run_id`, `task_id` and `chat_id` from `context.Context`, so worker and chat lines join to a run without editing every call site.
3. **GORM slow-query logging.** Replace `logger.Discard` with a threshold logger in dev only; SQLite with a single connection makes lock waits visible.
4. **pprof on the dev-only router.** CPU, heap, goroutine, block and mutex profiles are the best tool for worker hangs and memory growth, and cost nothing in release if mounted only under the dev gate.
5. **Panic recovery middleware with a stack trace.** Today a panic logs a bare `http: panic serving ...` and drops the connection; a structured log with request id is much easier to act on.
6. **Timing around model calls, tool calls and sandbox commands.** Useful, but it needs careful redaction and a log destination; do it after 1-3.
7. **UI dev panel/error boundary.** Low effort behind `import.meta.env.DEV`, but the UI has little to log today.

### Gaps

- No profiling or load evidence exists in the repo to prove which of these would pay off first; the ranking is an inference from the architecture (long-running worker, streaming API, single SQLite connection).
