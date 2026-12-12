# Local dev instrumentation for Capri's desktop shell and UI (Rust/Tauri 2 + React/Vite)

Scope: the Rust/Tauri shell in `ui/src-tauri` and the React + Vite frontend in `ui/src`. Local development only, open source only, release builds unchanged.

## Rust/Tauri: tracing + tracing-subscriber, tokio-console, flamegraph/samply/Instruments, criterion, Tauri devtools

### Takeaway
The shell already has a working, if primitive, logging story: `eprintln!` for its own events plus per-sidecar log files that are mirrored to the terminal only in dev. The highest-value Rust-side additions are Tauri's own `tracing` feature (it instruments IPC and window startup, exactly the boundary this app cares about) behind a dev-only Cargo feature, and `samply` for startup/shutdown profiles on macOS. `tokio-console` and `criterion` are noise for this codebase: the shell contains no async code of its own, and there are no CPU-bound pure-Rust routines worth benchmarking.

### Cited Findings

**What the shell logs today**

- The shell has no logging crate and no log levels. `ui/src-tauri/Cargo.toml:12-25` lists no `tracing`, `tracing-subscriber`, `log` or `env_logger` dependency. `tracing` only appears transitively (`h2`, `hyper-util`, `tauri-plugin-deep-link`) in `ui/src-tauri/Cargo.lock:4762-4771`.
- Its own messages are plain `eprintln!`: `ui/src-tauri/src/main.rs:76` (legacy move failure), `:81` (stop sidecar before upgrade), `:86` (database upgrade), `:91` (start sidecar); `ui/src-tauri/src/sidecar/utils.rs:75-76` (child stopped / could not run), `:87` (gave up restarting), `:92` (restart delay); `ui/src-tauri/src/sidecar/worker.rs:151` (could not stop launchd agent).
- Child process output goes to one file per process: `ui/src-tauri/src/sidecar/utils.rs:33-38` (`log_to_file` wires stdout+stderr), used by the API at `ui/src-tauri/src/sidecar/api.rs:86`, by migrations at `ui/src-tauri/src/migrate.rs:16`, and by the launchd agents at `ui/src-tauri/src/sidecar/worker.rs:106-109` plus the plist's `StandardOutPath`/`StandardErrorPath` at `:123-124`.
- `ui/src-tauri/src/logs.rs:13-18` creates `<name>.log` and rotates the previous one to `<name>.old.log` on every launch. The log directory is `~/.capri-dev/logs` in dev and `~/.capri/logs` in release (`ui/src-tauri/src/sidecar/utils.rs:164-171`), documented in `ui/README.md:157` as `api.log`, `worker.log`, `migrate.log`.
- Dev-only terminal mirroring: `ui/src-tauri/src/logs.rs:19-24` spawns a reader thread when `tauri::is_dev()`, with the `[name]` prefix colored only when stdout is a terminal (`:31-38`) and a 200 ms poll loop (`:9`, `:40-56`).
- The Go backend writes its own structured `slog` output into those same files (`backend-go/pkg/api/api.go:6`, `:82`, `:188-226`), so most log volume comes from the sidecars, not the Rust shell.

**Tauri devtools**

- Devtools are enabled by default in debug builds; enabling them in release requires the `devtools` Cargo feature (`https://v2.tauri.app/develop/debug/`; also `tauri-2.13.0/src/lib.rs:34` in the local cargo registry). On macOS the webview inspector is Safari's Web Inspector, opened with right-click → Inspect Element or `Cmd+Option+I` (`https://v2.tauri.app/develop/debug/`).
- The app does not set the window `devtools` option (`ui/src-tauri/tauri.conf.json:14-23`), so it keeps the default (enabled in debug). `ui/src-tauri/Cargo.toml:17` has `features = []`, i.e. no explicit `devtools` feature.
- Programmatic control is `WebviewWindow::open_devtools`/`close_devtools`, themselves gated on `debug_assertions` or the `devtools` feature (`https://v2.tauri.app/develop/debug/`; `tauri-2.13.0/src/webview/webview_window.rs:2648-2702`).

