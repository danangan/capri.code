export interface StubResponse {
  status: number
  body: string
}

/** The parts of a Playwright BrowserContext the bridge uses, from any copy of Playwright. */
interface Context {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  exposeFunction(name: string, callback: (...args: any[]) => unknown): Promise<unknown>
  addInitScript(script: { path: string }): Promise<unknown>
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  route(url: (url: URL) => boolean, handler: (route: any) => unknown): Promise<unknown>
}

export const STUB_FAILURE: StubResponse

export function connect(
  context: Context,
  options: { uiUrl: string; apiUrl: string; token: () => string; log: (entry: Record<string, unknown>) => void },
): Promise<{ stub(method: string, path: string, delayMs: number, response: StubResponse | null): unknown[] }>
