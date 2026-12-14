# ADR 0002: LLM provider types

- Status: Accepted
- Date: 2026-12-14
- Amends: [ADR 0001](0001-llm-gateway.md)

## Context

ADR 0001 sends every provider the same request: its OpenAI-compatible body and `Authorization: Bearer <key>`. The one exception was a check on the URL: a provider whose URL contained `opencode` got `x-opencode-session`.

Providers differ in more than that. Anthropic's [OpenAI SDK compatibility layer](https://platform.claude.com/docs/en/api/openai-sdk) takes its key in `x-api-key` with an `anthropic-version` header, and its [model list](https://platform.claude.com/docs/en/api/models-list) returns 20 models a page and gives the context window as `max_input_tokens`. [OpenCode Go](https://opencode.ai/docs/go) wants a stable `x-opencode-session` per conversation and a user agent that names the client. Telling providers apart by URL doesn't scale and breaks behind a proxy or a custom domain.

## Decision

Each provider has a **type**, chosen when it's added. The gateway picks the headers and the model-list behavior from the type. Bodies still pass through unchanged, since every type is reached through its OpenAI-compatible API.

| Type | Label in Settings | Suggested name and API URL | Request headers | Model list |
| --- | --- | --- | --- | --- |
| `opencode-go` | OpenCode Go | `opencode-go`, `https://opencode.ai/inference/go/v1` | `Authorization: Bearer <key>`, `User-Agent: capri`, `x-opencode-session: <chat or run id>` | `/models` |
| `anthropic` | Anthropic | `anthropic`, `https://api.anthropic.com/v1` | `x-api-key: <key>`, `anthropic-version: 2023-06-01`. No `Authorization` | `/models?limit=1000`. Window from `max_input_tokens` |
| `openai` | OpenAI-compatible endpoint | no name, `https://api.openai.com/v1` | `Authorization: Bearer <key>` | `/models`, plus the context-window probes for local servers (vLLM, Ollama, LM Studio, llama.cpp) |

- The type can be changed when editing a provider. The saved key is kept, since it still goes to the same server, in the new type's header. Changing the URL still needs the key again. Models are named after the provider, not its type, so chats and tasks keep working. The gateway reads providers from the database on every request, so the next request uses the new type.
- In the form, choosing a type fills in its suggested label (the provider's `name`) and URL. A value the user typed is kept.
- `POST /config/providers` takes `type`, and treats a missing one as `openai`. `PUT /config/providers/{name}` takes an optional `type`, and keeps the saved one when it's missing. `GET /config` returns each provider's type.
- A provider saved before types existed reads as `opencode-go` if its URL contains `opencode`, and as `openai` otherwise. That keeps what the gateway did for it.

## Architecture

| Piece | Location | Behavior |
| --- | --- | --- |
| Types and validation | [settings/providers.go](../../backend-go/pkg/settings/providers.go) | `ProviderOpenAI`, `ProviderAnthropic`, `ProviderOpenCodeGo`. `AddProvider` rejects an unknown type. |
| Flavors | [llm_gateway/flavors.go](../../backend-go/pkg/llm_gateway/flavors.go) | One `flavor` per type: `authorize` (key and fixed headers), `session` (passes on `X-Capri-Session`, or drops it), `modelsQuery` and `probeWindows`. An unknown type falls back to `openai`. |
| Proxy | [llm_gateway/proxy.go](../../backend-go/pkg/llm_gateway/proxy.go) | Removes `X-Capri-Session`, then applies the provider's flavor. |
| Model list | [llm_gateway/models.go](../../backend-go/pkg/llm_gateway/models.go) | Uses the flavor's headers and query. The window comes from the entry's `max_model_len`, `context_length` or `max_input_tokens`, then the probes. |
| Form | [ProvidersSettings.tsx](../../ui/src/components/settings/ProvidersSettings.tsx), [providerTypes.ts](../../ui/src/lib/providerTypes.ts) | A **Provider** dropdown, then **Label**, **API URL** and **API key**. Providers are listed by label. Each row shows its type. Model pickers show a model's upstream id under its provider's label, never the `provider/model` id. |

Adding a type means adding a constant to `providerTypes`, a `flavor`, and an option to `PROVIDER_TYPES`.

## Consequences

- Anthropic works with the key a user copies from the Claude Console, with no proxy in between.
- OpenCode Go gets the session id it uses for routing and prompt caching, whatever its URL.
- The type is a fixed choice made in Settings, not inferred, so a self-hosted proxy for Anthropic can be typed `anthropic`.
- Anthropic's compatibility layer is [not meant for production use](https://platform.claude.com/docs/en/api/openai-sdk) and lacks some features of the native API, such as prompt caching. Supporting the native Messages API would mean translating request and response bodies in the gateway, which this decision leaves out.
- `anthropic-version` is fixed at `2023-06-01`. A newer version changes request validation (for example, `temperature` is rejected from `2026-10-21`), so moving it is a separate change.

## Alternatives considered

- **Keep inferring from the URL.** Rejected: it fails for proxies and custom domains, and every new provider adds another string match.
- **Custom headers per provider in Settings.** Rejected: it pushes header names and versions onto the user, and some providers need more than headers, such as Anthropic's model-list paging.
- **Translate to Anthropic's native Messages API.** Deferred: it needs a body and stream translator in the gateway. The compatibility layer covers chat completions with tools and streaming, which is what the agents use.
