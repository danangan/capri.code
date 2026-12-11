/** What a `capri://` link points at, before it's turned into a page. */
export type DeepLink =
  | { kind: 'task'; id: string }
  | { kind: 'run'; id: string }

const segments = (pathname: string) =>
  pathname
    .split('/')
    .filter(Boolean)
    .map(decodeURIComponent)

/**
 * The task or run a `capri://` link points at, at `capri://task/{id}` or
 * `capri://run/{id}`, or null for a link the app has no page for. The kind is the host of
 * the link, or the first part of its path when it has none (`capri:///task/{id}`).
 */
export function parseDeepLink(url: string): DeepLink | null {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return null
  }
  if (parsed.protocol !== 'capri:') return null
  const parts = parsed.hostname
    ? [parsed.hostname, ...segments(parsed.pathname)]
    : segments(parsed.pathname)
  if (parts.length !== 2) return null
  const [kind, id] = parts
  if (kind === 'task' || kind === 'tasks') return { kind: 'task', id }
  if (kind === 'run' || kind === 'runs') return { kind: 'run', id }
  return null
}
