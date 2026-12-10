// Owns everything one run starts. `verify up` starts it, so don't run it directly.
import { spawn, spawnSync } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { appendFileSync, existsSync, mkdirSync, openSync, readFileSync, writeFileSync } from 'node:fs'
import http from 'node:http'
import { createRequire } from 'node:module'
import net from 'node:net'
import path from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { pathToFileURL } from 'node:url'
import { chromium } from 'playwright-core'
import { fingerprint, REPO, runPaths, SKILL } from './common.mjs'
import { startFakeLLM } from './fake-llm.mjs'

const [run, artifacts] = process.argv.slice(2)
const paths = runPaths(run)
const UI = path.join(REPO, 'ui')
const READY_MS = 90_000
const STOP_MS = 10_000

const children = {}
const cleanups = []
let stopping = false

const logTo = (name) => (entry) =>
  appendFileSync(
    path.join(paths.logs, `${name}.log`),
    `${JSON.stringify({ at: new Date().toISOString(), ...entry })}\n`,
  )

async function stop(code) {
  if (stopping) return
  stopping = true
  // The API stops gracefully on SIGTERM, and the worker kills itself
  for (const child of Object.values(children)) child.kill('SIGTERM')
  const running = () => Object.values(children).filter((c) => c.exitCode === null && c.signalCode === null)
  const deadline = Date.now() + STOP_MS
  while (running().length && Date.now() < deadline) await sleep(100)
  for (const child of running()) child.kill('SIGKILL')
  while (running().length) await sleep(100)
  for (const cleanup of cleanups.reverse()) await cleanup().catch((e) => console.error(e))
  process.exit(code)
}

function handleSignals() {
  for (const signal of ['SIGINT', 'SIGTERM', 'SIGHUP']) {
    process.removeAllListeners(signal)
    process.on(signal, () => stop(0))
  }
}

function freePort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer()
    server.on('error', reject)
    server.listen(0, '127.0.0.1', () => {
      const { port } = server.address()
      server.close(() => resolve(port))
    })
  })
}

function backendEnv(port) {
  // Not process.env, which can have real keys
  return {
    PATH: process.env.PATH,
    USER: process.env.USER,
    LANG: process.env.LANG ?? 'en_US.UTF-8',
    HOME: paths.home,
    TMPDIR: path.join(paths.dir, 'tmp'),
    LIMA_HOME: path.join(paths.home, '.lima'),
    CAPRI_GO_DATABASE_PATH: paths.db,
    CAPRI_ENV_FILE: path.join(paths.dir, 'empty.env'),
    HOST: '127.0.0.1',
    PORT: String(port),
    DEBUG: 'false',
    GH_AUTHOR_NAME: 'verify',
    GH_AUTHOR_EMAIL: 'verify@example.invalid',
    // Nothing listens there, so clients that use a proxy can't reach the internet
    HTTP_PROXY: 'http://127.0.0.1:9',
    HTTPS_PROXY: 'http://127.0.0.1:9',
    NO_PROXY: '127.0.0.1,localhost',
  }
}

// As the app does before it starts the API and worker
function migrate(env) {
  const log = openSync(path.join(paths.logs, 'migrate.log'), 'a')
  const result = spawnSync(paths.goBin, ['db', 'migrate'], { cwd: paths.dir, env, stdio: ['ignore', log, log] })
  if (result.status !== 0) throw new Error('migrate failed, see migrate.log')
}

function startBackend(role, env) {
  const log = openSync(path.join(paths.logs, `${role}.log`), 'a')
  const child = spawn(paths.goBin, [role, 'start'], {
    cwd: paths.dir,
    env,
    stdio: ['ignore', log, log],
    // Its own process group, as launchd gives the worker, which kills its group on SIGTERM
    detached: true,
  })
  child.on('error', (e) => console.error(`Could not start ${role}:`, e))
  children[role] = child
}

const workerReadyCount = () =>
  readFileSync(path.join(paths.logs, 'worker.log'), 'utf8').split('Worker ready').length - 1

