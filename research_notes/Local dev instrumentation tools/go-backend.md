# Local dev instrumentation for Capri's Go backend

Scope: open-source Go instrumentation that runs on a developer's Mac, for the API, worker and cleanup worker in `backend-go/`. All repo citations are relative to the repository root. The repo has worktrees under `.claude/worktrees/`; only the main tree was read.

## What the backend already has

### Takeaway
The backend is on Go 1.26 with `log/slog` as its only observability primitive: a text handler to stderr, source locations, and a `DEBUG` switch that only raises the log level. There is no OpenTelemetry, Prometheus or pprof import anywhere, GORM's logger is discarded, and `DEBUG` is threaded into the agents but never read there.

### Cited Findings
- Module is `github.com/danangan/capri/backend-go`, `go 1.26.0`; direct requirements include `github.com/glebarez/sqlite v1.11.0`, `github.com/tmc/langchaingo v0.1.16`, `gorm.io/gorm v1.31.2`, `github.com/mutecomm/go-sqlcipher/v4 v4.4.2` and `github.com/jackdanger/deepeval-go` (`backend-go/go.mod:1-15`).
- No instrumentation libraries are imported: a search for `pprof|prometheus|otel|opentelemetry|metrics` across `backend-go/**/*.go` only hits the eval harness's `deepeval-go/metrics` package (`backend-go/tests/evals/metrics.go:6-8`) and comments (`backend-go/tests/evals/runner.go:67`).
- `logging.Setup` installs the process default `slog` logger: `slog.NewTextHandler(w, &slog.HandlerOptions{AddSource: true, Level: level, ReplaceAttr: shortSource})`, then `slog.SetDefault(...With("component", component))` (`backend-go/pkg/logging/logging.go:13-24`).
- The level is `slog.LevelInfo`, or `slog.LevelDebug` when debug is on (`backend-go/pkg/logging/logging.go:14-17`).
- `shortSource` rewrites the source attribute to `folder/file.go:line` (`backend-go/pkg/logging/logging.go:27-37`).
- `cmd/capri` calls `logging.Setup(os.Stderr, component, config.Load().Debug)` before dispatching the subcommand; `component` is the first CLI argument, e.g. `api`, `worker`, `cleanup-worker`, `db` (`backend-go/cmd/capri/run.go:16-24`).
- `Config.Debug` is `truthy(get("DEBUG"))` (`backend-go/pkg/config/config.go:16,87`), and `truthy` accepts `1`, `true`, `yes`, `on` case-insensitively (`backend-go/pkg/config/config.go:137-143`).
- Settings come from the environment first, then `CAPRI_ENV_FILE` (default `.env`) (`backend-go/pkg/config/config.go:32-43`). `backend-go/.env.example:1` is `DEBUG=true`.
- `Debug` is passed to `ChatService` (`backend-go/pkg/api/api.go:104`), then into `ChatAgentConfig` (`backend-go/pkg/chats/service.go:518`), and to `TaskAgent` (`backend-go/pkg/worker/worker.go:323`), stored on `Agent` (`backend-go/pkg/agent/base.go:37`, `backend-go/pkg/agent/chat.go:117`, `backend-go/pkg/agent/task.go:106`). No code reads `Agent.Debug`; its only effect in the backend is the slog level.
- GORM is opened with `Logger: logger.Discard` (`backend-go/pkg/db/engine.go:115`), so SQL is never logged, even with `DEBUG=true`.
- The database is SQLCipher through `database/sql`: `sql.Open("sqlite3", dsn)` (`backend-go/pkg/db/engine.go:99`), one connection (`SetMaxOpenConns(1)`, `SetMaxIdleConns(1)`, `backend-go/pkg/db/engine.go:103-104`), then `gorm.Open(sqlite.Dialector{Conn: handle}, ...)` (`backend-go/pkg/db/engine.go:112-116`). `glebarez/sqlite` only writes SQL for the SQLCipher driver (`backend-go/pkg/db/engine.go:110-111`).
- `Engine` holds both the `*sql.DB` and the `*gorm.DB` (`backend-go/pkg/db/engine.go:34-38`); engines are cached per absolute path in a package map (`backend-go/pkg/db/engine.go:40-62`).
- Stores get a `*gorm.DB` from the shared engine (`backend-go/pkg/db/store.go:26-43`). `Session` starts `BEGIN` and `Transaction` starts `BEGIN IMMEDIATE` on a pinned connection (`backend-go/pkg/db/store.go:45-75`); `Engine.WithTx` uses a raw `*sql.Conn` (`backend-go/pkg/db/store.go:122-145`).
- The HTTP server is a plain `net/http.Server` with `Addr` from `HOST`/`PORT` (`backend-go/pkg/api/api.go:206-210`); `HOST` defaults to `127.0.0.1` and `PORT` to 8000 (`backend-go/pkg/config/config.go:62,89`).
- Routing is a home-grown method+path router (`backend-go/pkg/api/router/router.go:22-56`) with `{name}` placeholders (`backend-go/pkg/api/router/router.go:66-81`). It does not set `http.Request.Pattern`.
- All API routes except `/healthz` sit behind `BearerTokenCheck` (`backend-go/pkg/api/api.go:132-141`, `backend-go/pkg/api/token.go:24-40`), and are wrapped by CORS/allowed-host middleware (`backend-go/pkg/api/api.go:146-176`).
- The worker loop: scan every 60 s when idle and stop-check every 1 s (`backend-go/pkg/worker/worker.go:31-32`); `runTasks` starts a goroutine per run up to `MaxConcurrentRuns` (`backend-go/pkg/worker/worker.go:378-411`), reading the limit from settings on every decision (`backend-go/pkg/worker/worker.go:62-73`).
- Each run gets a context from `context.WithCancel(context.Background())`, not from any request (`backend-go/pkg/worker/worker.go:147-153`), stored in `w.current` and cancelled on stop (`backend-go/pkg/worker/worker.go:155-172`).
- `doRun` is the run's body: it creates the agent, calls `taskAgent.Start`, saves history/usage/logs through callbacks, and finishes the run in the DB (`backend-go/pkg/worker/worker.go:174-248`).
- The agent loop is langchaingo's executor over a `planner`; each `Plan` is one LLM call (`backend-go/pkg/agent/base.go:48-69`, `106-164`, with `agent.Model.Stream` at `126`). Usage is accumulated at `130-135`.
- Tool calls go through `runState.run` → `Agent.runTool` → `ToolBinding.Run` (`backend-go/pkg/agent/base.go:211-221`, `255-313`; binding type at `backend-go/pkg/agent/tool.go:9-16`).
- The LLM HTTP client is langchaingo's OpenAI client with a custom `RoundTripper` chain; the base transport is `http.DefaultTransport` (`backend-go/pkg/llm/openai.go:43-71`, `backend-go/pkg/llm/transport.go:25-74`).
- Sandbox commands are plain `exec.Command`/`exec.CommandContext` calls: `limactl shell` (`backend-go/pkg/sandbox/lima.go:135`), `bash -lc` (`backend-go/pkg/sandbox/workspace.go:72`), `limactl` helpers (`backend-go/pkg/sandbox/limactl.go:12`, `backend-go/pkg/sandbox/cleanup.go:57,74`).
- In development the Tauri shell launches the backend with `go run ./cmd/capri` from `backend-go/` (`ui/src-tauri/src/sidecar/utils.rs:204-210`), sets `CAPRI_DATA_DIR` to `~/.capri-dev` (`ui/src-tauri/src/sidecar/utils.rs:162-171,193`), and only sets `CAPRI_ENV_FILE` for the packaged app (`ui/src-tauri/src/sidecar/utils.rs:188-190`). So the dev run reads `backend-go/.env` by default.
- Dev logs are written by the shell to `~/.capri-dev/logs` (`docs/development.md:40`, `docs/architecture.md:50`).
- A dev-only binary already exists as precedent: `cmd/dbquery`, documented as "for the verify-capri skill's `v db`, and isn't part of the app" (`backend-go/cmd/dbquery/main.go:1-5`).
- The only Go benchmarks in the repo are `BenchmarkListTasksStatusFilter` and `BenchmarkListTasksNoFilter` (`backend-go/pkg/tasks/task_store_test.go:183,228`).

