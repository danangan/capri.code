// Stands in for the Tauri shell in a Playwright browser context: the page's API requests go
// through here, as they go through Rust in the app. Shared by the supervisor and ui/e2e.
import path from 'node:path'
import { SKILL } from './common.mjs'

export const STUB_FAILURE = { status: 500, body: JSON.stringify({ detail: 'Stub API failure' }) }

/**
 * Connects the context to this run's API. `log` gets each request and window theme.
 * Returns `stub`, which makes the page's next request to a path wait `delayMs`, then get
 * `response` instead of being sent (or be sent, if it's null). Each stub is used once, in order.
 */
export async function connect(context, { uiUrl, apiUrl, token, log }) {
  const stubs = []
  async function intercept(method, { pathname, search }) {
    const matches = (x) => (x.path.includes('?') ? `${pathname}${search}`.startsWith(x.path) : pathname === x.path)
    const i = stubs.findIndex((x) => x.method === method && matches(x))
    if (i === -1) return null
    const [{ delayMs, response }] = stubs.splice(i, 1)
    await new Promise((resolve) => setTimeout(resolve, delayMs))
    return response
  }

  // Narrower than ui/src-tauri/capabilities/default.json: only this run's API
  const bodies = new Map()
  let nextBodyId = 1
  await context.exposeFunction('__verifyFetch', async ({ method, url, headers, body }) => {
    if (!url.startsWith(`${apiUrl}/`)) throw new Error(`URL isn't allowed: ${url}`)
    const stub = await intercept(method, new URL(url))
    if (stub) {
      log({ request: `${method} ${url.slice(apiUrl.length)}`, status: stub.status, stub: true })
      return { ...stub, statusText: 'Stub', url, headers: [['content-type', 'application/json']] }
    }
    const res = await fetch(url, {
      method,
      headers: headers.filter(([name]) => name.toLowerCase() !== 'content-length'),
      body: ['GET', 'HEAD'].includes(method) ? undefined : body,
    })
    log({ request: `${method} ${url.slice(apiUrl.length)}`, status: res.status })
    // Streamed, as the Tauri HTTP plugin does, so live chat replies show as they arrive
    const bodyId = nextBodyId++
    if (res.body) bodies.set(bodyId, res.body.getReader())
    return { status: res.status, statusText: res.statusText, url, headers: [...res.headers], bodyId }
  })
  // The next part of a body as bytes, or null once it has ended
  await context.exposeFunction('__verifyFetchRead', async (bodyId) => {
    const reader = bodies.get(bodyId)
    const { done, value } = reader ? await reader.read() : { done: true }
    if (!done) return [...value]
    bodies.delete(bodyId)
    return null
  })
  await context.exposeFunction('__verifyFetchCancel', async (bodyId) => {
    const reader = bodies.get(bodyId)
    bodies.delete(bodyId)
    await reader?.cancel()
  })
  await context.exposeFunction('__verifyToken', token)
  await context.exposeFunction('__verifyApiUrl', () => apiUrl)
  // Only recorded, since there's no title bar
  await context.exposeFunction('__verifyWindowTheme', (value) => log({ windowTheme: value ?? null }))
  await context.addInitScript({ path: path.join(SKILL, 'scripts/tauri-shim.js') })
  // Keeps the page on this computer
  await context.route(
    (url) => url.protocol.startsWith('http') && url.origin !== new URL(uiUrl).origin,
    (route) => route.abort(),
  )

  return {
    stub(method, pathname, delayMs, response) {
      if (!/^[A-Z]+$/.test(method ?? '') || !pathname?.startsWith('/')) {
        throw new Error('Use a method and a path, such as GET /skills')
      }
      stubs.push({ method, path: pathname, delayMs, response })
      return stubs
    },
  }
}