// As the app does when the backend's version changes: SIGTERM, migrate, then start it
async function restart(role, env, apiUrl, pauseSeconds = 0) {
  const child = children[role]
  if (!['api', 'worker'].includes(role) || !child) throw new Error('Choose api or worker')
  const exited = () => child.exitCode !== null || child.signalCode !== null
  child.kill('SIGTERM')
  const deadline = Date.now() + STOP_MS
  while (!exited() && Date.now() < deadline) await sleep(100)
  if (!exited()) process.kill(-child.pid, 'SIGKILL')
  while (!exited()) await sleep(100)
  const stoppedBy = child.signalCode ?? `exit ${child.exitCode}`
  await sleep(Number(pauseSeconds) * 1000)
  migrate(env)
  if (role === 'api') {
    startBackend('api', { ...env, CAPRI_API_TOKEN: readToken() })
    await waitFor('The API', async () => (await callApi(apiUrl, 'GET', '/config')).status === 200)
  } else {
    const before = workerReadyCount()
    startBackend('worker', env)
    await waitFor('The worker', async () => workerReadyCount() > before)
  }
  return `${role} stopped (${stoppedBy}) and started again`
}

async function waitFor(name, check) {
  const deadline = Date.now() + READY_MS
  while (Date.now() < deadline) {
    for (const [role, child] of Object.entries(children)) {
      if (child.exitCode !== null || child.signalCode !== null) throw new Error(`${role} stopped, see ${role}.log`)
    }
    if (await check().catch(() => false)) return
    await sleep(250)
  }
  throw new Error(`${name} wasn't ready after ${READY_MS / 1000}s`)
}

const readToken = () => readFileSync(paths.token, 'utf8').trim()

async function callApi(apiUrl, method, apiPath, body) {
  const res = await fetch(`${apiUrl}${apiPath}`, {
    method,
    headers: { Authorization: `Bearer ${readToken()}`, 'Content-Type': 'application/json' },
    body,
  })
  return { status: res.status, body: await res.text() }
}

async function startUI(port) {
  const require = createRequire(path.join(UI, 'package.json'))
  const vitePackage = require.resolve('vite/package.json')
  const vite = await import(pathToFileURL(path.join(path.dirname(vitePackage), 'dist/node/index.js')))
  const server = await vite.createServer({
    root: UI,
    configFile: path.join(UI, 'vite.config.ts'),
    cacheDir: path.join(paths.dir, 'vite'),
    logLevel: 'warn',
    // Keeps the UI as it was at launch, at least for modules that are already loaded
    server: { host: '127.0.0.1', port, strictPort: true, hmr: false, watch: null },
  })
  cleanups.push(() => server.close())
  // Vite's handler would exit before the backend stops
  handleSignals()
  await server.listen()
}

// For v delay, v fail and v respond. Each one is used once, in order.
const interceptions = []

/** Returns the stub response to send instead of the request, if there is one. */
async function intercept(method, { pathname, search }) {
  const matches = (x) => (x.path.includes('?') ? `${pathname}${search}`.startsWith(x.path) : pathname === x.path)
  const i = interceptions.findIndex((x) => x.method === method && matches(x))
  if (i === -1) return null
  const [{ delay, response }] = interceptions.splice(i, 1)
  await new Promise((resolve) => setTimeout(resolve, delay))
  return response
}

