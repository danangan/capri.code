import { invoke } from '@tauri-apps/api/core'
import { fetch } from '@tauri-apps/plugin-http'

// The app chooses them each time it starts. Cache successful lookups, but drop
// a rejected promise so a transient invoke failure can be retried.
let apiUrl: Promise<string> | null = null
let token: Promise<string> | null = null

const getApiUrl = () =>
  (apiUrl ??= invoke<string>('api_url').catch((err) => {
    apiUrl = null
    throw err
  }))

const getToken = () =>
  (token ??= invoke<string>('api_token').catch((err) => {
    token = null
    throw err
  }))

async function send(path: string, init?: RequestInit): Promise<Response> {
  const url = await getApiUrl()
  const authToken = await getToken()
  const res = await fetch(`${url}${path}`, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      Authorization: `Bearer ${authToken}`,
      ...init?.headers,
    },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = Array.isArray(body?.detail)
      ? body.detail.map((d: { msg: string }) => d.msg).join(', ')
      : body?.detail
    throw new Error(detail ?? `${res.status} ${res.statusText}`)
  }
  return res
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await send(path, init)
  if (res.status === 204) return undefined as T
  // A 201 can have no body, as adding a provider answers. WebKit's json() throws on an
  // empty one.
  const body = await res.text()
  return (body ? JSON.parse(body) : undefined) as T
}

/** POSTs the body, and yields the server-sent events' JSON data until `[DONE]`. Aborting
 *  `signal` closes the stream, which stops the reply on the server. */
export async function* streamEvents<T>(
  path: string,
  body: unknown,
  signal?: AbortSignal,
): AsyncGenerator<T> {
  const res = await send(path, { method: 'POST', body: JSON.stringify(body), signal })
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (done) return
    buffer += value
    const events = buffer.split('\n\n')
    buffer = events.pop()!
    for (const event of events) {
      const data = event
        .split('\n')
        .filter((line) => line.startsWith('data: '))
        .map((line) => line.slice('data: '.length))
        .join('\n')
      if (data === '[DONE]') return
      if (data) yield JSON.parse(data) as T
    }
  }
}

/** Doesn't send the token. The version is null if the backend isn't packaged. */
export async function checkHealth(): Promise<{ version: string | null; llm_gateway?: boolean }> {
  const res = await fetch(`${await getApiUrl()}/healthz`)
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`)
  return res.json()
}