**tracing / tracing-subscriber**

- `tracing` is a structured, span-based instrumentation facade; `tracing-subscriber` provides composable `Layer`s, the `fmt` subscriber, and `EnvFilter` (`https://docs.rs/tracing/latest/tracing/`, `https://docs.rs/tracing-subscriber/latest/tracing_subscriber/`).
- Tauri exposes a `tracing` feature that "enables tracing for window startup, plugins, `Window::eval`, events, IPC, updater and custom protocol request handlers" (crate docs: `tauri-2.13.0/src/lib.rs:28` in the local cargo registry; the feature is defined at `tauri-2.13.0/Cargo.toml:117-121`). The `#[tauri::command]` macro emits an `ipc::request::run` debug span when that feature is on (`tauri-macros-2.8.0/src/command/wrapper.rs:265-267`, `:386-390`), and the IPC protocol emits `ipc::request::handle` spans (`tauri-2.13.0/src/ipc/protocol.rs:73`).

**tokio-console**

- It needs the Tokio `tracing` dependency feature, the `tokio_unstable` cfg at build time (`RUSTFLAGS="--cfg tokio_unstable"` or `.cargo/config.toml`), `tokio`/`runtime` targets at TRACE, and `console-subscriber` in the app (`https://docs.rs/console-subscriber/latest/console_subscriber/`).
- `console-subscriber::init()` installs a global subscriber and a gRPC server; the CLI connects to `localhost:6669` by default (`https://github.com/tokio-rs/console`).
- Alternating builds with and without `tokio_unstable` causes full rebuilds (`https://docs.rs/console-subscriber/latest/console_subscriber/`).
- The shell does not use async/await: its concurrency is `std::thread` (`ui/src-tauri/src/main.rs:73`, `:130`, `:148`; `ui/src-tauri/src/sidecar/utils.rs:54`; `ui/src-tauri/src/logs.rs:23`), blocking `Command::wait` (`ui/src-tauri/src/sidecar/utils.rs:68`), and sleeps (`ui/src-tauri/src/main.rs:168`; `ui/src-tauri/src/sidecar/utils.rs:93`).

**flamegraph / samply / Instruments**

- `cargo flamegraph` supports macOS via `xctrace` (not `perf`) and defaults to profiling `cargo run --release` (`https://github.com/flamegraph-rs/flamegraph`). `xctrace` exists on this machine (`/usr/bin/xctrace`), while `cargo-flamegraph` is not installed.
- `samply` is a sampling profiler that uses the Firefox Profiler UI; it works on macOS, Linux and Windows, and on macOS/Windows it collects both on- and off-CPU samples (`https://github.com/mstange/samply`). It cannot profile system-signed executables on macOS, and attaching to a running process needs a one-time `samply setup` (`https://github.com/mstange/samply`). It recommends a `profiling` Cargo profile (`inherits = "release"`, `debug = true`) for full stacks (`https://github.com/mstange/samply`).
- `cargo-flamegraph`'s README itself recommends samply for better macOS support (`https://github.com/flamegraph-rs/flamegraph`).
- Apple Instruments is a free but proprietary part of Xcode, not open source (`https://developer.apple.com/xcode/instruments/`), so it falls outside the "open source only" constraint; `xctrace` is what `cargo flamegraph` drives on macOS anyway.

**criterion**

- Criterion is a statistically rigorous micro-benchmark harness for Rust (`https://bheisler.github.io/criterion.rs/book/`). The shell's testable units are process supervision and signalling (`ui/src-tauri/src/sidecar/utils.rs:218-335`) and plist assembly (`ui/src-tauri/src/sidecar/worker.rs:295-363`), i.e. I/O, sleeps and launchd calls, not CPU-bound functions.

### Inferences