async function openPage(uiUrl, apiUrl) {
  const browser = await chromium.launch({
    channel: 'chrome',
    headless: true,
    handleSIGINT: false,
    handleSIGTERM: false,
    handleSIGHUP: false,
  })
  cleanups.push(() => browser.close())
  const context = await browser.newContext({ viewport: { width: 1200, height: 800 } })
  context.setDefaultTimeout(10_000)
  const logBrowser = logTo('browser')

  // Narrower than ui/src-tauri/capabilities/default.json: only this run's API
  const bodies = new Map()
  let nextBodyId = 1
  await context.exposeFunction('__verifyFetch', async ({ method, url, headers, body }) => {
    if (!url.startsWith(`${apiUrl}/`)) throw new Error(`URL isn't allowed: ${url}`)
    const stub = await intercept(method, new URL(url))
    if (stub) {
      logBrowser({ request: `${method} ${url.slice(apiUrl.length)}`, status: stub.status, stub: true })
      return { ...stub, statusText: 'Stub', url, headers: [['content-type', 'application/json']] }
    }
    const res = await fetch(url, {
      method,
      headers: headers.filter(([name]) => name.toLowerCase() !== 'content-length'),
      body: ['GET', 'HEAD'].includes(method) ? undefined : body,
    })
    logBrowser({ request: `${method} ${url.slice(apiUrl.length)}`, status: res.status })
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
  await context.exposeFunction('__verifyToken', readToken)
  await context.exposeFunction('__verifyApiUrl', () => apiUrl)
  // Only recorded, since there's no title bar
  await context.exposeFunction('__verifyWindowTheme', (value) => logBrowser({ windowTheme: value ?? null }))
  await context.addInitScript({ path: path.join(SKILL, 'scripts/tauri-shim.js') })
  // Keeps the page on this computer
  await context.route(
    (url) => url.protocol.startsWith('http') && url.origin !== new URL(uiUrl).origin,
    (route) => route.abort(),
  )

  const page = await context.newPage()
  page.on('pageerror', (e) => logBrowser({ error: String(e) }))
  page.on('console', (m) => m.type() === 'error' && logBrowser({ console: m.text() }))
  await page.goto(uiUrl)
  await page.getByRole('navigation', { name: 'Main' }).waitFor({ timeout: READY_MS })
  return page
}

const visibleText = (page, text) => page.getByText(text).filter({ visible: true }).first()

const seconds = (value, fallback) => {
  const n = Number(value ?? fallback)
  if (!(n > 0)) throw new Error(`Invalid number of seconds: ${value}`)
  return n * 1000
}

const STUB_FAILURE = { status: 500, body: JSON.stringify({ detail: 'Stub API failure' }) }

function addInterception(method, pathname, delay, response) {
  if (!/^[A-Z]+$/.test(method ?? '') || !pathname?.startsWith('/')) {
    throw new Error('Use a method and a path, such as GET /skills')
  }
  interceptions.push({ method, path: pathname, delay, response })
  return interceptions
}

function createCommands(page, apiUrl, state) {
  return {
    ping: () => ({
      ...state,
      children: Object.fromEntries(
        Object.entries(children).map(([role, c]) => [
          role,
          { pid: c.pid, running: c.exitCode === null && c.signalCode === null },
        ]),
      ),
    }),
    goto: async (hash) => {
      if (!hash?.startsWith('#/')) throw new Error('Use a route such as #/chats/new')
      await page.evaluate((value) => {
        window.location.hash = value
      }, hash)
      return page.url()
    },
    reload: async () => {
      await page.reload()
      // In a small window, the navigation is in a drawer
      await page.getByRole('main').waitFor()
      return page.url()
    },
    click: async (role, name) => {
      await page.getByRole(role, { name, exact: true }).click()
      return page.url()
    },
    // When the page has another button with the same name, such as the reply's Retry
    // and the repository error's Retry
    'click-first': async (role, name) => {
      await page.getByRole(role, { name, exact: true }).first().click()
      return page.url()
    },
    // For links that also exist in the page, such as New chat on an empty history
    'click-nav': async (role, name) => {
      await page.getByRole('navigation', { name: 'Main' }).getByRole(role, { name, exact: true }).click()
      return page.url()
    },
    // Summaries don't have a role that can be used to find them
    'click-text': async (text) => {
      await page.getByText(text, { exact: true }).filter({ visible: true }).click()
      return page.url()
    },
    // Drags a link onto another with the mouse, as a user would, such as a pinned item
    // Holding over the target first, as people often do, lets the page refresh mid-drag
    drag: async (from, to, hold) => {
      const link = (name) => page.getByRole('link', { name, exact: true }).filter({ visible: true }).first()
      const source = await link(from).boundingBox()
      const target = await link(to).boundingBox()
      if (!source || !target) throw new Error('Both links must be visible')
      await page.mouse.move(source.x + source.width / 2, source.y + source.height / 2)
      await page.mouse.down()
      await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 10 })
      if (hold) await page.waitForTimeout(seconds(hold))
      await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2 + 1)
      await page.mouse.up()
      return `dragged ${from} onto ${to}`
    },
    open: async (text) => {
      await page.getByRole('main').getByRole('link').filter({ hasText: text }).click()
      return page.url()
    },
    fill: async (label, value) => {
      await page.getByLabel(label, { exact: true }).fill(value)
      return 'filled'
    },
    select: async (label, option) => {
      await page.getByLabel(label, { exact: true }).selectOption({ label: option })
      return 'selected'
    },
    upload: async (label, ...files) => {
      const uploads = files.map((file) => path.join(SKILL, 'fixtures', path.basename(file)))
      await page.getByLabel(label, { exact: true }).setInputFiles(uploads)
      return `${uploads.length} chosen`
    },
    press: async (key) => {
      await page.keyboard.press(key)
      return page.url()
    },
    wait: async (text, timeout) => {
      await visibleText(page, text).waitFor({ timeout: seconds(timeout, 10) })
      return `visible: ${text}`
    },
    gone: async (text, timeout) => {
      await visibleText(page, text).waitFor({ state: 'hidden', timeout: seconds(timeout, 10) })
      return `not visible: ${text}`
    },
    'system-theme': async (theme) => {
      if (!['light', 'dark'].includes(theme)) throw new Error('Use light or dark')
      await page.emulateMedia({ colorScheme: theme })
      return theme
    },
    resize: async (width, height) => {
      await page.setViewportSize({ width: Number(width), height: Number(height) })
      return page.viewportSize()
    },
    delay: (method, pathname, time) => addInterception(method, pathname, seconds(time), null),
    fail: (method, pathname, time) =>
      addInterception(method, pathname, time === undefined ? 0 : seconds(time), STUB_FAILURE),
    respond: (method, pathname, json) => {
      JSON.parse(json ?? '')
      return addInterception(method, pathname, 0, { status: 200, body: json })
    },
    snapshot: () => page.locator('body').ariaSnapshot(),
    capture: async (name) => {
      if (!/^[a-z0-9][a-z0-9/-]*$/.test(name ?? '')) throw new Error('Use a name such as chat/reply')
      const file = path.join(artifacts, name)
      mkdirSync(path.dirname(file), { recursive: true })
      await page.screenshot({ path: `${file}.png`, animations: 'disabled' })
      writeFileSync(
        `${file}.aria.txt`,
        `URL: ${page.url()}\n\n${await page.locator('body').ariaSnapshot()}\n`,
      )
      return [`${file}.png`, `${file}.aria.txt`]
    },
    api: (method, apiPath, body) => callApi(apiUrl, method, apiPath, body),
  }
}

