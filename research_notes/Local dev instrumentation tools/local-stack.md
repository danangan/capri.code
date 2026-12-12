# Local dev instrumentation tools

Target app: macOS desktop app on Apple Silicon (M3 Pro, 18 GB RAM, 11 cores, Podman installed, no Docker), with a Go 1.26 backend, a Tauri 2 shell written in Rust, and a React 19 UI (`backend-go/go.mod`, `ui/package.json`, `ui/src-tauri/Cargo.toml` in the project checkout). All tools below must be open source, local, and account-free.

## Compare the all-in-one options: Grafana LGTM (otel-lgtm or Alloy), Jaeger all-in-one, SigNoz, Uptrace, OpenObserve, Zipkin, VictoriaMetrics + Grafana, and the OpenTelemetry Collector. Which run well via Docker/Podman Compose on Apple Silicon, what RAM do they use, and which are single-binary?

### Takeaway

Every image checked publishes a `linux/arm64` variant, so all of them can run natively under Docker Desktop or a Podman machine on Apple Silicon. `grafana/otel-lgtm` is the only one-container option that covers traces, metrics, logs and profiles with one UI (Grafana). The genuinely lightweight options are OpenObserve and Jaeger; SigNoz and Uptrace carry a ClickHouse stack and want several GB of RAM.

### Cited Findings