- **Best Rust-side buy: `tauri/tracing` + a dev-only `tracing-subscriber`.** Because Tauri's feature instruments IPC command handlers (`tauri-macros-2.8.0/src/command/wrapper.rs:265-267`) and this app's IPC surface is tiny (`api_token`, `api_url`, `quit_app`, `cancel_quit`, `ack_quit_warning` at `ui/src-tauri/src/main.rs:97-103`; `ui/src-tauri/src/sidecar/api.rs:105-113`), one subscriber layer gives spans for every invoke plus Tauri's event emission (`app.emit("quit-warning")` at `ui/src-tauri/src/main.rs:161`) with no manual instrumentation. Wiring: a `[features] dev-tools = ["tauri/tracing", "dep:tracing-subscriber", ...]` plus optional deps, `tracing_subscriber::fmt().with_env_filter(EnvFilter::from_default_env()).init()` at the top of `main`, and `pnpm tauri dev -f dev-tools` (the CLI supports `-f/--features`; verified with `tauri dev --help` in `ui/node_modules`). Without the feature, nothing compiles into the binary.
- **The shell's own `eprintln!`s would be better as `tracing` events, but that is a small refactor with a small payoff**, because there are only ~10 messages and the log volume is dominated by the Go children writing to `api.log`/`worker.log` (`ui/src-tauri/src/sidecar/utils.rs:33-38`).
- **tokio-console is noise here.** It displays async tasks and resources; the app's Rust code creates none (all `std::thread` and blocking calls, cited above). You would mostly be inspecting Tauri/plugin internals, and you would pay for `tokio_unstable` full rebuilds.
- **For CPU profiles, prefer `samply` over `cargo flamegraph` on macOS.** Both work (`samply` natively, `flamegraph` through `xctrace`), but samply also captures off-CPU time, which matters because the shell spends its life waiting on children and sleeps. Use it on the startup/shutdown paths (`ui/src-tauri/src/main.rs:71-94`, `:128-136`) and with a `profiling` profile (`debug = true`) because the release profile strips symbols (`ui/src-tauri/Cargo.toml:27-30`).
- **Most Rust-side time is not in Rust.** LLM calls, SQLite and sandbox work happen in the Go sidecar (started from `ui/src-tauri/src/sidecar/api.rs:77-98` and `ui/src-tauri/src/sidecar/worker.rs:49-51`), and rendering happens in the webview. A Tauri-process flamegraph will mostly show the webview/runtime, which is why the React-side tools below matter more.
- **Criterion is noise** unless a pure function appears later (e.g. log parsing or run-log formatting); process-level tests belong in the existing `#[test]` suite, not criterion.

### Gaps
- No measured profile of the dev app was taken (read-only investigation, and the running dev app must not be disturbed), so the relative cost of startup vs. webview vs. Go sidecar is inferred, not measured.
- Tauri's `tracing` feature coverage on macOS was read from the crate source and docs, not exercised in this app.
- Apple Instruments was not evaluated beyond noting it is proprietary.

## React/Vite: React DevTools profiler, why-did-you-render, `<Profiler>`, Vite build/analyze tooling, bundle visualizers, web-vitals, Chrome DevTools performance traces

### Takeaway
The UI has essentially no debugging instrumentation: two `console.warn/error` calls and nothing else. The React DevTools Profiler (via the standalone `react-devtools` package, because the Tauri webview on macOS is Safari and Safari has no React DevTools extension) is the best first step, followed by a temporary `<Profiler>` around the streaming chat subtree. why-did-you-render, web-vitals and bundle visualizers are low-value for a locally bundled desktop app; Vite's own `--profile`/`--debug` flags and the Safari Web Inspector cover the rest.

### Cited Findings

**What the UI has today**

