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
import { connect, STUB_FAILURE } from './bridge.mjs'
import { fingerprint, PYTHON, REPO, runPaths, SKILL } from './common.mjs'
import { startFakeLLM } from './fake-llm.mjs'

// With --no-page, a test runner such as ui/e2e's Playwright opens the page itself
const [run, artifacts, mode] = process.argv.slice(2)
const noPage = mode === '--no-page'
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
    PYTHONUNBUFFERED: '1',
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
  const result = spawnSync(PYTHON, ['-m', 'capri.main', 'db', 'migrate'], { cwd: paths.dir, env, stdio: ['ignore', log, log] })
  if (result.status !== 0) throw new Error('migrate failed, see migrate.log')
}

function startBackend(role, env) {
  const log = openSync(path.join(paths.logs, `${role}.log`), 'a')
  const child = spawn(PYTHON, ['-m', 'capri.main', role, 'start'], {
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

async function openPage(uiUrl, apiUrl) {
  // Only here, so --no-page runs don't need the skill's own Playwright
  const { chromium } = await import('playwright-core')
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

  const bridge = await connect(context, { uiUrl, apiUrl, token: readToken, log: logBrowser })

  const page = await context.newPage()
  page.on('pageerror', (e) => logBrowser({ error: String(e) }))
  page.on('console', (m) => m.type() === 'error' && logBrowser({ console: m.text() }))
  await page.goto(uiUrl)
  await page.getByRole('navigation', { name: 'Main' }).waitFor({ timeout: READY_MS })
  return { page, bridge }
}

const visibleText = (page, text) => page.getByText(text).filter({ visible: true }).first()

const seconds = (value, fallback) => {
  const n = Number(value ?? fallback)
  if (!(n > 0)) throw new Error(`Invalid number of seconds: ${value}`)
  return n * 1000
}

const ping = (state) => ({
  ...state,
  children: Object.fromEntries(
    Object.entries(children).map(([role, c]) => [role, { pid: c.pid, running: c.exitCode === null && c.signalCode === null }]),
  ),
})

function createCommands({ page, bridge }, apiUrl, state) {
  return {
    ping: () => ping(state),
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
    delay: (method, pathname, time) => bridge.stub(method, pathname, seconds(time), null),
    fail: (method, pathname, time) =>
      bridge.stub(method, pathname, time === undefined ? 0 : seconds(time), STUB_FAILURE),
    respond: (method, pathname, json) => {
      JSON.parse(json ?? '')
      return bridge.stub(method, pathname, 0, { status: 200, body: json })
    },
    snapshot: () => page.locator('body').ariaSnapshot(),
    // For tests: a JavaScript expression's JSON-safe value in the page, such as a class or a width
    eval: (expression) => page.evaluate(expression),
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
  if (!existsSync(PYTHON)) throw new Error(`The backend's Python is missing: ${PYTHON}`)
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
  // The API and worker reach the providers through it, so it goes first
  startBackend('llm-gateway', env)
  const endpoint = path.join(path.dirname(paths.db), 'llm-gateway.json')
  await waitFor('The LLM gateway', async () => existsSync(endpoint))
  startBackend('api', { ...env, CAPRI_API_TOKEN: readToken() })
  // Only this API can accept this run's new token
  await waitFor('The API', async () => (await callApi(apiUrl, 'GET', '/config')).status === 200)
  const seeded = await callApi(
    apiUrl,
    'POST',
    '/config/providers',
    JSON.stringify({ name: 'verify', api_url: llmUrl, api_key: 'verify-key' }),
  )
  if (seeded.status !== 201) throw new Error(`Could not save the LLM provider: ${seeded.body}`)

  startBackend('worker', env)
  await waitFor('The worker', async () => workerReadyCount() > 0)

  const uiPort = await freePort()
  const uiUrl = `http://127.0.0.1:${uiPort}`
  await startUI(uiPort)
  const state = { run, pid: process.pid, artifacts, source, apiUrl, uiUrl, llmUrl, paths }
  const restartCommand = (role, pause) => restart(role, env, apiUrl, pause)
  if (noPage) {
    await serve({ ping: () => ping(state), api: (method, apiPath, body) => callApi(apiUrl, method, apiPath, body), restart: restartCommand })
  } else {
    const opened = await openPage(uiUrl, apiUrl)
    await serve({ ...createCommands(opened, apiUrl, state), restart: restartCommand })
  }
  writeFileSync(paths.state, JSON.stringify(state, null, 2))
}

handleSignals()
main().catch((e) => {
  console.error(e)
  stop(1)
})