### Inferences
- Because the dev and packaged app run the same Go source (the packaged one ships a compiled sidecar), there is no existing compile-time dev/prod split in the backend. Runtime configuration (env) is the natural switch, matching how `DEBUG` already works.
- `DEBUG=true` is currently a poor observability switch: it changes log verbosity only, adds no request/SQL/LLM detail, and the `Debug` flags carried into agents are dead weight.
- The API process and the worker process are separate OS processes sharing one SQLite file (`docs/architecture.md:54`), so any local telemetry setup must work for multiple processes at once and label them separately.

### Gaps
- No benchmark or profiling harness exists for the API or agent loop; only two task-store benchmarks.
- I did not inspect the Rust shell's log redirection code beyond `utils.rs`, so the exact log-file writing path is only known from the docs.

## Traces: OTel Go SDK, otelhttp, GORM plugin, local exporters

### Takeaway
Capri already carries the OTel API and `otelhttp` in its module graph through langchaingo, so the trace API costs no new versions; the SDK and OTLP exporters are new downloads. The useful trace is one parentless `run` span in the worker with child `agent.step`, `llm.chat`, `tool.*` and `db.*` spans, exported over OTLP to a local viewer (otel-tui, or Jaeger in Docker). HTTP instrumentation only reaches chat replies, because task runs deliberately start from a background context.