- No React/Vite instrumentation is installed: `ui/package.json:48-65` has no `react-devtools`, `why-did-you-render`, `web-vitals`, `rollup-plugin-visualizer` or `vite-bundle-visualizer`.
- Only two console calls exist in `ui/src` (a grep for `console.*`, `debugger`, `devtools`, `performance.*`): `ui/src/components/app/updater.ts:27` (`console.warn` on update-check failure) and `ui/src/lib/theme.ts:33` (`console.error` on theme failure). There are no `performance.mark/measure`, no `<Profiler>` and no request logging in `ui/src/api/client.ts:10-28`.
- No `import.meta.env` or `VITE_*` usage exists anywhere in `ui/src` (grep for `import.meta.env|VITE_|process.env|NODE_ENV|DEBUG`), so there is currently no mode- or env-gated debug code.
- `ui/vite.config.ts:6-22` has only the React and Tailwind plugins, aliases, and a fixed dev server on port 3000; it has no `mode` handling, no `build` options and no `test` block. Vitest is run with `vitest run` (`ui/package.json:22`) and per-file `// @vitest-environment jsdom` headers (e.g. `ui/src/components/task/RunPage.test.tsx:1`), with `jsdom` in devDependencies (`ui/package.json:61`).
- Installed Vite is 6.4.6 (`vite --version`), while `ui/package.json:64` declares `^6.3.5`.
- React 19 is declared at `ui/package.json:40-41` (`^19.1.0`); the installed copy is 19.3.1.
- The app runs under `StrictMode` (`ui/src/main.tsx:12-16`), which intentionally double-invokes renders in development (`https://react.dev/reference/react/StrictMode`).
- The two places re-renders are generated: 5-second polling of four lists (`ui/src/App.tsx:24`, `:43-46`; interval loop in `ui/src/hooks/usePolling.ts:24-29`) and the SSE chat stream, where every token spreads a new state object and notifies all listeners (`ui/src/lib/liveReplies.ts:23-28`, `:47-66`).

**React DevTools**

- React Developer Tools gives Components and Profiler panels; on Safari (and other browsers without an extension) React's docs say to use the standalone `react-devtools` npm package connected with `<script src="http://localhost:8097"></script>` in `<head>` (`https://react.dev/learn/react-developer-tools`).
- On macOS the Tauri webview inspector is Safari's Web Inspector (`https://v2.tauri.app/develop/debug/`), and React DevTools is not offered as a Safari extension (`https://react.dev/learn/react-developer-tools` lists Chrome, Firefox and Edge, plus the standalone app for Safari).

**`<Profiler>`**

- `<Profiler id onRender>` measures a subtree and reports `phase`, `actualDuration`, `baseDuration`, `startTime` and `commitTime`; the docs note that profiling adds overhead, is disabled in production builds by default, and that the component should be used only when necessary (`https://react.dev/reference/react/Profiler`).

**why-did-you-render**

- WDYR monkey-patches React to report avoidable re-renders; the current release is tested with React 19 only and needs the Babel `jsxImportSource: '@welldone-software/why-did-you-render'` during development (`https://github.com/welldone-software/why-did-you-render`).
- Its README warns it was not tested with React Compiler and is believed incompatible, and that it should never be used in production because it slows React down (`https://github.com/welldone-software/why-did-you-render`).

**Vite tooling**

- `import.meta.env.DEV/PROD/MODE` are built-in constants, `VITE_`-prefixed vars are exposed to client code, and `.env.[mode]` files load per mode (`https://vite.dev/guide/env-and-mode`).
- Vite's performance guide recommends `vite --debug plugin-transform` for transform timings and `vite --profile` (press `p` + enter to write a `.cpuprofile` for speedscope) (`https://vite.dev/guide/performance`). The installed Vite 6.4.6 supports both: `--debug` is in `vite --help`, and `--profile` is handled in `ui/node_modules/vite/bin/vite.js:23`, `:65-72` (which sets `global.__vite_profile_session`), with the `p` shortcut and `.cpuprofile` writer at `ui/node_modules/vite/dist/node/cli.js:665-681`, `:789-792` (the flag is not listed in `--help`).