async function serve(commands) {
  const server = http.createServer(async (req, res) => {
    let raw = ''
    for await (const chunk of req) raw += chunk
    let reply
    try {
      const { command, args = [] } = JSON.parse(raw)
      if (!Object.hasOwn(commands, command)) throw new Error(`Unknown command: ${command}`)
      reply = { result: await commands[command](...args) }
    } catch (e) {
      reply = { error: e.message }
    }
    res.end(JSON.stringify(reply))
  })
  await new Promise((resolve, reject) => {
    server.on('error', reject)
    server.listen(paths.socket, resolve)
  })
}

async function main() {
  if (!existsSync(paths.goBin)) throw new Error('The Go backend binary is missing')
  const source = fingerprint()
  const llm = await startFakeLLM(logTo('llm'))
  cleanups.push(async () => {
    llm.closeAllConnections()
    llm.close()
  })
  const llmUrl = `http://127.0.0.1:${llm.address().port}/v1`
  const apiPort = await freePort()
  const apiUrl = `http://127.0.0.1:${apiPort}`
  const env = backendEnv(apiPort)

  migrate(env)
  // As the app does. The worker doesn't get it.
  writeFileSync(paths.token, randomBytes(32).toString('hex'), { mode: 0o600 })
  startBackend('api', { ...env, CAPRI_API_TOKEN: readToken() })
  // Only this API can accept this run's new token
  await waitFor('The API', async () => (await callApi(apiUrl, 'GET', '/config')).status === 200)
  const seeded = await callApi(
    apiUrl,
    'PUT',
    '/config/llm',
    JSON.stringify({ api_url: llmUrl, api_key: 'verify-key' }),
  )
  if (seeded.status !== 204) throw new Error(`Could not save the LLM server: ${seeded.body}`)

  startBackend('worker', env)
  await waitFor('The worker', async () => workerReadyCount() > 0)

  const uiPort = await freePort()
  const uiUrl = `http://127.0.0.1:${uiPort}`
  await startUI(uiPort)
  const page = await openPage(uiUrl, apiUrl)
  const state = { run, pid: process.pid, artifacts, source, apiUrl, uiUrl, llmUrl }
  await serve({ ...createCommands(page, apiUrl, state), restart: (role, pause) => restart(role, env, apiUrl, pause) })
  writeFileSync(paths.state, JSON.stringify(state, null, 2))
}

handleSignals()
main().catch((e) => {
  console.error(e)
  stop(1)
})