### Cited Findings
- `langchaingo v0.1.16` requires `go.opentelemetry.io/otel v1.47.0`, `otel/metric`, `otel/trace` and `go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp v0.70.0` (`go mod graph` in `backend-go/`), and `backend-go/go.sum:230-240` already has h1 hashes for the OTel API, `otelhttp`, `otelgrpc` and `otel/log`, but only `/go.mod` entries for the SDK and OTLP exporters.
- `otelhttp` provides `NewHandler(handler, operation, opts...)` and `NewMiddleware(operation, opts...)` for servers, `NewTransport` for clients, and options such as `WithTracerProvider`, `WithMeterProvider`, `WithFilter`, `WithSpanNameFormatter` and `WithRouteTracking` ([otelhttp package docs](https://pkg.go.dev/go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp)).
- The default span name of the client transport is the HTTP method (or `HTTP`), overridable with `WithSpanNameFormatter` ([otelhttp package docs](https://pkg.go.dev/go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp)).
- A client span from `NewTransport` ends "when the response body is closed or when a read from the response body returns `io.EOF`" ([otelhttp package docs](https://pkg.go.dev/go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp)) — relevant because LLM replies stream (`backend-go/pkg/llm/openai.go:103-135`).
- The GORM plugin is `gorm.io/plugin/opentelemetry`; it traces the `Create`, `Query`, `Delete`, `Update`, `Row` and `Raw` hooks ([GORM OpenTelemetry README](https://github.com/go-gorm/opentelemetry)). Its README shows `db.Use(tracing.NewPlugin())`, or `tracing.NewPlugin(tracing.WithoutMetrics())` for tracing only ([GORM OpenTelemetry README](https://github.com/go-gorm/opentelemetry)).
- The plugin's metrics feature is described as "Collect DB Status" ([GORM OpenTelemetry README](https://github.com/go-gorm/opentelemetry)).
- OTLP exporters read the standard env vars: `OTEL_EXPORTER_OTLP_ENDPOINT` defaults to `http://localhost:4317` for gRPC and `http://localhost:4318` for HTTP, with per-signal endpoints and `OTEL_EXPORTER_OTLP_PROTOCOL` ([OTLP Exporter Configuration](https://opentelemetry.io/docs/languages/sdk-configuration/otlp-exporter/)).
- The Go exporters are `otlptracehttp` / `otlptracegrpc` for traces, plus `stdouttrace` for a console exporter, and `go.opentelemetry.io/otel/exporters/prometheus` for metrics ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/)).
- `go.opentelemetry.io/contrib/exporters/autoexport` selects exporters from `OTEL_TRACES_EXPORTER` / `OTEL_METRICS_EXPORTER` / `OTEL_LOGS_EXPORTER` (`otlp` default, `console`, `none`; `prometheus` for metrics) ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/)).
- `otel-tui` is a terminal OTLP viewer that listens on `4317` (gRPC) and `4318` (HTTP), shows traces, metrics and logs, and is installable with `brew install ymtdzzz/tap/otel-tui` or `go install` ([ymtdzzz/otel-tui README](https://github.com/ymtdzzz/otel-tui)).
- Jaeger all-in-one can run locally with OTLP ports: `docker run -d --name jaeger -p 16686:16686 -p 4317:4317 -p 4318:4318 jaegertracing/jaeger:latest` ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/), [Jaeger](https://github.com/jaegertracing/jaeger)).

### Wiring points in this repo
- API server: wrap the final handler at `backend-go/pkg/api/api.go:142` (`WithMiddleware(configuration, handler)`) or set `server.Handler` at `backend-go/pkg/api/api.go:208`.
- LLM HTTP calls: replace `base: http.DefaultTransport` at `backend-go/pkg/llm/openai.go:60` with `otelhttp.NewTransport(http.DefaultTransport)` in dev. This is inside `langchain()`'s `sync.Once` (`backend-go/pkg/llm/openai.go:43-70`), so it happens once per `OpenAIChat`.
- DB: add `db.Use(tracing.NewPlugin(tracing.WithoutMetrics()))` after `gorm.Open` at `backend-go/pkg/db/engine.go:112-116`. The plugin hooks GORM callbacks, so it is independent of the SQLite driver; the driver actually opened here is go-sqlcipher's `sqlite3` (`backend-go/pkg/db/engine.go:99`).
- Raw SQL that GORM never sees: the `QueryRow` in `backend-go/pkg/db/engine.go:106` and the `*sql.Conn` calls in `backend-go/pkg/db/store.go:122-145`. Covering those needs database/sql-level instrumentation (e.g. `otelsql`) rather than the GORM plugin.
- Run span: start it in `doRun`, since the run context is from `context.Background()` (`backend-go/pkg/worker/worker.go:147-153,174`). The API call that created the run is in another process and has already returned.
- Agent spans: wrap `planner.Plan` (`backend-go/pkg/agent/base.go:106-164`) for a step span, `agent.Model.Stream` (`backend-go/pkg/agent/base.go:126`) for an LLM span, and `runTool`/`binding.Run` (`backend-go/pkg/agent/base.go:255-313`, `301`) for tool spans.
- Sandbox spans: manual, around `exec.CommandContext` in `backend-go/pkg/sandbox/lima.go:135` and `backend-go/pkg/sandbox/workspace.go:72` (Go has no automatic exec instrumentation).
- Chat replies keep the request context: `backend-go/pkg/api/router/chats.go:237` calls `service.Reply(request.Context(), ...)`, which streams in a goroutine (`backend-go/pkg/chats/service.go:158,176-199`), so an `otelhttp` server span is the parent of the agent's spans for chats.

### What one task run's trace would look like (inference grounded in the code)
```
run                       attrs: capri.run.id, capri.task.id, capri.model, run.timeout_minutes   (worker.doRun, worker.go:174)
├─ worker.create_agent    (worker.go:251)  -- optional, useful for sandbox setup cost
├─ agent.run              (agent/base.go:48)
│  ├─ agent.step 1        (planner.Plan, base.go:106)
│  │  ├─ llm.chat         (Model.Stream, base.go:126; attrs model, input/output tokens from base.go:130-135)
│  │  │  └─ HTTP POST /chat/completions   (otelhttp transport, openai.go:60 / transport.go:63)
│  │  ├─ tool.run_command (runState.run base.go:211 -> runTool base.go:255 -> binding.Run base.go:301)
│  │  │  └─ sandbox.exec  (limactl shell, sandbox/lima.go:135 or bash -lc, workspace.go:72)
│  │  ├─ db.save_history (worker.go:206-209 -> 430)
│  │  └─ db.add_log      (worker.go:210-215 -> 452)
│  ├─ agent.step 2 ...
│  └─ (every step also db.save_usage, worker.go:218 -> 438)
└─ run.finish             (TaskService.FinishRun, worker.go:245)
```
- A step is one LLM call plus zero or more tool calls (`backend-go/pkg/agent/base.go:126,141-163`), and each message is persisted: history after each step (`backend-go/pkg/worker/worker.go:206-209`), one log row per new message (`210-215`), usage when it changed (`218`).
- Summarization is another LLM call inside `Plan` (`backend-go/pkg/agent/base.go:116`, `backend-go/pkg/agent/summarize.go`), so it will nest under the step if instrumented at the Stream level.
- Resumed runs are a new process and a new trace: `resumeNextRun` picks an interrupted run (`backend-go/pkg/tasks/service.go:92-124`) and the worker starts it with a fresh background context. Link them by `capri.run.id`, or add a span link if the trace context were persisted (it is not).
- Chats have a real root span: the HTTP request spans the whole streamed reply (`backend-go/pkg/api/router/chats.go:237,319-335`).

### Inferences
- Since the worker's runs have no incoming span, `run` span creation must be manual. There is no auto-instrumentation that will produce it.
- The custom router has no route pattern on the request, so `otelhttp.WithRouteTracking`/`RouteMiddleware` has nothing to record. Use `WithSpanNameFormatter` returning the method plus the first path segment, or the default operation name; using the full path would put task/run/chat UUIDs in span names and metric labels (high cardinality).
- OTel GenAI semantic conventions (`gen_ai.*`) are the right attribute vocabulary for `llm.chat` spans, though they are still experimental ([GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/)).
- Because `langchaingo` already requires `otelhttp` in the module graph, using it adds no new module version; the SDK, the OTLP exporter and the GORM plugin are the only new modules.
- Span volume is low: one span per LLM call and per tool call, not per streamed token. A 15-minute run is tens to low hundreds of spans, so batching is enough.

### Gaps
- `otelsql` against the cgo SQLCipher driver was not tested; it is a plausible way to cover raw SQL but needs a build/test to confirm the driver's `driver.Conn` interfaces survive the wrap.
- No trace context is persisted with runs or chats in the DB, so a UI action cannot currently be linked to its run's trace except by searching attributes.

## Metrics: Prometheus client_golang vs OTel metrics

### Takeaway
Use the OTel MeterProvider with the Prometheus exporter for app metrics, and register `client_golang`'s Go and DB-stats collectors on the same Prometheus registry for runtime/database health. Expose the registry on a private `127.0.0.1` listener started only in dev, never on the API's mux. Instrument LLM calls, tool calls, run durations/active runs and the DB.

### Cited Findings
- `client_golang`'s `collectors` package provides `NewGoCollector()` (exports Go runtime metrics using `debug.GCStats` and `runtime/metrics`), `NewProcessCollector()` and `NewDBStatsCollector(db *sql.DB, dbName string)` ([collectors package docs](https://pkg.go.dev/github.com/prometheus/client_golang/prometheus/collectors)).
- `NewProcessCollector` "only works on operating systems with a Linux-style proc filesystem and on Microsoft Windows. On other operating systems, it will not collect any metrics" ([collectors package docs](https://pkg.go.dev/github.com/prometheus/client_golang/prometheus/collectors)) — i.e. it is useless on macOS.
- `runtime/metrics` is a stable Go API for runtime metrics, including `/sched/goroutines:goroutines`, `/memory/classes/...`, `/cpu/classes/...`, `/gc/...`, `/sched/pauses/total/gc:seconds` and `/sync/mutex/wait/total:seconds` ([runtime/metrics docs](https://pkg.go.dev/runtime/metrics)).
- The OTel Prometheus exporter converts OTLP metrics to the Prometheus exposition format and implements `prometheus.Collector`; it is registered with a MeterProvider via `metric.WithReader` ([OTel Prometheus exporter docs](https://pkg.go.dev/go.opentelemetry.io/otel/exporters/prometheus)).
- `WithRegisterer(reg prometheus.Registerer)` selects the registry, `WithNamespace(ns)` prefixes metric names, and `WithResourceAsConstantLabels` maps resource attributes to constant labels ([OTel Prometheus exporter docs](https://pkg.go.dev/go.opentelemetry.io/otel/exporters/prometheus)).
- `otelhttp` already emits HTTP server metrics alongside spans, so `http.server.request.duration` does not need to be hand-written ([otelhttp package docs](https://pkg.go.dev/go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp)).
- `OTEL_SDK_DISABLED` is "not currently supported by the Go SDK" ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/)); a custom switch is needed for gating.
- The repo's single `*sql.DB` lives on `Engine.DB` (`backend-go/pkg/db/engine.go:34-38`) with one connection (`backend-go/pkg/db/engine.go:103-104`), which is exactly what `NewDBStatsCollector` expects.
- The worker exposes the active-run count in-process: `Worker.Running()` returns `len(w.current)` (`backend-go/pkg/worker/worker.go:168-172`). The chat service has `HasActiveReply()` (`backend-go/pkg/chats/service.go:140-146`).

### What to instrument (proposal, mapped to code)
| Metric | Type | Where |
| --- | --- | --- |
| LLM request duration / count by model and status | histogram / counter | around `Model.Stream`/`Complete` (`backend-go/pkg/llm/openai.go:75,103`) |
| LLM tokens by model and direction | counter | `Usage` from `backend-go/pkg/llm/openai.go:156-159`, accumulated at `backend-go/pkg/agent/base.go:130-135` |
| Tool calls by tool name, result (`failed`) | counter / histogram | `runTool`, `backend-go/pkg/agent/base.go:255-313` |
| Run duration by final status; runs started/finished | histogram / counter | `doRun` and `FinishRun`, `backend-go/pkg/worker/worker.go:174-248` |
| Active runs / active chat replies | gauge (observable) | `backend-go/pkg/worker/worker.go:168-172`, `backend-go/pkg/chats/service.go:140-146` |
| DB query duration (or DB pool stats) | histogram / gauge | GORM spans at `backend-go/pkg/db/engine.go:112-116`; `NewDBStatsCollector` on `Engine.DB` |
| HTTP request duration | histogram | `otelhttp` on `backend-go/pkg/api/api.go:142` |
| Worker scan/queue latency | histogram | `runTasks`, `backend-go/pkg/worker/worker.go:378-411` |

### Exposing `/metrics` locally only (proposal)
```go
// dev only; registry is created when observability is enabled
mux := http.NewServeMux()
mux.Handle("/metrics", promhttp.HandlerFor(registry, promhttp.HandlerOpts{}))
go http.ListenAndServe("127.0.0.1:9464", mux) // loopback only, never 0.0.0.0
```
- Do not mount it on the API mux: that mux is the app's interface, behind the bearer token and host checks (`backend-go/pkg/api/api.go:132-176`), and adding `/metrics` there would put it in the production binary's surface.
- The API already binds loopback by default (`backend-go/pkg/config/config.go:89`), but a separate listener also works when only the worker runs (the worker has no HTTP server at all).
- Each process needs its own port (e.g. API 9464, worker 9465, cleanup 9466) or a Prometheus job with multiple targets, because API and worker are separate processes with separate runtime metrics.

### Inferences
- Registering the OTel Prometheus exporter and the `client_golang` Go/DB collectors on one `prometheus.Registry` gives one scrape endpoint with both OTel-native app metrics and Go runtime metrics. `client_golang` v1.20.5 is already in the module graph via langchaingo, so this adds no unfamiliar dependency.
- `NewProcessCollector` should be skipped on macOS; use `runtime/metrics`/`NewGoCollector` plus `NewDBStatsCollector` instead.
- The GORM plugin does not emit per-query duration metrics, so DB latency should come from spans (or `otelsql`) rather than its metrics.
- Prometheus itself is optional for a single developer: `curl 127.0.0.1:9464/metrics` and `go tool pprof` on the Go metrics are often enough. If a TSDB is wanted, a local Prometheus + Grafana pair is the standard open-source setup.

### Gaps
- No existing metric definitions or dashboards in the repo.
- The exact OTel Go SDK semconv metric names for the app-specific metrics would need to be chosen (custom `capri.*` names are fine).

## Logs: slog with an OTel handler, trace correlation, local aggregation

### Takeaway
Keep `slog`, but in dev add trace_id/span_id attributes in a handler wrapper, because the `otelslog` bridge itself does not put trace context on records. Export logs over OTLP to otel-tui, or just keep the existing per-process log files and query them with `jq`/`lnav`. Full trace-log correlation requires switching call sites to `slog.*Context`.

### Cited Findings
- Current logger: `slog.NewTextHandler` with `AddSource` and a `component` attribute (`backend-go/pkg/logging/logging.go:13-24`); output is stderr (`backend-go/cmd/capri/run.go:23`), captured by the shell into `~/.capri-dev/logs` (`docs/development.md:40`).
- `otelslog` provides `NewHandler(name, options...)` / `NewLogger`, a `slog.Handler` that converts records to OTel log records ([otelslog docs](https://pkg.go.dev/go.opentelemetry.io/contrib/bridges/otelslog)).
- In the otelslog source, `Handle` calls `h.logger.Emit(ctx, h.convertRecord(record))`, and `convertRecord` sets only timestamp, body, severity, optional source attributes and record attributes ([otelslog handler.go](https://github.com/open-telemetry/opentelemetry-go-contrib/blob/bridges/otelslog/v0.21.1/bridges/otelslog/handler.go)). It does not add trace_id/span_id from the context.
- OTel log exporters exist (`otlploghttp`, `otlploggrpc`, `stdoutlog`) but are marked experimental ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/)).
- `otel-tui` displays logs received over OTLP, but "Show logs related to a specific trace or span" is still in its TODO list ([ymtdzzz/otel-tui README](https://github.com/ymtdzzz/otel-tui)).
- Most existing log calls are not context-aware, e.g. `slog.Error` in `backend-go/pkg/api/router/router.go:102`, `slog.Warn` in `backend-go/pkg/worker/worker.go:228`, `slog.Warn` in `backend-go/pkg/chats/service.go:307`.

### Proposed correlation handler (inference)
```go
type traceHandler struct{ slog.Handler }

func (h traceHandler) Handle(ctx context.Context, r slog.Record) error {
    if sc := trace.SpanContextFromContext(ctx); sc.IsValid() {
        r.AddAttrs(
            slog.String("trace_id", sc.TraceID().String()),
            slog.String("span_id", sc.SpanID().String()),
        )
    }
    return h.Handler.Handle(ctx, r)
}
```
- It requires call sites to use `slog.InfoContext` / `ErrorContext`; `slog.*` without a context carries no span. That is a mechanical change across the ~80 `slog` calls in the backend.
- Alternative with no call-site changes: keep a span in a goroutine-local store (not idiomatic in Go) or accept that only new code is correlated.

### Local aggregation options
- Existing files (`api.log`, `worker.log`, `cleanup-worker.log`, `migrate.log`) are already separated per process (`docs/architecture.md:50`); `tail -f`, `grep`, `jq` (if logs are switched to JSON) or [lnav](https://lnav.org/) cover most local needs.
- OTLP path: `otelslog` → `otlploghttp` → otel-tui on `4318`, alongside traces, so logs and spans share one timeline UI ([otel-tui README](https://github.com/ymtdzzz/otel-tui), [OTLP exporter env vars](https://opentelemetry.io/docs/languages/sdk-configuration/otlp-exporter/)).
- Loki + Alloy is the heavier open-source stack; it is not needed for a single Mac.

### Inferences
- The cheapest useful log upgrade is: dev-only JSON handler + trace_id/span_id wrapper + `slog.*Context` in the agent/worker paths. This keeps logs in the existing files and makes `jq 'select(.trace_id=="...")'` work.
- Since otelslog doesn't add trace context, using it alone would give OTLP logs without correlation. The wrapper is needed either way.

### Gaps
- I did not verify whether the OTel log SDK or a processor injects trace context into records emitted with a span-carrying context; the handler source does not, so the safe assumption is no.
- No log rotation/retention policy was investigated.

## Profiles: pprof, runtime metrics, block/mutex, continuous profiling

### Takeaway
Start with the stdlib: a private loopback pprof listener per process, `go tool pprof` and `go tool trace`, plus runtime metrics. Enable block/mutex profiling only on demand. Continuous profiling (Pyroscope via the Go SDK or Alloy `pyroscope.scrape`) is optional and only worth it for recurring performance work.

### Cited Findings
- `net/http/pprof` serves `/debug/pprof/` profiles; importing it registers on `DefaultServeMux`, but handlers can be registered explicitly on another mux/port with `pprof.Index`, `pprof.Profile`, `pprof.Symbol`, `pprof.Trace` and `pprof.Handler(name)` ([net/http/pprof docs](https://pkg.go.dev/net/http/pprof), [Go diagnostics](https://go.dev/doc/diagnostics)).
- The CPU profile defaults to 30 seconds; `/debug/pprof/trace?seconds=5` produces an execution trace for `go tool trace` ([net/http/pprof docs](https://pkg.go.dev/net/http/pprof)).
- Block and mutex profiles are off by default; they need `runtime.SetBlockProfileRate` and `runtime.SetMutexProfileFraction` ([Go diagnostics](https://go.dev/doc/diagnostics), [net/http/pprof docs](https://pkg.go.dev/net/http/pprof)).
- Block profiling samples about one blocking event per `rate` nanoseconds blocked; mutex profiling reports 1/rate contention events ([Pyroscope Go push docs](https://grafana.com/docs/pyroscope/latest/configure-client/language-sdks/go_push/)).
- `runtime/metrics` exposes scheduler, GC, memory and `/sync/mutex/wait/total:seconds` without enabling block profiling ([runtime/metrics docs](https://pkg.go.dev/runtime/metrics)).
- `GODEBUG=gctrace=1`, `GODEBUG=schedtrace=N` and the execution tracer are the standard runtime-event tools ([Go diagnostics](https://go.dev/doc/diagnostics)).
- Pyroscope's Go SDK (`github.com/grafana/pyroscope-go`) pushes CPU, alloc, inuse, goroutine, mutex and block profiles to a Pyroscope server; a local OSS server is valid for development ([Pyroscope Go push docs](https://grafana.com/docs/pyroscope/latest/configure-client/language-sdks/go_push/)).
- Alloy can pull instead: `pyroscope.scrape` collects pprof profiles from HTTP targets such as `/debug/pprof/allocs`, `/block`, `/goroutine`, `/mutex`, `/profile?seconds=14`, then forwards them to `pyroscope.write` ([pyroscope.scrape docs](https://grafana.com/docs/alloy/v1.20/reference/components/pyroscope/pyroscope.scrape)).
- Profiling is not free: "enabling some profiles (e.g. the CPU profile) adds cost" ([Go diagnostics](https://go.dev/doc/diagnostics)).

### Wiring points in this repo
- `net/http/pprof` is not imported anywhere, so nothing is exposed today.
- Add a dev-only listener in `cmd/capri/run.go` (after `logging.Setup`, `backend-go/cmd/capri/run.go:23`) or in `api.Run` / `worker.Run` (`backend-go/pkg/api/api.go:180`, `backend-go/pkg/worker/worker.go:460`).
- API and worker are separate processes, so if both enable pprof they need different ports (the `component` string is already available at `backend-go/cmd/capri/run.go:19-22`).
- The worker's goroutine structure (`backend-go/pkg/worker/worker.go:378-411`, one goroutine per run at `399-405`) is exactly what `go tool trace` visualizes; a trace of a run shows run goroutines waiting on LLM I/O and tool exec.

### Inferences
- The highest value per line of code is: `pprof` listener + `go tool trace` + `GODEBUG=gctrace=1`, all stdlib, all zero-overhead when the listener isn't started.
- `runtime.SetBlockProfileRate(1)` is a bad default (every blocking event); a sampled rate (Pyroscope's example uses 5) is the sane dev setting, and only while investigating.
- Continuous profiling is a second-order need for this app: LLM latency dominates, so CPU profiles of the agent loop are mostly useful for tool/DB/sandbox code, not for the model calls.

### Gaps
- Pyroscope's eBPF-based Alloy profiling on macOS was not verified; the pprof pull mode (`pyroscope.scrape`) is platform-neutral and is the safer recommendation.
- No profile of the current app was captured (read-only investigation; the dev app was left alone).

## Gating instrumentation to development only

### Takeaway
Gate on an environment variable read through the existing `config.Load`, and wrap only when it is on. Do not rely on a noop OTel provider for "off": my benchmark shows `otelhttp` still costs ~1.3 µs and 33 allocations per request with a noop provider. Build tags fit badly because the dev app launches a fixed `go run ./cmd/capri` with no `-tags`, CI compiles with `-tags evals` only, and the packaged app ships the same source.

### Cited Findings
- Config already comes from env + `.env` (`backend-go/pkg/config/config.go:32-43`), with a `truthy` helper (`backend-go/pkg/config/config.go:137-143`) and a `Debug` field (`backend-go/pkg/config/config.go:16,87`).
- The dev app runs `go run ./cmd/capri` from `backend-go/` (`ui/src-tauri/src/sidecar/utils.rs:204-210`); it sets only `CAPRI_DATA_DIR` (`193`) and, in the packaged app, `CAPRI_ENV_FILE` (`188-190`).
- `backend-go/.env.example:1` already ships `DEBUG=true`, and `backend-go/.env:1` has it set.
- Build tags are selected with `-tags` at build time (`go help build`, `go help buildconstraint`, [cmd/go docs](https://pkg.go.dev/cmd/go#hdr-Build_constraints)).
- CI runs `staticcheck -tags evals ./...`, `go vet -tags evals ./...` and `go test ./...` (`.github/workflows/ci.yml:47,51,55`), so devtools-tagged files would never be compiled or vetted by CI.
- `OTEL_SDK_DISABLED` is not supported by the Go SDK ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/)); `autoexport` does support `OTEL_TRACES_EXPORTER=none` ([OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/)).
- There is precedent for dev-only binaries that are not part of the app: `cmd/dbquery` ("isn't part of the app", `backend-go/cmd/dbquery/main.go:1-5`).
- No local benchmark numbers exist for this app; the only repo benchmarks are task-store list benchmarks (`backend-go/pkg/tasks/task_store_test.go:183,228`).

### Options compared
| Approach | Pros | Cons for this repo |
| --- | --- | --- |
| **Env var + conditional wrapping** (recommended) | No build changes; works with `go run`; matches `DEBUG`; can be flipped per process | Code and OTel modules are compiled into the shipped binary (behavior unchanged, binary larger) |
| **Build tags** (`//go:build devtools`) | Nothing in the production binary; zero bytes and zero code when off | Dev launch has no `-tags` (`ui/src-tauri/src/sidecar/utils.rs:207`), so needs `GOFLAGS` in the Tauri env or a Rust change; CI never compiles the tag; two configurations to keep green |
| **Dev-only router/listener** | Necessary shape for pprof/metrics regardless of the switch | Not a switch by itself; must bind loopback and be started only when enabled |
| **OTEL_* vars only** | Standard tooling | `OTEL_SDK_DISABLED` unsupported; exporter vars alone still leave the code wrapped and spans created |

### Recommended shape (proposal)
```go
// pkg/observability/observability.go (new)
type Handle struct{ Enabled bool; Shutdown func(context.Context) error }

func Setup(c config.Config) Handle {
    if !c.Observability { return Handle{Shutdown: func(context.Context) error { return nil }} }
    // sdktrace.NewTracerProvider(WithBatcher(otlptracehttp exporter))
    // sdkmetric.NewMeterProvider(WithReader(prometheus exporter on a registry))
    // start 127.0.0.1 pprof + metrics listeners, one port per component
    // optional: runtime.SetBlockProfileRate / SetMutexProfileFraction from their own flags
}
```
- `Config` gets one field, e.g. `Observability bool` from `CAPRI_OBSERVABILITY` (`backend-go/pkg/config/config.go:13-29,84-96`), and `.env.example` documents it.
- Call `Setup` once in `cmd/capri/run.go` next to `logging.Setup` (`backend-go/cmd/capri/run.go:23`) and defer shutdown.
- At each wiring point, wrap only when enabled: `if h.Enabled { handler = otelhttp.NewHandler(handler, "http.server") }` at `backend-go/pkg/api/api.go:142`; `if h.Enabled { _ = engine.Gorm.Use(tracing.NewPlugin(tracing.WithoutMetrics())) }` at `backend-go/pkg/db/engine.go:112-116`; `if h.Enabled { base = otelhttp.NewTransport(base) }` at `backend-go/pkg/llm/openai.go:60`.
- Export traces to `OTEL_EXPORTER_OTLP_ENDPOINT` (default `http://localhost:4318` over HTTP per the spec defaults, [OTLP exporter docs](https://opentelemetry.io/docs/languages/sdk-configuration/otlp-exporter/)) so otel-tui or Jaeger can be swapped without code changes.

### Overhead when off
- Truly unwrapped: one boolean check per request/run/DB open.
- Wrapped but noop provider: ~1.3 µs and 33 extra allocations per HTTP request (local benchmark below), which is why the wrap itself should be conditional.
- Noop GORM plugin: within benchmark noise on a 500-row query (local benchmark below).
- Noop `slog` wrapper: a type assertion per log call, negligible.

### Inferences
- Env gating fits the codebase's existing configuration model and the fixed `go run` launch path; build tags do not, unless the Rust dev launcher is changed and CI gains a second build.
- If "production binary unchanged" is meant literally (bytes), only build tags achieve that; if it means behavior, conditional wrapping does. The tradeoff should be an explicit decision.
- Because the packaged app sets `CAPRI_ENV_FILE`, an env-gated listener could in principle be enabled in production by a stray `.env`. Defend by requiring the variable and by hard-binding to `127.0.0.1`; optionally also require `DEBUG=true` or refuse to start when `CAPRI_VERSION` is set (the shell removes it in dev, `ui/src-tauri/src/sidecar/utils.rs:195-199`).

### Gaps
- No decision was made by the project on this; the recommendation is mine.
- I did not measure binary-size growth from linking the OTel SDK/exporters.

## Measured overhead: otelhttp and the GORM plugin

### Takeaway
Published and local numbers agree that tracing cost is per-request microseconds and per-span bytes, with no visible latency change; sampling does not remove the wrapper cost. The GORM plugin's recording cost was ~4% on a microbenchmark dominated by the query. Neither matters for Capri's workload (one user, LLM-dominated runs), but the noop-provider cost of `otelhttp` is real enough to justify conditional wrapping.

### Cited Findings
- Coroot's Go measurement (manual SDK: `otelhttp` + `redisotel`, OTLP/HTTP, Go 1.27, a handler doing one Valkey call): CPU 0.106 → 0.159 cores at 100% tracing (+50%), i.e. **0.05 CPU cores per 1,000 requests/s**; p50 latency 0.56 → 0.56 ms and p99 1.3 → 1.0 ms; RSS 13.1 → 15.3 MB; ~350 bytes per span; 5.6 Mbit/s at ~1,993 spans/s ([Coroot: OTel SDK overhead, Go](https://docs.coroot.com/tracing/opentelemetry-overhead/go)).
- Still at 0% sampling, Coroot measured +20% CPU: wrapping, context propagation and the sampling decision happen on every request; sampling only skips recording/serializing/sending ([Coroot: OTel SDK overhead, Go](https://docs.coroot.com/tracing/opentelemetry-overhead/go)).
- Compile-time instrumentation (`otelc`) cost 0.04 CPU cores per 1,000 req/s, +35% on the same app, with a ~3× larger binary ([Coroot: OTel SDK overhead, Go](https://docs.coroot.com/tracing/opentelemetry-overhead/go)).
- Coroot's own caveat: the app does almost nothing but one Valkey call, so the relative percentages are inflated; the absolute per-request cost is the transferable number ([Coroot: OTel SDK overhead, Go](https://docs.coroot.com/tracing/opentelemetry-overhead/go)).
- My local microbenchmarks (Go 1.26.0, darwin/arm64, Apple M3 Pro, `go test -bench . -benchmem -count 3`, scratch modules under `$TMPDIR`, no network exporter):

| Benchmark | ns/op | B/op | allocs/op |
| --- | --- | --- | --- |
| plain `http.Handler` | 655–668 | 5,282 | 12 |
| `otelhttp.NewHandler`, noop provider | 1,971–2,024 | 7,959 | 45 |
| `otelhttp.NewHandler`, SDK recording, no export | 4,161–4,165 | 11,262 | 49 |
| GORM `Find` 500 rows, no plugin | 335,259–338,303 | ~118,930 | 5,337 |
| GORM + plugin, noop provider | 335,037–337,599 | ~119,229 | 5,343 |
| GORM + plugin, SDK recording, no export | 348,093–350,014 | ~123,500 | 5,363 |

  Deltas: otelhttp noop ≈ **+1.3 µs, +2.7 KB, +33 allocs** per request; otelhttp recording ≈ **+3.5 µs, +6 KB, +37 allocs**; GORM plugin noop ≈ **0 (within noise), +6 allocs**; GORM plugin recording ≈ **+11–15 µs (~4%), +4.5 KB, +26 allocs** per query.
- Benchmark caveats: `httptest.NewRequest`/`NewRecorder` are inside the loop and make up most of the ~660 ns baseline; the GORM benchmark used in-memory `glebarez/sqlite` (not SQLCipher) with 1,000 rows and `WHERE value < 500`; no concurrency, no network export, no sampler; the otelhttp recording benchmark set only the tracer provider, so the meter provider stayed noop.

### Inferences
- In Capri the per-run cost is irrelevant: one LLM call takes seconds to minutes (the LLM HTTP timeout defaults to 600 s, `backend-go/pkg/llm/openai.go:19`), against microseconds per span.
- The per-query GORM cost matters most where the worker writes after every message (`backend-go/pkg/worker/worker.go:206-215,430-457`), but with one SQLite connection those writes are already serialized; a few extra microseconds per query is noise next to SQLCipher decryption and disk I/O.
- For the API (one desktop user, sequential requests), even the recording path is far below human-perceptible latency.
- The one number worth designing around is the noop-provider cost: if the developer leaves `otelhttp` wrapped while tracing is disabled, every request still pays ~1.3 µs and allocates; conditional wrapping avoids it.

### Gaps
- I found no published benchmark for `gorm.io/plugin/opentelemetry`; the only GORM plugin numbers here are my local microbenchmark.
- I found no official `otelhttp` benchmark from the OTel project; Coroot's app-level measurement is the only published figure I found.
- No in-app benchmark was run (the dev app was not disturbed); `backend-go/pkg/tasks/task_store_test.go:183,228` is the existing harness to extend if DB overhead needs measuring on real SQLCipher.