**Apple Silicon support (all checked on Docker Hub, December 2026)**
- `grafana/otel-lgtm`: `amd64`, `arm64`; compressed image about 958 MB (the Docker Hub page rounds it to 918.4 MB) — [Docker Hub](https://hub.docker.com/r/grafana/otel-lgtm)
- `jaegertracing/jaeger`: `amd64`, `arm64`, `ppc64le`, `s390x`; 56.7 MB compressed — [Docker Hub](https://hub.docker.com/r/jaegertracing/jaeger)
- `openzipkin/zipkin`: `amd64`, `arm64`, `ppc64le`, `s390x`; 155 MB compressed — [Docker Hub](https://hub.docker.com/r/openzipkin/zipkin)
- `uptrace/uptrace`: `amd64`, `arm64`; 48 MB compressed; `clickhouse/clickhouse-server` also publishes `arm64` — [Docker Hub uptrace](https://hub.docker.com/r/uptrace/uptrace), [Docker Hub ClickHouse](https://hub.docker.com/r/clickhouse/clickhouse-server)
- `openobserve/openobserve`: `amd64`, `arm64`; 252 MB compressed for the latest tag checked — [Docker Hub](https://hub.docker.com/r/openobserve/openobserve)
- `signoz/signoz`: `amd64`, `arm64`; 75 MB compressed (the stack is much larger than this one image) — [Docker Hub](https://hub.docker.com/r/signoz/signoz)
- `grafana/pyroscope`, `grafana/tempo`, `grafana/loki`, `grafana/grafana`: all `amd64`, `arm64`; `prom/prometheus`, `otel/opentelemetry-collector-contrib`, `victoriametrics/victoria-metrics` and `grafana/alloy` also publish `arm64` — [Docker Hub Pyroscope](https://hub.docker.com/r/grafana/pyroscope), [Docker Hub Tempo](https://hub.docker.com/r/grafana/tempo), [Docker Hub Loki](https://hub.docker.com/r/grafana/loki), [Docker Hub Grafana](https://hub.docker.com/r/grafana/grafana), [Docker Hub Prometheus](https://hub.docker.com/r/prom/prometheus), [Docker Hub Collector](https://hub.docker.com/r/otel/opentelemetry-collector-contrib), [Docker Hub VictoriaMetrics](https://hub.docker.com/r/victoriametrics/victoria-metrics), [Docker Hub Alloy](https://hub.docker.com/r/grafana/alloy)
- Docker Desktop on a Mac runs containers in one Linux VM, and its memory limit defaults to 50% of the host's RAM (about 9 GB on this 18 GB machine), with 1 GB of swap — [Docker Desktop settings](https://docs.docker.com/desktop/settings/mac)

**Grafana LGTM / `grafana/otel-lgtm`**
- `grafana/otel-lgtm` bundles the OpenTelemetry Collector, Prometheus, Tempo, Loki, Pyroscope and Grafana in one image, with an optional eBPF auto-instrumentation mode (OBI) — [GitHub grafana/docker-otel-lgtm](https://github.com/grafana/docker-otel-lgtm)
- It exposes Grafana on 3000, OTLP gRPC on 4317, OTLP HTTP on 4318, Prometheus on 9090, Tempo on 3200 and Pyroscope on 4040 — [Grafana docs](https://grafana.com/docs/opentelemetry/docker-lgtm), [run-lgtm.sh](https://github.com/grafana/docker-otel-lgtm/blob/main/run-lgtm.sh)
- The docs call it a backend for development, demo and testing, not production — [Grafana docs](https://grafana.com/docs/opentelemetry/docker-lgtm)
- Its collector config receives OTLP on 4317/4318 with CORS `allowed_origins: http://*`, routes traces to Tempo (4418), metrics to Prometheus (`/api/v1/otlp`), logs to Loki (`/otlp`) and profiles over gRPC to Pyroscope (4040) — [otelcol-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/otelcol-config.yaml)
- On Apple Container the default 1 GB is described in the run script as "too small for the stack"; the script asks for `2G` by default (`LGTM_CONTAINER_MEMORY`) — [run-lgtm.sh](https://github.com/grafana/docker-otel-lgtm/blob/main/run-lgtm.sh)
- `grafana/alloy` is a separate collector/agent binary; it is not part of the `otel-lgtm` image, which uses the OpenTelemetry Collector instead — [GitHub grafana/docker-otel-lgtm](https://github.com/grafana/docker-otel-lgtm)

**Jaeger all-in-one**
- Jaeger v2 is a single binary built on the OpenTelemetry Collector framework; the all-in-one role combines collector and query, and by default uses in-memory storage that is lost on restart — [Jaeger architecture](https://www.jaegertracing.io/docs/2.23/architecture)
- The all-in-one image is 56.7 MB compressed and exposes the UI/query API on 16686 and OTLP on 4317/4318; the UI is traces only — [Docker Hub](https://hub.docker.com/r/jaegertracing/jaeger), [Getting started](https://www.jaegertracing.io/docs/latest/getting-started)
- In-memory storage has no trace limit by default; `--memory.max-traces` sets one. Badger is the alternative embedded store, exclusive to all-in-one, ephemeral by default — [Jaeger deployment](https://www.jaegertracing.io/docs/1.74/deployment/)

**SigNoz**
- SigNoz runs as a multi-container stack (SigNoz core, ClickHouse, PostgreSQL, ClickHouse Keeper, collector) via Foundry-generated Compose; the old `install.sh` and bundled compose files were deprecated in v0.130.0. It requires at least 4 GB allocated to Docker and exposes the UI on 8080, OTLP on 4317/4318 — [SigNoz Docker install](https://signoz.io/docs/install/docker)
- Default retention is 7 days for logs and traces and 30 days for metrics — [SigNoz Docker install](https://signoz.io/docs/install/docker)
- Observed idle usage: about 1.6 GB for the full stack (ClickHouse ~775 MB, ZooKeeper ~775 MB, SigNoz ~50 MB, collector ~35 MB) and about 3.4 GB under moderate load; disk images ~2.7 GB — [Virtua.Cloud comparison](https://www.virtua.cloud/learn/en/tutorials/self-host-signoz-openobserve-vps)
- A separate measurement on a 3 GB host reports the whole v0.144.0 stack at just under 1.3 GiB with ClickHouse at ~900 MiB, and notes the official 4 GB recommendation still applies under real load — [s-edv guide](https://s-edv.com/anleitungen/signoz-docker-compose-observability-selfhosting)

**Uptrace**
- The Uptrace server is a single binary but needs ClickHouse, PostgreSQL and Redis; latest release v2.2.0 requires ClickHouse 26.3+, PostgreSQL 15+ and Redis 6+ — [Uptrace self-hosting](https://uptrace.dev/get/hosted), [GitHub uptrace/uptrace](https://github.com/uptrace/uptrace)
- The Compose example runs `uptrace/uptrace`, ClickHouse, PostgreSQL, Redis and an OTel Collector; OTLP gRPC is on 14317 and the UI plus OTLP/HTTP on 14318 in that example, because Uptrace's own receiver is remapped rather than using the default 4317/4318 — [Uptrace Docker guide](https://uptrace.dev/get/hosted/docker)
- A third-party Compose template lists a requirement of 2 CPU cores and 4 GB RAM — [Uptrace deployment template](https://docker.weifengx.com/app/uptrace)

**OpenObserve**
- OpenObserve is a single Rust binary that stores logs, metrics, traces and RUM events as Parquet; single-node mode with SQLite metadata and local disk is the default and needs no external database — [OpenObserve architecture](https://openobserve.ai/docs/architecture), [SelfHost Atlas](https://selfhostatlas.com/self-host/openobserve)
- Minimum is listed as 512 MB RAM, with about 209–325 MB measured at idle and ~603 MB of Docker disk; under ingest it peaked at 532–665 MB and settled to 278–369 MB afterwards — [SelfHost Atlas](https://selfhostatlas.com/self-host/openobserve), [OpenObserve 1.0 Docker test](https://jacar.es/en/how-to-install-openobserve-with-docker)
- Data retention defaults to 3650 days unless `ZO_COMPACT_DATA_RETENTION_DAYS` is set — [s-edv OpenObserve guide](https://s-edv.com/anleitungen/openobserve-docker-compose-observability-selfhosting)
- At idle it used ~310 MB versus SigNoz's ~1.6 GB; under moderate load ~650 MB versus ~3.4 GB — [Virtua.Cloud comparison](https://www.virtua.cloud/learn/en/tutorials/self-host-signoz-openobserve-vps)

**Zipkin**
- Zipkin runs as a self-contained executable jar (`java -jar zipkin.jar`) or a container, with the UI on 9411; storage defaults to in-memory, and the Docker image is 155 MB compressed — [Zipkin quickstart](https://zipkin.io/pages/quickstart), [Docker Hub](https://hub.docker.com/r/openzipkin/zipkin)
- The quickstart also offers `brew install zipkin`, so it can run without any container runtime — [Zipkin quickstart](https://zipkin.io/pages/quickstart)
- It is traces only; it does not store metrics, logs or profiles.

**VictoriaMetrics + Grafana**
- VictoriaMetrics single-node is one process with no dependencies (one binary or one `victoriametrics/victoria-metrics` container), serving PromQL/MetricsQL and its own `vmui` on 8428; Grafana is a second container for dashboards — [VictoriaMetrics quick start](https://docs.victoriametrics.com/victoriametrics/quick-start)
- The official Compose example pairs `victoriametrics/victoria-metrics:v1.158.0` with `grafana/grafana:12.2.0` (the current Grafana release is 13.4.0) and provisioning for the Prometheus datasource — [compose-vm-single.yml](https://github.com/VictoriaMetrics/VictoriaMetrics/blob/master/deployment/docker/compose-vm-single.yml)
- A third-party measurement on Windows reports 156 MiB for VictoriaMetrics and 260 MiB for Grafana at idle; the VictoriaMetrics image is 57 MB on disk — [diylabhub guide](https://diylabhub.com/victoriametrics)
- This combination covers metrics only. Traces, logs and profiles need Tempo, Loki and Pyroscope (or another backend).

**OpenTelemetry Collector**
- The Collector is a vendor-neutral single binary for receiving, processing and exporting telemetry; it is not a database and has no UI. Default OTLP exporters in each language assume a local collector, so a default collector receives telemetry with no app-side endpoint configuration — [Collector docs](https://opentelemetry.io/docs/collector/)
- The Collector project publishes CPU and memory benchmarks for 10k-per-second log, metric and trace loads — [Collector benchmarks](https://opentelemetry.io/docs/collector/benchmarks/)

**Current versions (GitHub latest release, December 13 2026)**
- otel-lgtm v0.43.0 (2026-12-11) — [release](https://github.com/grafana/docker-otel-lgtm/releases/tag/v0.43.0)
- Jaeger v2.23.0 (2026-11-05) — [release](https://github.com/jaegertracing/jaeger/releases/tag/v2.23.0)
- Pyroscope v2.5.1 (2026-12-03) — [release](https://github.com/grafana/pyroscope/releases/tag/v2.5.1)
- Uptrace v2.2.0 (2026-12-07) — [release](https://github.com/uptrace/uptrace/releases/tag/v2.2.0)
- OpenObserve v1.3.0-rc1 (2026-12-09); the last stable was v1.2.0 on 2026-11-24 per SelfHost Atlas, so pin a stable tag rather than the RC — [release](https://github.com/openobserve/openobserve/releases/tag/v1.3.0-rc1), [SelfHost Atlas](https://selfhostatlas.com/self-host/openobserve)
- SigNoz v0.154.0 (2026-12-10) — [release](https://github.com/SigNoz/signoz/releases/tag/v0.154.0)
- Prometheus v3.17.0, Grafana v13.4.0, Tempo v3.1.2, Loki v3.7.11, Collector v0.167.0, VictoriaMetrics v1.158.0, Zipkin 3.6.1, otel-desktop-viewer v0.9.1 — [Prometheus](https://github.com/prometheus/prometheus/releases/tag/v3.17.0), [Grafana](https://github.com/grafana/grafana/releases/tag/v13.4.0), [Tempo](https://github.com/grafana/tempo/releases/tag/v3.1.2), [Loki](https://github.com/grafana/loki/releases/tag/v3.7.11), [Collector](https://github.com/open-telemetry/opentelemetry-collector-releases/releases/tag/v0.167.0), [VictoriaMetrics](https://github.com/VictoriaMetrics/VictoriaMetrics/releases/tag/v1.158.0), [Zipkin](https://github.com/openzipkin/zipkin/releases/tag/3.6.1), [otel-desktop-viewer](https://github.com/CtrlSpice/otel-desktop-viewer/releases/tag/v0.9.1)

### Inferences

- "Runs on Apple Silicon" is safe for all of the above because the arm64 image variant exists; running natively avoids Rosetta emulation, which Docker's docs describe as an opt-in setting ([Docker Desktop settings](https://docs.docker.com/desktop/settings/mac)).
- RAM comparisons are only rough: vendors publish minimums, while blog figures come from different hosts, OSes and workloads (the SigNoz numbers disagree by more than 2x). Treat the official floors (SigNoz 4 GB, otel-lgtm ~2 GB on Apple Container, OpenObserve 512 MB) as the planning numbers and the observed figures as direction.
- The `grafana/otel-lgtm` container is the heaviest single-container option (~1 GB image, several processes) but is still far cheaper than SigNoz or Uptrace in operational complexity, and it is the only one that gives all four signals in one UI.
- Jaeger is the cheapest way to get a trace UI (57 MB image, in-memory store), but it drops everything on restart by default and covers traces only.
- Since this laptop has 18 GB of RAM and Docker Desktop would default to a ~9 GB VM cap, even the heaviest stack fits; the reason to prefer a lighter one is startup time, battery and disk, not capacity.

### Gaps

- No vendor publishes a measured RAM figure for Jaeger all-in-one, Zipkin, the standalone Collector or Pyroscope; I found none and did not invent one. Jaeger's in-memory store is unbounded by default, so its ceiling depends on trace volume.
- No official RAM number for `grafana/otel-lgtm`; the only official hint is the 2 GB Apple Container setting. I could not measure it here because this machine has Podman but no running Docker daemon.
- SigNoz and Uptrace's current support for the Profiles signal is unclear from the pages I read; do not assume profiles are covered there.
- Podman Compose on macOS was not tested. The arm64 image facts apply, but the `podman compose` provider and any compose-file compatibility issues remain unverified.

## What is the minimal stack that gives traces plus metrics plus logs plus profiles with one UI? Name exact images/versions and a skeleton compose file.

### Takeaway

Use `grafana/otel-lgtm:0.43.0`. It is one container, one UI (Grafana on 3000), and its built-in collector already routes all four signals, including OTLP profiles to Pyroscope on 4040. Nothing else is required.

### Cited Findings

- The image contains the Collector, Prometheus, Tempo, Loki, Pyroscope and Grafana, and is intended for development, demo and testing — [GitHub grafana/docker-otel-lgtm](https://github.com/grafana/docker-otel-lgtm), [Grafana docs](https://grafana.com/docs/opentelemetry/docker-lgtm)
- The collector pipeline includes a `profiles` pipeline: OTLP receiver → `otlp_grpc/profiles` exporter at `http://127.0.0.1:4040` (Pyroscope) — [otelcol-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/otelcol-config.yaml)
- OTLP receivers listen on 4317 (gRPC) and 4318 (HTTP), and the HTTP receiver allows CORS origins matching `http://*` — [otelcol-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/otelcol-config.yaml)
- Grafana is pre-provisioned with the Tempo, Prometheus, Loki and Pyroscope datasources; the login is admin/admin on http://localhost:3000 — [Grafana docs](https://grafana.com/docs/opentelemetry/docker-lgtm)
- Data lives under `/data`, so mounting a volume there persists it across restarts; without a volume it is lost when the container is removed — [Grafana docs](https://grafana.com/docs/opentelemetry/docker-lgtm)
- Startup is complete when the container logs "The OpenTelemetry collector and the Grafana LGTM stack are up and running." — [Grafana blog](https://grafana.com/blog/an-opentelemetry-backend-in-a-docker-image-introducing-grafana-otel-lgtm)
- The image is ~920 MB compressed and runs on arm64 — [Docker Hub](https://hub.docker.com/r/grafana/otel-lgtm)

Skeleton compose file (project root, e.g. `compose.observability.yaml`):

```yaml
name: capri-observability

services:
  otel-lgtm:
    image: grafana/otel-lgtm:0.43.0
    profiles: ["observability"]
    ports:
      - "127.0.0.1:3000:3000"   # Grafana UI (admin/admin)
      - "127.0.0.1:4317:4317"   # OTLP gRPC
      - "127.0.0.1:4318:4318"   # OTLP HTTP (traces, metrics, logs, profiles)
      - "127.0.0.1:4040:4040"   # Pyroscope push API (pyroscope-go / pyroscope-rs)
    volumes:
      - lgtm-data:/data
    # optional safety cap; the stack itself is much smaller than this
    mem_limit: 4g

volumes:
  lgtm-data:
```

Start and stop:

```sh
docker compose -f compose.observability.yaml --profile observability up -d
docker compose -f compose.observability.yaml --profile observability down
docker compose -f compose.observability.yaml --profile observability down -v   # wipe data
```

- Compose `profiles` means services with a profile start only when that profile is activated with `--profile` or `COMPOSE_PROFILES`, while unprofiled services always start — [Docker Compose profiles](https://docs.docker.com/compose/how-tos/profiles/)
- Pin the version: `0.43.0` is the latest release as of 2026-12-11 — [release](https://github.com/grafana/docker-otel-lgtm/releases/tag/v0.43.0)

### Inferences

- `mem_limit: 4g` is headroom, not a measured number: it is above the 2 GB hint for Apple Container and leaves room for ClickHouse-free but multiple-process operation. Drop it if the container is killed while ingesting a lot.
- Binding every port to `127.0.0.1` keeps the unauthenticated stack off the LAN; Grafana still uses admin/admin, so this matters.
- For a smaller alternative when profiles are not needed, Jaeger v2.23.0 alone gives traces and a UI in a 57 MB image; add `prom/prometheus:3.17.0` + `grafana/grafana:13.4.0` if metrics also need a UI. That is three services instead of one.
- If you want to assemble the full Grafana stack yourself instead of using the bundled image, the matching current pieces are `grafana/grafana:13.4.0`, `grafana/tempo:3.1.2`, `grafana/loki:3.7.11`, `prom/prometheus:3.17.0`, `grafana/pyroscope:2.5.1` and `otel/opentelemetry-collector-contrib:0.167.0`; that is significantly more config (each needs its own config file and datasource provisioning).

### Gaps

- Exact idle and peak RAM for this one container on macOS is unpublished and was not measured here.
- The image's Grafana/Pyroscope/Loki/Tempo versions inside 0.43.0 are not documented on the pages I read; only the bundle as a whole is versioned.
- Whether the Grafana UI has a Profiles Explore view enabled out of the box was not verified; Pyroscope is a provisioned datasource, so Explore should reach it, but this needs a live check.

## How should an app running outside the container (not in Docker) export to it: OTLP endpoints on localhost, resource attributes, service names?

### Takeaway

Point every process at `http://localhost:4318` (OTLP/HTTP, the spec default) or `http://localhost:4317` (gRPC), set `service.name` per process, and add `service.version`, `deployment.environment.name=development` and a unique `service.instance.id`. Because the app is on the host and the stack is in a VM, `localhost` works only because the ports are published; nothing else is needed on the app side.

### Cited Findings

- OTLP/HTTP default endpoint is `http://localhost:4318`; OTLP/gRPC default is `http://localhost:4317`; the default protocol is `http/protobuf` — [OTLP exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/exporter/)
- `OTEL_EXPORTER_OTLP_ENDPOINT` is the base URL; the SDK appends `/v1/traces`, `/v1/metrics` and `/v1/logs`. Per-signal variables such as `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` are used as-is — [OTLP exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/exporter/)
- 64 MiB is the default max request size and 10 s the default export timeout — [OTLP exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/exporter/)
- Go SDK resource detection parses `OTEL_SERVICE_NAME` and `OTEL_RESOURCE_ATTRIBUTES`; the official example sets `OTEL_RESOURCE_ATTRIBUTES="service.name=dice,service.version=0.1.0"` before `go run` — [OpenTelemetry Go getting started](https://opentelemetry.io/docs/languages/go/getting-started/)
- The Go example instruments an `net/http` server with `otelhttp.NewHandler` and uses the `otelslog` log bridge; the SDK setup wires a tracer, meter and logger provider with a batch processor — [OpenTelemetry Go getting started](https://opentelemetry.io/docs/languages/go/getting-started/)
- Browser instrumentation is explicitly experimental and mostly unspecified; the JS SDK uses a tracer provider, a context manager (`ZoneContextManager`) and a W3C trace-context propagator, with instrumentations registered separately — [OpenTelemetry JS browser](https://opentelemetry.io/docs/languages/js/getting-started/browser/)
- The Collector's default configuration receives OTLP, so an app pointing at the default localhost endpoint needs no collector-side changes — [Collector docs](https://opentelemetry.io/docs/collector/)
- For the bundled stack, the collector accepts OTLP on 4317/4318 and only allows CORS origins matching `http://*` on the HTTP receiver — [otelcol-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/otelcol-config.yaml)

Suggested service names for this app (from the local checkout's three runtimes):

| Process | `service.name` | Notes |
| --- | --- | --- |
| Go API/worker | `capri-backend` | `service.version` from `backend-go/pkg/version`; `service.instance.id` per process (api vs worker) |
| Tauri/Rust shell | `capri-desktop` | app version from `ui/src-tauri/tauri.conf.json` |
| React UI | `capri-ui` | browser spans; same trace context propagated to the Go API |

Minimal Go setup sketch (dev-gated):

```go
// Only initialize when OTEL_EXPORTER_OTLP_ENDPOINT is set, so normal runs pay nothing.
exp, err := otlptracehttp.New(ctx) // reads OTEL_EXPORTER_OTLP_ENDPOINT, defaults to localhost:4318
res, err := resource.New(ctx,
    resource.WithFromEnv(), // OTEL_SERVICE_NAME + OTEL_RESOURCE_ATTRIBUTES
    resource.WithAttributes(
        attribute.String("service.name", "capri-backend"),
        attribute.String("service.version", buildVersion),
        attribute.String("deployment.environment.name", "development"),
    ),
)
tp := trace.NewTracerProvider(trace.WithBatcher(exp), trace.WithResource(res))
otel.SetTracerProvider(tp)
```

Environment for a development shell:

```sh
export OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318
export OTEL_EXPORTER_OTLP_PROTOCOL=http/protobuf
export OTEL_SERVICE_NAME=capri-backend
export OTEL_RESOURCE_ATTRIBUTES=service.version=0.0.7,deployment.environment.name=development
```

React sketch (dev only):

```ts
import { WebTracerProvider } from "@opentelemetry/sdk-trace-web";
import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-http";
import { BatchSpanProcessor } from "@opentelemetry/sdk-trace-base";
import { registerInstrumentations } from "@opentelemetry/instrumentation";
import { FetchInstrumentation } from "@opentelemetry/instrumentation-fetch";

const provider = new WebTracerProvider({
  resource: { attributes: { "service.name": "capri-ui", "deployment.environment.name": "development" } },
  spanProcessors: [new BatchSpanProcessor(new OTLPTraceExporter({ url: "http://localhost:4318/v1/traces" }))],
});
provider.register();
registerInstrumentations({ instrumentations: [new FetchInstrumentation()] });
```

Rust/Tauri sketch: use the official OpenTelemetry Rust SDK (`opentelemetry`, `opentelemetry-otlp`) with `tracing-opentelemetry` as a `tracing` layer, set the same `OTEL_*` environment variables, and export from the Tauri process over OTLP/HTTP to 4318. The OTLP endpoint and resource conventions are the same as for Go ([OTLP exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/exporter/), [OpenTelemetry Rust](https://opentelemetry.io/docs/languages/rust/)).

### Inferences

- In Vite dev the UI origin is an `http://localhost:*` origin, so it matches the bundled stack's `http://*` CORS rule. A packaged Tauri app serves the UI from `tauri://localhost` (or `https://tauri.localhost` on Windows), which would not match `http://*`; for those builds either send UI telemetry through the Rust shell or add your own collector with an explicit CORS origin. This is inferred from the collector config and Tauri's custom-protocol scheme, not tested.
- Because the stack runs in a VM, `localhost:4318` only works when the compose file publishes the port on the host loopback; that is what the skeleton does.
- Give the Go API and the worker different `service.instance.id` values (or use `service.namespace=capri`) so their spans are distinguishable in Tempo.
- Set resource attributes in one place per process rather than scattering them through spans; `resource.WithFromEnv()` keeps the env-var path and the code path consistent.
- The 4318/HTTP path is the pragmatic default: it is the spec default, works from browsers, and avoids gRPC setup in the Rust and JS SDKs.

### Gaps

- Exact crate and npm package versions and APIs for Rust/React change quickly; the sketches above are unverified and should be checked against the current SDK docs before use.
- How Tauri's webview origin appears in dev versus packaged builds on macOS was not verified here.
- No source establishes whether the bundled Grafana stack has a Pyroscope Explore view enabled; profile export itself is confirmed by the collector pipeline.

## Profiles: Pyroscope or Grafana Alloy, and how do Go and Rust apps export to them?

### Takeaway

For this stack, Pyroscope. It is already inside `otel-lgtm`, accepts OTLP profiles on 4318 (forwarded to 4040) and has native Go and Rust clients. Alloy is the better choice only if you want pull-mode or eBPF profiling without changing app code, and it is not part of this image.

### Cited Findings

- `otel-lgtm` bundles Pyroscope and forwards the collector's `profiles` pipeline to it at 4040; Pyroscope's UI/API port is 4040 in the run script — [otelcol-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/otelcol-config.yaml), [run-lgtm.sh](https://github.com/grafana/docker-otel-lgtm/blob/main/run-lgtm.sh)
- Pyroscope 2.0 added native OTLP profile ingestion alongside its own push format — [Pyroscope 2.0 release](https://grafana.com/blog/pyroscope-2-0-release)
- Go push mode uses `github.com/grafana/pyroscope-go` and `runtime/pprof`, configured with `ApplicationName`, `ServerAddress` and a list of `ProfileTypes` (CPU, alloc objects/space, in-use objects/space, goroutines, mutex, block) — [Pyroscope Go push](https://grafana.com/docs/pyroscope/latest/configure-client/language-sdks/go_push)
- Rust uses the `pyroscope` crate with the `backend-pprof-rs` feature; the builder takes the server URL, application name, sample rate (default 100 Hz), backend and tags. Only CPU and in-use objects/space are listed for Rust in push mode — [Pyroscope Rust](https://grafana.com/docs/pyroscope/latest/configure-client/language-sdks/rust), [Profile types](https://grafana.com/docs/pyroscope/latest/configure-client/profile-types)
- Alloy can profile in pull mode for Go (pprof) and with eBPF for compiled languages including Rust; eBPF uses `.eh_frame` for unwinding, so frame pointers are not required. Alloy also supports Java in pull mode — [Profile types and instrumentation](https://grafana.com/docs/pyroscope/latest/configure-client/profile-types)
- The official Go API/SDK does not implement the Profiles signal; Go's `runtime/pprof` can collect samples but cannot convert them to OTLP profiles or create profile-to-trace links itself. In Collector contrib 0.158.0 the pprof receiver turns pprof labels into OTLP profile sample attributes, not Links — [Linking Go pprof to OTLP profiles](https://trknhr.dev/blog/go-pprof-otlp-profiles)

Minimal Go example (push to the bundled Pyroscope):

```go
import "github.com/grafana/pyroscope-go"

pyroscope.Start(pyroscope.Config{
    ApplicationName: "capri-backend",
    ServerAddress:   "http://localhost:4040",
    ProfileTypes: []pyroscope.ProfileType{
        pyroscope.ProfileCPU,
        pyroscope.ProfileInuseSpace,
    },
})
```

Minimal Rust example:

```toml
[dependencies]
pyroscope = { version = "2.0.0", features = ["backend-pprof-rs"] }
```

```rust
use pyroscope::pyroscope::PyroscopeAgentBuilder;
use pyroscope::backend::{pprof_backend, BackendConfig, PprofConfig};

let agent = PyroscopeAgentBuilder::new(
    "http://localhost:4040",
    "capri-desktop",
    100,
    "pyroscope-rs",
    env!("CARGO_PKG_VERSION"),
    pprof_backend(PprofConfig::default(), BackendConfig::default()),
).build()?;
```

### Inferences

- Pyroscope is the lower-friction choice here because the server is already running and both clients are push-based: a few lines in each process, no extra container.
- Alloy's eBPF profiler is attractive for the Rust shell because it needs no code changes, but it requires `--pid=host`/privileged access and a separate Alloy setup on macOS; the `otel-lgtm` OBI mode is documented as unsupported on Apple Container and needs Docker or Podman from the host's run script ([run-lgtm.sh](https://github.com/grafana/docker-otel-lgtm/blob/main/run-lgtm.sh)). On a laptop, the in-process clients are simpler.
- Use Pyroscope's push clients for now and revisit OTLP profiles when the Go SDK grows support; the bundled collector already accepts OTLP profiles if a future SDK exports them.
- Keep the sample types small (CPU plus in-use space) during normal development; heap and alloc profiles are cheap at 100 Hz but produce more data.

### Gaps

- Whether `pprof-rs` works reliably on macOS Apple Silicon inside a Tauri process (signal handling, symbolization) was not verified; no source addressed it.
- No published RAM figure for Pyroscope itself.
- The exact Pyroscope 2.x OTLP profiles endpoint path (`/v1/profiles` versus a collector-side receiver) was not verified; the bundled collector's profiles pipeline is the supported path in this stack.

## Alternatives that avoid Docker entirely: single-binary Prometheus/Jaeger/Tempo, otel-desktop-viewer, or just files on disk. When is each better?

### Takeaway

For a no-container setup, use `otel-desktop-viewer` (one binary, traces/metrics/logs, DuckDB) for day-to-day debugging and `go tool pprof` / `samply` for profiles. Use separate single binaries only when you need a specific backend's query features. Files on disk are best for CI artifacts and sharing a single trace.

### Cited Findings

- `otel-desktop-viewer` is a single binary packaging an OpenTelemetry Collector, DuckDB, a desktop interface and a CLI; it receives OTLP on 4317/4318, serves the UI on 8000, and supports macOS Apple Silicon with a `.dmg` installer or a Homebrew cask. By default it writes nothing to disk; `--db` selects a DuckDB file. It covers traces, metrics and logs, not profiles — [GitHub otel-desktop-viewer](https://github.com/CtrlSpice/otel-desktop-viewer), [command-line options](https://github.com/CtrlSpice/otel-desktop-viewer/blob/main/docs/command-line-options.md)
- A v0.5.0 deployment measured 263 MB image / ~105 MB resident; `otel-tui` (a terminal UI, in-memory) measured 144 MB image / ~30 MB resident. Both are Apache-2.0 and stock OTLP receivers with no login or auth — [hermes-otel viewers](https://briancaffey.github.io/hermes-otel/backends/viewers)
- Jaeger v2 all-in-one is a single binary with an in-memory or Badger store, and can be installed as a binary archive rather than a container — [Jaeger getting started](https://www.jaegertracing.io/docs/latest/getting-started), [Jaeger architecture](https://www.jaegertracing.io/docs/2.23/architecture)
- Prometheus, Tempo, Loki, Pyroscope and Grafana are each distributed as single binaries as well as containers; Tempo's monolithic mode runs all components with `-target=all` and local filesystem storage — [Prometheus storage](https://prometheus.io/docs/prometheus/latest/storage/), [Tempo deployment](https://grafana.com/docs/tempo/next/set-up-for-tracing/setup-tempo/deploy/locally/linux)
- Zipkin can be installed with Homebrew and run as a jar (`brew install zipkin`) — [Zipkin quickstart](https://zipkin.io/pages/quickstart)
- VictoriaMetrics is a self-contained binary that needs no installation beyond extracting the archive, and serves its own UI at `/vmui` — [VictoriaMetrics quick start](https://docs.victoriametrics.com/victoriametrics/quick-start)
- Go's `runtime/pprof` and `net/http/pprof` produce CPU profiles usable by `go tool pprof` and also as PGO input for the compiler, which reports 2–14% improvement on representative benchmarks since Go 1.22 — [Go PGO](https://go.dev/doc/pgo)
- `otel-desktop-viewer` can import OTLP JSON files by drag and drop, so a captured session can be shared or re-opened later — [CtrlSpice blog](https://ctrlspice.codes/viewer-ui-improvements/)

### Inferences

- Decision guide:
  - Quick "what just happened?" debugging with no containers: `otel-desktop-viewer` (or `otel-tui` for a terminal). Best signal-to-effort ratio; no persistence unless `--db` is passed.
  - Need to keep history and run queries across days: single-binary Jaeger with Badger (traces) or Prometheus + Grafana (metrics), with launchd or a `make` target starting them.
  - Profiles only: `go tool pprof` on the backend's `/debug/pprof` endpoints, and `samply`/Instruments for Rust; no server needed.
  - CI or bug reports: write OTLP JSON or pprof files to a temp directory and attach them; a file is portable and costs no RAM.
  - Need all signals in one UI without Docker: you effectively need to run Grafana + Tempo + Loki + Prometheus + Pyroscope as five native processes; that is more setup than one container, so it is only worth it if containers are forbidden.
- For this project, files on disk plus `otel-desktop-viewer` covers the common case; the container stack is for when you want dashboards and cross-signal correlation.

### Gaps

- No measured RAM for native single-binary Grafana/Tempo/Loki/Pyroscope on macOS.
- Homebrew formula availability for every component (Grafana, Tempo, Loki, Pyroscope) was not verified; only Zipkin's `brew install zipkin` is documented on the pages I read.
- `samply` and macOS Instruments for Rust were not researched; they are named as conventional options, not sourced recommendations.

## Retention/storage cost of keeping the stack running all day on a laptop

### Takeaway

With defaults, the bundled stack keeps metrics for 15 days, traces for 14 days, profiles for 31 days, and logs forever. Disk is not the problem for a dev app; idle RAM is. Running it all day costs roughly the container's resident memory (order of 1–2 GB for otel-lgtm, more for SigNoz/Uptrace) plus whatever telemetry accumulates until you `down -v`.

### Cited Findings

- Prometheus retains samples for 15 days by default when neither time nor size retention is set; size retention defaults to disabled (`0`) — [Prometheus storage](https://prometheus.io/docs/prometheus/latest/storage/)
- Tempo's `block_retention` defaults to 336h (14 days) — [Tempo configuration](https://grafana.com/docs/tempo/latest/configuration/)
- Loki's compactor retention is disabled by default, so logs sent to Loki live forever; the `otel-lgtm` Loki config sets no `retention_period` and no `retention_enabled` — [Loki retention](https://grafana.com/docs/loki/latest/operations/storage/retention/), [loki-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/loki-config.yaml)
- Pyroscope's `retention_period` limit defaults to 31d (0 means never delete) — [Pyroscope configuration parameters](https://grafana.com/docs/pyroscope/latest/configure-server/reference-configuration-parameters)
- The `otel-lgtm` Prometheus config does not override retention, and the Tempo config does not override `block_retention`; only the Pyroscope and Loki configs also leave retention at their defaults — [prometheus.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/prometheus.yaml), [tempo-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/tempo-config.yaml), [pyroscope-config.yaml](https://github.com/grafana/docker-otel-lgtm/blob/main/docker/pyroscope-config.yaml)
- Docker Desktop's Resource Saver stops the Linux VM after 5 minutes with no containers running, but a container left up all day keeps the VM running — [Docker Desktop Resource Saver](https://docs.docker.com/desktop/use-desktop/resource-saver/)
- Docker Desktop's memory limit defaults to 50% of host RAM and is a cap, not an allocation; `docker stats` shows what the containers actually hold — [Docker Desktop settings](https://docs.docker.com/desktop/settings/mac)

### Inferences

- Disk growth can be estimated as `ingest bytes per day × retention days` (compression reduces it, often by several times for traces and much more for Parquet-backed logs). For illustration only: 1,000 spans/min at 1 KB each is ~1.4 GB/day before compression; a low-volume desktop app emitting a few spans per request is far below that, so expect tens to hundreds of MB per day. These are arithmetic examples, not measurements.
- The real all-day cost is RAM because the VM holds memory it has touched; stopping the stack with `docker compose down` (not just `stop`) lets Resource Saver release it.
- Set short retention for dev: Prometheus `--storage.tsdb.retention.time=24h`, Tempo `block_retention: 24h`, Loki `retention_period: 24h` with retention enabled, Pyroscope `retention_period: 24h`. That bounds disk without changing the workflow.
- Logs are the sleeper cost: Loki keeps them forever by default, so a chatty backend log stream grows without limit until you wipe the volume. Either enable Loki retention or only ship logs while debugging.
- The bundled stack's defaults are fine for a laptop as long as you `down -v` periodically; a multi-GB data volume after weeks of all-day running would be normal, not a bug.

### Gaps

- No measured disk-growth rate for this app's telemetry; the figures above are formulas/examples.
- No published measurement of actual resident RAM for `grafana/otel-lgtm` on macOS.

## How to make the stack start only for development (scripts, profiles in compose, a Makefile target)

### Takeaway

Put the stack in its own compose file behind a Compose profile, bind it to loopback, and drive it from two Makefile targets (`obs-up`, `obs-down`) plus `obs-reset` for wiping data. Gate the app's instrumentation on `OTEL_EXPORTER_OTLP_ENDPOINT` being set, so normal runs never export or connect.

### Cited Findings

- Compose profiles let a service be assigned to one or more profiles; it starts only when the profile is active (`--profile` or `COMPOSE_PROFILES`), while unprofiled services always start — [Docker Compose profiles](https://docs.docker.com/compose/how-tos/profiles/)
- Multiple profiles can be enabled with repeated `--profile` flags or a comma-separated `COMPOSE_PROFILES` value; `--profile "*"` enables all — [Docker Compose profiles](https://docs.docker.com/compose/how-tos/profiles/)
- Explicitly targeting a profiled service (e.g. `docker compose run db-migrations`) starts it without activating the profile, and its unprofiled dependencies come with it — [Docker Compose profiles](https://docs.docker.com/compose/how-tos/profiles/)
- The bundled stack publishes OTLP on 4317/4318 and Grafana on 3000; data is under `/data` and persists only if a volume is mounted there — [Grafana docs](https://grafana.com/docs/opentelemetry/docker-lgtm)

Suggested Makefile targets:

```make
COMPOSE_OBS := docker compose -f compose.observability.yaml --profile observability

obs-up:           ## start Grafana LGTM (traces, metrics, logs, profiles)
	$(COMPOSE_OBS) up -d
	@echo "Grafana: http://localhost:3000 (admin/admin)  OTLP: http://localhost:4318"

obs-down:         ## stop it, keep data
	$(COMPOSE_OBS) down

obs-reset:        ## stop it and delete all collected telemetry
	$(COMPOSE_OBS) down -v

obs-logs:
	$(COMPOSE_OBS) logs -f otel-lgtm
```

Optional wrapper script (`scripts/observability.sh`) for people who do not use `make`:

```sh
#!/usr/bin/env sh
set -eu
COMPOSE="docker compose -f compose.observability.yaml --profile observability"
case "${1:-up}" in
  up)    $COMPOSE up -d ;;
  down)  $COMPOSE down ;;
  reset) $COMPOSE down -v ;;
  logs)  $COMPOSE logs -f otel-lgtm ;;
  *)     echo "usage: $0 [up|down|reset|logs]" >&2; exit 2 ;;
esac
```

Application-side gate (Go):

```go
if os.Getenv("OTEL_EXPORTER_OTLP_ENDPOINT") == "" {
    return nil // observability off: no exporters, no background goroutines
}
```

- `OTEL_EXPORTER_OTLP_ENDPOINT` is the standard base URL variable, so using it as the on/off switch keeps the app aligned with the spec rather than inventing a flag — [OTLP exporter spec](https://opentelemetry.io/docs/specs/otel/protocol/exporter/)

### Inferences

- A separate compose file is better than a profile in a main compose file here because the project has no compose file at all today; one file with one service keeps the blast radius small and makes `down -v` unambiguous.
- Binding to `127.0.0.1` in the compose file is what makes "local only" true; a profile alone only controls startup.
- Use `down -v` (not `stop`) when done, otherwise the Docker/Podman VM keeps the data and memory and Resource Saver cannot reclaim the VM.
- For the app, "instrumentation off unless the endpoint is set" is more reliable than a build tag: the same binary works in dev and normal use, and there is nothing to rebuild.
- If the UI sends spans from the browser, the dev server origin must be allowed by the collector's CORS rule; in this stack `http://*` covers Vite dev but not the packaged `tauri://` origin (see the export question).

### Gaps

- Podman-specific compose invocation was not tested; `podman compose` may delegate to `docker-compose` or `podman-compose`, and profile support depends on the provider. The compose file itself uses standard Compose fields.
- No source establishes whether this project wants the stack in a shared compose file or a dev-only one; the recommendation is based on the current repo having no compose setup.
