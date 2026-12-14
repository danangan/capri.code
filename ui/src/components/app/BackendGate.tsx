import { LoaderCircle } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'
import { checkHealth } from '@/api'

const RETRY_MS = 500
const SLOW_MS = 60_000
// After this, the LLM gate says the providers can't be reached
const GATEWAY_WAIT_MS = 15_000

/** Waits for the API, which takes a while to load, and the LLM gateway, which can start
 *  after it. */
export function BackendGate({ children }: { children: ReactNode }) {
  const [ready, setReady] = useState(false)
  const [slow, setSlow] = useState(false)

  useEffect(() => {
    const startedAt = Date.now()
    let apiAnsweredAt: number | null = null
    let timer: ReturnType<typeof setTimeout>
    let cancelled = false

    async function check() {
      const health = await checkHealth().catch(() => null)
      if (cancelled) return
      if (health) {
        apiAnsweredAt ??= Date.now()
        if (health.llm_gateway !== false || Date.now() - apiAnsweredAt > GATEWAY_WAIT_MS) {
          setReady(true)
          return
        }
      }
      setSlow(Date.now() - startedAt > SLOW_MS)
      timer = setTimeout(check, RETRY_MS)
    }

    check()
    return () => {
      cancelled = true
      clearTimeout(timer)
    }
  }, [])

  if (ready) return children

  return (
    <div className="text-muted-foreground grid h-screen place-content-center justify-items-center gap-3 p-6 text-center text-sm">
      <p role="status" className="flex items-center gap-2">
        <LoaderCircle className="size-4 animate-spin motion-reduce:animate-none" aria-hidden />
        Starting up...
      </p>
      {slow && <p>This is taking longer than usual. Check migrate.log and api.log for errors (see the README).</p>}
    </div>
  )
}
