import { execFile, execFileSync } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import path from 'node:path'
import { promisify } from 'node:util'
import type { Browser, BrowserContext, Page } from '@playwright/test'
import { connect, STUB_FAILURE } from '../../../.claude/skills/verify-capri/scripts/bridge.mjs'

const REPO = path.resolve(import.meta.dirname, '../../..')
const VERIFY = path.join(REPO, '.claude/skills/verify-capri/scripts/verify.mjs')
const run = promisify(execFile)

interface State {
  uiUrl: string
  apiUrl: string
  llmUrl: string
  paths: { db: string; dbQuery: string; logs: string; token: string }
}

/** Rows as objects, typed loosely since each test knows its query's columns. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Row = Record<string, any>

/**
 * One isolated app: the verify-capri harness's API, LLM gateway, worker, database and stub LLM provider, and
 * a page that talks to them through the stand-in for the Tauri shell.
 */
export class App {
  private constructor(
    readonly name: string,
    /** Every API request the page made, as `GET /tasks?…`. */
    readonly requests: string[],
    /** Each theme the page gave the window, which only the native title bar shows. */
    readonly windowThemes: (string | null)[],
    private readonly state: State,
    readonly context: BrowserContext,
    readonly page: Page,
    private readonly bridge: Awaited<ReturnType<typeof connect>>,
  ) {}

  static async start(browser: Browser, name: string) {
    // A run left over from an interrupted test would block this one
    await verify(name, 'down')
    const state: State = JSON.parse(await verify(name, 'up', '--no-page'))
    const context = await browser.newContext()
    const requests: string[] = []
    const windowThemes: (string | null)[] = []
    const bridge = await connect(context, {
      uiUrl: state.uiUrl,
      apiUrl: state.apiUrl,
      token: () => readFileSync(state.paths.token, 'utf8').trim(),
      log: (entry) => {
        if (typeof entry.request === 'string') requests.push(entry.request)
        if ('windowTheme' in entry) windowThemes.push(entry.windowTheme as string | null)
      },
    })
    const page = await context.newPage()
    const app = new App(name, requests, windowThemes, state, context, page, bridge)
    await page.goto(state.uiUrl)
    await page.getByRole('navigation', { name: 'Main' }).waitFor({ timeout: 90_000 })
    return app
  }

  async stop() {
    await this.context.close()
    return verify(this.name, 'down')
  }

  get llmUrl() {
    return this.state.llmUrl
  }

  /** Calls the API with this run's token; the body is parsed when it's JSON. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  async api(method: string, apiPath: string, body?: unknown): Promise<{ status: number; body: any }> {
    const res = await fetch(`${this.state.apiUrl}${apiPath}`, {
      method,
      headers: {
        Authorization: `Bearer ${readFileSync(this.state.paths.token, 'utf8').trim()}`,
        'Content-Type': 'application/json',
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
    const text = await res.text()
    try {
      return { status: res.status, body: JSON.parse(text) }
    } catch {
      return { status: res.status, body: text }
    }
  }

  /** Queries the run's database, read-only. */
  db<T extends Row = Row>(sql: string): T[] {
    const out = execFileSync(this.state.paths.dbQuery, [this.state.paths.db, sql], { encoding: 'utf8' })
    return JSON.parse(out || '[]')
  }

  /** The stub LLM provider's requests, oldest first. */
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  llmRequests(): any[] {
    const file = path.join(this.state.paths.logs, 'llm.log')
    if (!existsSync(file)) return []
    return readFileSync(file, 'utf8').trim().split('\n').filter(Boolean).map((line) => JSON.parse(line))
  }

  /** Stops the API or worker with SIGTERM, migrates, and starts it again, as an app update does. */
  restart(role: 'api' | 'worker', pauseSeconds = 0) {
    return verify(this.name, 'restart', role, String(pauseSeconds))
  }

  /** The page's next request to this path fails, after `seconds`, without being sent. */
  fail(method: string, apiPath: string, seconds = 0) {
    this.bridge.stub(method, apiPath, seconds * 1000, STUB_FAILURE)
  }

  /** The page's next request to this path is sent after `seconds`. */
  delay(method: string, apiPath: string, seconds: number) {
    this.bridge.stub(method, apiPath, seconds * 1000, null)
  }

  /** The page's next request to this path gets this JSON, without being sent. */
  respond(method: string, apiPath: string, json: unknown) {
    this.bridge.stub(method, apiPath, 0, { status: 200, body: JSON.stringify(json) })
  }
}

async function verify(name: string, ...args: string[]) {
  const { stdout } = await run(process.execPath, [VERIFY, '--run', name, ...args], { maxBuffer: 16 * 1024 * 1024 })
  return stdout.trim()
}