**Bundle visualizers**

- `rollup-plugin-visualizer` produces treemap/sunburst/flamegraph/network reports from a Vite build, and is installed as a dev dependency (`https://github.com/btd/rollup-plugin-visualizer`).

**web-vitals**

- `web-vitals` measures CLS, INP, LCP, FCP and TTFB in the field, is ~3 KB brotli'd, and is meant for real-user monitoring via a callback (`https://github.com/GoogleChrome/web-vitals`).

**Chrome DevTools performance traces**

- The Performance panel records and analyzes runtime traces (https://developer.chrome.com/docs/devtools/performance). Chrome cannot attach to a WKWebView; the Tauri window on macOS is WKWebView, inspected by Safari (`https://v2.tauri.app/develop/debug/`).

### Inferences

- **React DevTools Profiler is the best first tool, with one macOS wrinkle.** Because the Tauri webview is inspected by Safari, the browser extension is unavailable; either add the standalone hook in dev (`react-devtools` + `<script src="http://localhost:8097">` in `ui/index.html`, guarded by a dev-only mode) or open `http://localhost:3000` in Chrome/Firefox and profile there. The second option is simpler but loses IPC: `invoke('api_url')`/`invoke('api_token')` (`ui/src/api/client.ts:8-11`) have no Tauri internals in a plain browser, so `BackendGate` (`ui/src/components/app/BackendGate.tsx:13-37`) will retry forever and only the shell UI renders. Dev-only IPC mocking would be needed for a faithful browser profile.
- **A temporary `<Profiler>` around the chat stream is the targeted second step.** `liveReplies.ts:26-27` creates a new object and notifies every listener per token; wrapping `Chat` (`ui/src/App.tsx:95-102`) and logging `actualDuration` vs `baseDuration` would show whether the streaming path dominates commits. Remove it after the measurement (docs explicitly warn about overhead and limited use, `https://react.dev/reference/react/Profiler`).
- **WDYR is poor value here.** It needs a Babel `jsxImportSource` switch in the Vite React plugin for dev, is untested with React Compiler, and `StrictMode` (`ui/src/main.tsx:12`) doubles renders, so its output would be noisy. The app's re-render sources are intentional polling and streaming, not accidental prop-identity churn.
- **Chrome DevTools performance traces are still useful, but not inside Tauri.** Use them on `http://localhost:3000` in Chrome for layout/paint/JS analysis, and use Safari's Timelines/JS profiler in the actual webview when Tauri startup or IPC is involved. Since there is no network in production (`ui/src-tauri/tauri.conf.json` loads local assets), Chrome's network-focused advice mostly does not apply.
- **Bundle visualizers are a cheap one-off, not a workflow.** The desktop app loads local files, so bundle size affects parse/startup time rather than download time. Gate the plugin on a mode (e.g. `mode === 'analyze'`) so normal builds are unchanged.
- **web-vitals is near-noise in a desktop webview.** There is no field traffic or analytics endpoint (the production CSP allows only IPC connections, `ui/src-tauri/tauri.conf.json:24-33`), LCP/CLS are dominated by the single startup render, and INP is better diagnosed with the Profiler or a trace. Its only honest use is `onINP(console.log)` in dev.
- **Vite's `--profile` is the right tool for build-time problems**, and `--debug plugin-transform` for a slow dev reload; no extra dependency is needed (`https://vite.dev/guide/performance`).

### Gaps
- No profile was recorded, so which subtree actually re-renders most during streaming is unknown.
- React DevTools standalone against the Tauri WKWebView was not tried; whether the `localhost:8097` hook loads cleanly in the Tauri dev webview is unverified.
- The app's bundle size and build time were not measured.

## Keeping each one dev-only: Cargo features, cfg(debug_assertions), Vite mode/env, Tauri dev-only windows or menus

### Takeaway
Rust-side tools should hang off an off-by-default Cargo feature (with optional deps) plus `cfg(debug_assertions)` where appropriate; `tokio_unstable` should live in a wrapper script, never a committed global `.cargo/config.toml`. Frontend tools should be gated by `import.meta.env.DEV` or a dedicated `--mode` and dynamic imports, so Rollup tree-shakes them out of `vite build`. Dev-only Tauri windows need their own capability entry, because the default capability is scoped to the `main` window.

### Cited Findings
- Tauri's debug guide recommends `#[cfg(dev)]`/`cfg!(dev)` for `tauri dev`-only code, `tauri::is_dev()` at runtime, and `cfg(debug_assertions)` for both `tauri dev` and `tauri build --debug` (`https://v2.tauri.app/develop/debug/`).
- The app already uses the runtime check: `tauri::is_dev()` in `ui/src-tauri/src/logs.rs:19`, `ui/src-tauri/src/main.rs:62`, and `ui/src-tauri/src/sidecar/utils.rs:110`, `:165`, `:176`, `:195`; `ui/src-tauri/src/sidecar/worker.rs:94`, `:157`, `:180`, `:262`, `:268`, `:276`.
- `ui/src-tauri/Cargo.toml` has no `[features]` section at all (`:1-30`), so adding an off-by-default feature changes nothing for existing builds. Its release profile sets `codegen-units = 1`, `lto = true`, `strip = true` (`:27-30`), which is why a separate `[profile.profiling]` (as samply recommends, `https://github.com/mstange/samply`) is needed rather than touching `release`.
- The Tauri CLI passes features through `tauri dev -f/--features` (verified with `tauri dev --help`; the script is `ui/package.json:20`).
- `tokio_unstable` must be set at build time via `RUSTFLAGS` or `.cargo/config.toml`, and switching between builds with and without it forces full rebuilds (`https://docs.rs/console-subscriber/latest/console_subscriber/`). This repo has no `.cargo/config.toml`.
- Vite gates code on `import.meta.env.DEV`, exposes only `VITE_`-prefixed vars, and supports `.env.[mode]` plus `--mode` (`https://vite.dev/guide/env-and-mode`). The repo currently uses none of this (no `import.meta.env` matches in `ui/src`).
- The default capability applies to `windows: ["main"]` only (`ui/src-tauri/capabilities/default.json:4`), so a second window with another label receives none of its permissions (e.g. `core:default`, `http:default` at `:5-18`).
- The app has a single window configured (`ui/src-tauri/tauri.conf.json:14-23`) and no menu configured anywhere in `main.rs` or `tauri.conf.json`.

### Inferences
- Rust recipe: add `[features] dev-tools = ["tauri/tracing", "dep:tracing-subscriber", "dep:console-subscriber"]` and mark those deps `optional = true`. Guard initialization with `#[cfg(feature = "dev-tools")]` (or `debug_assertions` if you also want it in `tauri build --debug`). Normal `pnpm run app:build` is unchanged; `pnpm tauri dev -f dev-tools` opts in.
- Put `RUSTFLAGS="--cfg tokio_unstable"` in a throwaway script or a shell alias, not in a committed config, so release builds and normal dev builds keep a warm cache (`https://docs.rs/console-subscriber/latest/console_subscriber/`).
- Frontend recipe: `if (import.meta.env.DEV) { const { default: init } = await import('./dev/instrument') ; init() }` at the top of `ui/src/main.tsx`, or a separate `--mode instrument` and `defineConfig(({ mode }) => ...)` in `ui/vite.config.ts`; `import.meta.env.DEV` is statically replaced so the dynamic import is dropped from production builds (`https://vite.dev/guide/env-and-mode`).
- A dev-only debug window (e.g. a tokio-console-style log pane) should be created in `setup` under `cfg(debug_assertions)` and get a capability entry listing its label; otherwise it cannot call IPC (`ui/src-tauri/capabilities/default.json:4`).
- Do not add the `devtools` Cargo feature to the normal dependency list: it is on by default in debug builds, and in release it enables private macOS APIs (`https://v2.tauri.app/develop/debug/`).

### Gaps
- No actual dev-only feature was added (read-only investigation).
- Whether a `[profile.profiling]` in this Cargo.toml interacts with the Tauri CLI's own profile selection was not tested.

## Which of these actually pay off in a Tauri + React app of this size, and which are noise?

### Takeaway
Payoff ranking: Tauri devtools (zero setup) > React DevTools Profiler > a targeted `<Profiler>` around chat streaming > `tauri/tracing` behind a dev feature > `samply` for startup/shutdown > Vite `--profile`/`--debug` > bundle visualizer (one-off). Noise: tokio-console, criterion, WDYR, web-vitals, and Chrome performance traces pointed at the Tauri window.

### Cited Findings
- The Rust shell is small and I/O-bound: sidecar supervision and signalling (`ui/src-tauri/src/sidecar/utils.rs:43-160`), launchd plist management (`ui/src-tauri/src/sidecar/worker.rs:84-218`), and a log tail (`ui/src-tauri/src/logs.rs:40-56`). Its only async runtime is Tauri's, not its own (all `std::thread`, cited above).
- The UI's hot paths are the 5 s polling loop (`ui/src/App.tsx:24`; `ui/src/hooks/usePolling.ts:24-29`) and per-token SSE updates (`ui/src/lib/liveReplies.ts:23-28`).
- React's docs state that `<Profiler>` adds overhead and should be used sparingly (`https://react.dev/reference/react/Profiler`); WDYR's docs warn against production use and note React Compiler incompatibility (`https://github.com/welldone-software/why-did-you-render`).
- tokio-console's value is async task/resource visibility (`https://github.com/tokio-rs/console`), which this shell has none of.
- samply gives interactive flame graphs and on/off-CPU samples on macOS (`https://github.com/mstange/samply`); cargo-flamegraph on macOS shells out to `xctrace` (`https://github.com/flamegraph-rs/flamegraph`).
- web-vitals targets field measurement of real users (`https://github.com/GoogleChrome/web-vitals`); this desktop app has no field telemetry and its production CSP restricts connections to IPC (`ui/src-tauri/tauri.conf.json:24-33`).

### Inferences
- **High value:** Safari Web Inspector (already available via devtools in debug builds) for console/network/JS profile of the real webview; React DevTools Profiler for commit-level hot spots; `<Profiler>` on `Chat` when chasing streaming jank.
- **Medium value:** `tauri/tracing` + `tracing-subscriber` because it lights up IPC and events for free; `samply` when startup or shutdown feels slow; Vite `--profile` for build slowness.
- **Low value / noise:** `tokio-console` (no async code), `criterion` (no CPU-bound units), WDYR (StrictMode noise, Babel hack, React Compiler risk), `web-vitals` (no field users, no endpoint), bundle visualizer (local assets; use once), Chrome traces of the Tauri window (impossible; use Safari there).
- Notably, the largest performance lever may be architectural rather than a tool: the per-token `update()` in `liveReplies.ts:23-28` notifies every listener and replaces the reply object, which invites many small commits. Instrument first, then consider batching.

### Gaps
- No comparative measurements exist to rank these empirically; the ranking is based on what each tool can observe given the code.

## Boundary tracing: IPC commands and the API at localhost:8000

### Takeaway
There is one clean choke point for every UI → backend call (`send()` in `ui/src/api/client.ts`) and one for streams (`streamEvents`), so a few `performance.mark/measure` calls or a dev-only fetch wrapper would cover the whole boundary. On the Rust side, the IPC commands are few and the Tauri `tracing` feature already emits spans for them. Cross-process correlation is weak today: the Go backend logs with `slog` but has no request IDs or request-logging middleware, and the API listens on a random port in the app (8000 only when run standalone).

### Cited Findings
- IPC commands registered: `sidecar::api::api_token`, `sidecar::api::api_url`, `quit_app`, `cancel_quit`, `ack_quit_warning` (`ui/src-tauri/src/main.rs:97-103`); the first two are defined at `ui/src-tauri/src/sidecar/api.rs:105-113`, the rest at `ui/src-tauri/src/main.rs:221-236`.
- The UI caches both `api_url` and the token promise, so each IPC call happens once per app session (`ui/src/api/client.ts:5-8`, `:11`).
- All requests go through `send()` (`ui/src/api/client.ts:10-28`), which prepends the URL and bearer token; SSE goes through `streamEvents()` (`:37-61`).
- The app picks a random free port at startup (`ui/src-tauri/src/sidecar/api.rs:60`) and passes it to the backend as `PORT` (`:80-84`); the UI receives it via `api_url` (`:73`, `:110-113`).
- Run standalone, the Go backend defaults to port 8000 (`backend-go/pkg/config/config.go:62-64`).
- The backend's middleware only checks the Host header and CORS; it does not log requests (`backend-go/pkg/api/api.go:146-176`).
- The backend logs with `slog` (`backend-go/pkg/api/api.go:6`, `:82`, `:188-226`, `:249`) but the repo contains no pprof, metrics or OpenTelemetry endpoints (a grep for `pprof|/debug|/metrics|prometheus|otel|opentelemetry` in `backend-go` matched only unrelated eval-metrics imports).
- Tauri IPC spans: `ipc::request::handle` (`tauri-2.13.0/src/ipc/protocol.rs:73`) and `ipc::request::run` from the command macro (`tauri-macros-2.8.0/src/command/wrapper.rs:265-267`), both active only with the `tracing` feature.
- The webview reaches the API through the HTTP plugin (`ui/src/api/client.ts:2`), and the capability allows `http://127.0.0.1:*/*` (`ui/src-tauri/capabilities/default.json:15-18`); production CSP `connect-src` is limited to `ipc: http://ipc.localhost` (`ui/src-tauri/tauri.conf.json:27`).

### Inferences
- **Instrument the two client functions, not every API module.** A dev-only wrapper in `send()` that records `performance.mark('api-start')`, `performance.measure(...)` keyed by `path`, and logs slow requests (>250 ms) captures chats, tasks, settings and usage at once (`ui/src/api/client.ts:10-28`); doing the same around the reader loop in `streamEvents()` (`:37-61`) captures time-to-first-token and inter-token gaps. Both can be gated on `import.meta.env.DEV`.
- **For cross-boundary correlation, add a request ID.** The UI could send an `X-Request-Id` header (one line in `send()`), and the Go middleware (`backend-go/pkg/api/api.go:146-176`) could put it in its `slog` context; without that, a slow UI request cannot be matched to a line in `api.log`.
- **Direct webview → `localhost:8000` experiments are dev-only.** In the packaged app the API is on a random port and the CSP allows only IPC (`ui/src-tauri/tauri.conf.json:27`), so a dev fetch to 8000 would only work while running the Go backend separately and with a relaxed CSP. Prefer tracing through the existing plugin-http path.
- **The quit path is the other boundary worth a span:** `quit-warning` event (`ui/src-tauri/src/main.rs:161`) → UI ack (`:234-236`) → blocking `GET /status` and `GET /config` from Rust (`ui/src-tauri/src/main.rs:174-198`), with a 2 s client timeout (`:179`) and a 5 s wait loop (`:164-169`).
- tokio-console would not help across this boundary; the API and worker are separate Go processes, so Go-side `slog` timing plus the client-side measures are the right pairing.

### Gaps
- No pprof/metrics endpoint exists in the Go backend, so server-side per-request timing would need a new middleware (out of this read-only scope).
- The actual effect of Tauri's CSP in dev was not tested; dev pages are served by Vite (`ui/src-tauri/tauri.conf.json:9`), so the production CSP may not apply there.
