#!/usr/bin/env node
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { appendFileSync, cpSync, existsSync, mkdirSync, openSync, readdirSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { control, fingerprint, GO, GO_SOURCE, PYTHON, REPO, runPaths, SKILL } from './common.mjs'

const USAGE = `usage: verify [--run <name>] <command>

  up [--backend <python|go>] [--old-database <revision>]
                                  Start an isolated app and open its UI. The backend
                                  defaults to python. --old-database is Python only and
                                  starts with made-up data from that database version.
  doctor                          Check the run without changing anything
  down                            Stop the run and keep its evidence

  goto <#/route>                  Open a route
  reload                          Reload the page
  click <role> <name>             Click by ARIA role and exact name
  click-nav <role> <name>         The same, within the main navigation
  click-text <text>               Click the visible text, such as a section to open
  open <text>                     Click the link in the main area that contains text
  fill <label> <value>            Fill in a field by its exact label
  select <label> <option>         Choose an option by the field's and option's exact labels
  upload <label> <file…>          Choose files from fixtures/ by the field's exact label
  press <key>                     Press a key, such as Enter
  wait <text> [seconds]           Wait until text is visible (default: 10)
  gone <text> [seconds]           Wait until text isn't visible (default: 10)
  system-theme <light|dark>       Change the system's theme, as the page sees it
  resize <width> <height>         Resize the window (starts at 1200 by 800)
  delay <method> <path> <seconds> Delay the page's next request to this API path
  fail <method> <path> [seconds]  Make the page's next request to it fail, without sending it.
  respond <method> <path> <json>  Answer the page's next request to it with this JSON, without sending it.
                                  These print the ones that haven't been used.
  snapshot                        Print the page's ARIA tree
  capture <name>                  Save a screenshot and the ARIA tree as evidence

  api <method> <path> [json]      Call the API with this run's token
  db <sql> [backup]               Query this run's database, or its backup (read-only)
  url <api|llm>                   Print a server's URL
  restart <api|worker> [seconds]  Stop it with SIGTERM, migrate, and start it again, as the
                                  app does when the backend's version changes. Waits this
                                  long before starting it (default: 0).
  logs <api|worker|llm|browser|supervisor>`

const PAGE_COMMANDS = ['goto', 'reload', 'click', 'click-nav', 'click-text', 'open', 'fill', 'select', 'upload', 'press', 'wait', 'gone', 'system-theme', 'resize', 'delay', 'fail', 'respond', 'snapshot', 'capture', 'api', 'restart']
const LOGS = ['api', 'worker', 'llm', 'browser', 'supervisor']
const UP_MS = 240_000
const DOWN_MS = 30_000

const argv = process.argv.slice(2)
let run = 'default'
if (argv[0] === '--run') [, run] = argv.splice(0, 2)
const [command, ...args] = argv
const paths = runPaths(run ?? '')

const launch = () => JSON.parse(readFileSync(path.join(paths.dir, 'launch.json'), 'utf8'))
const print = (value) => console.log(typeof value === 'string' ? value : JSON.stringify(value, null, 2))

/** The PID could have been reused, so also checks the command. */
function isSupervisor(pid) {
  try {
    const line = execFileSync('ps', ['-ww', '-o', 'command=', '-p', String(pid)], { encoding: 'utf8' })
    return line.includes(path.join(SKILL, 'scripts/supervisor.mjs')) && line.includes(` ${run} `)
  } catch {
    return false
  }
}

/** Finds this run's processes by their working directory, which no other run uses. Works
 * even if the supervisor crashed. A task's process has the worker's directory. */
function ownProcesses() {
  const lsof = spawnSync('lsof', ['-a', '-d', 'cwd', '-u', String(process.getuid()), '-Fpn'], {
    encoding: 'utf8',
    maxBuffer: 64 * 1024 * 1024,
  })
  // It exits with 1 if it can't read some processes
  if (lsof.error || !lsof.stdout) throw new Error("Could not list this run's processes. Nothing was deleted.")
  const pids = []
  let pid
  for (const line of lsof.stdout.split('\n')) {
    if (line.startsWith('p')) pid = Number(line.slice(1))
    else if (line === `n${paths.dir}`) pids.push(pid)
  }
  return pids.filter((pid) => {
    const ps = spawnSync('ps', ['-ww', '-o', 'command=', '-p', String(pid)], { encoding: 'utf8' })
    return /(?:-m capri\.sidecar|\/capri-go) (api|worker)\b/.test(ps.stdout)
  })
}

// Alembic revisions that fixtures/ has made-up data for
const OLD_DATABASES = ['0001_baseline']

async function up() {
  let backend = 'python'
  let version
  for (let i = 0; i < args.length; i++) {
    if (args[i] === '--backend') {
      backend = args[++i]
      if (!['python', 'go'].includes(backend)) throw new Error('--backend must be python or go')
    } else if (args[i] === '--old-database') {
      version = args[++i]
      if (!OLD_DATABASES.includes(version)) throw new Error(`--old-database must be ${OLD_DATABASES.join(', ')}`)
    } else {
      throw new Error(`up only accepts --backend python|go and --old-database ${OLD_DATABASES.join(', ')}`)
    }
  }
  if (version && backend === 'go') throw new Error('--old-database is for the Python backend only')
  const prerequisites = [
    [path.join(REPO, 'ui/node_modules/vite'), 'cd ui && pnpm install --frozen-lockfile'],
    [path.join(SKILL, 'node_modules/playwright-core'), `cd ${path.relative(REPO, SKILL)} && npm ci --ignore-scripts`],
  ]
  if (backend === 'python') prerequisites.push([PYTHON, 'cd backend && uv sync'])
  else {
    prerequisites.push([GO_SOURCE, 'check out backend-go'])
    try {
      execFileSync(GO, ['version'], { stdio: 'ignore' })
    } catch {
      throw new Error('Missing Go. Install it from https://go.dev/dl/')
    }
  }
  for (const [file, fix] of prerequisites) {
    if (!existsSync(file)) throw new Error(`Missing ${file}. From the repo root, run: ${fix}`)
  }
  try {
    mkdirSync(paths.dir, { mode: 0o700 })
  } catch (e) {
    if (e.code !== 'EEXIST') throw e
    throw new Error(`Run "${run}" already exists. If it's yours, run down. Otherwise, use another --run name.`)
  }
  for (const dir of [paths.home, paths.logs, path.join(paths.dir, 'tmp')]) mkdirSync(dir)
  writeFileSync(path.join(paths.dir, 'empty.env'), '')
  if (version) createOldDatabase(version)
  const artifacts = path.join(SKILL, 'artifacts', `${run}-${new Date().toISOString().replace(/[:.]/g, '-')}`)
  mkdirSync(artifacts, { recursive: true })
  // Built once, so restarts and doctor use the same binary the run started with
  let goBin = ''
  if (backend === 'go') {
    goBin = paths.goBin
    try {
      execFileSync(GO, ['build', '-trimpath', '-o', goBin, './cmd/capri'], { cwd: GO_SOURCE, stdio: 'inherit' })
    } catch (e) {
      rmSync(paths.dir, { recursive: true, force: true })
      throw new Error(`Could not build the Go backend: ${e.message}`)
    }
  }

  const log = openSync(path.join(paths.logs, 'supervisor.log'), 'a')
  const child = spawn(
    process.execPath,
    [path.join(SKILL, 'scripts/supervisor.mjs'), run, artifacts, backend, goBin],
    { cwd: paths.dir, detached: true, stdio: ['ignore', log, log] },
  )
  writeFileSync(path.join(paths.dir, 'launch.json'), JSON.stringify({ pid: child.pid, artifacts, backend, goBin }))
  const deadline = Date.now() + UP_MS
  while (!existsSync(paths.state) && child.exitCode === null && child.signalCode === null && Date.now() < deadline) {
    await sleep(250)
  }
  if (!existsSync(paths.state)) {
    const error = readFileSync(path.join(paths.logs, 'supervisor.log'), 'utf8')
    await down()
    throw new Error(`The app didn't start. Its logs are in ${artifacts}/logs\n${error}`)
  }
  child.unref()
  return JSON.parse(readFileSync(paths.state, 'utf8'))
}

function createOldDatabase(version) {
  mkdirSync(path.dirname(paths.db), { recursive: true })
  const script = `
import pathlib, sqlite3, sys
conn = sqlite3.connect(sys.argv[1])
conn.executescript(pathlib.Path(sys.argv[2]).read_text())
conn.close()`
  execFileSync(PYTHON, ['-I', '-c', script, paths.db, path.join(SKILL, `fixtures/${version}.sql`)])
}

async function doctor() {
  if (!existsSync(paths.state)) throw new Error(`Run "${run}" isn't up`)
  const status = await control(paths.socket, { command: 'ping' })
  const launched = launch()
  const backend = launched.backend ?? 'python'
  const imported = backend === 'python'
    ? execFileSync(PYTHON, ['-B', '-c', 'import capri; print(capri.__file__)'], {
        cwd: paths.dir,
        encoding: 'utf8',
      }).trim()
    : ''
  const listener = execFileSync(
    'lsof',
    ['-nP', '-t', '-sTCP:LISTEN', `-iTCP:${new URL(status.apiUrl).port}`],
    { encoding: 'utf8' },
  ).trim()
  const request = async (headers) => (await fetch(`${status.apiUrl}/config`, { headers })).status
  const token = readFileSync(paths.token, 'utf8').trim()
  const current = fingerprint(backend)
  const fromCheckout = backend === 'python'
    ? imported.startsWith(path.join(REPO, 'backend/src/'))
    : Boolean(launched.goBin) && existsSync(launched.goBin) && launched.goBin.startsWith(paths.dir)
  const checks = {
    'supervisor is ours': status.pid === launched.pid && isSupervisor(status.pid),
    'API and worker are running': ['api', 'worker'].every((role) => status.children[role]?.running),
    'API port is ours': listener === String(status.children.api?.pid),
    [backend === 'python' ? 'backend is from this checkout' : 'backend is the built Go binary']: fromCheckout,
    'source is unchanged since launch': current === status.source,
    'UI responds': (await fetch(status.uiUrl)).ok,
    'API accepts our token': (await request({ Authorization: `Bearer ${token}` })) === 200,
    'API rejects requests without a token': (await request({})) === 401,
    'run database exists': existsSync(backend === 'go' ? paths.goDb : paths.db),
  }
  for (const [name, ok] of Object.entries(checks)) console.log(`${ok ? 'ok  ' : 'FAIL'} ${name}`)
  console.log(`source ${status.source} (now ${current})\nartifacts ${status.artifacts}`)
  if (!Object.values(checks).every(Boolean)) process.exitCode = 1
}

async function down() {
  if (!existsSync(paths.dir)) return `Run "${run}" isn't up`
  const { pid, artifacts } = launch()
  if (isSupervisor(pid)) process.kill(pid, 'SIGTERM')
  const deadline = Date.now() + DOWN_MS
  while (isSupervisor(pid)) {
    if (Date.now() > deadline) throw new Error(`Supervisor ${pid} didn't stop. Nothing was deleted.`)
    await sleep(200)
  }
  // Only if the supervisor crashed. Otherwise, it has already stopped them.
  while (true) {
    const pids = ownProcesses()
    if (pids.length === 0) break
    if (Date.now() > deadline) throw new Error(`Still running: ${pids.join(', ')}. Nothing was deleted.`)
    for (const pid of pids) {
      try {
        process.kill(pid, 'SIGKILL')
      } catch (e) {
        if (e.code !== 'ESRCH') throw e
      }
    }
    await sleep(500)
  }
  cpSync(paths.logs, path.join(artifacts, 'logs'), { recursive: true })
  rmSync(paths.dir, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
  return `Stopped. Evidence: ${artifacts}`
}

function backupPath() {
  const dir = path.dirname(paths.db)
  const names = readdirSync(dir).filter((name) => name.startsWith(`${path.basename(paths.db)}.before-`))
  if (names.length !== 1) throw new Error(`Expected one backup, but found ${names.length}`)
  return path.join(dir, names[0])
}

function db(sql, source) {
  if (!sql) throw new Error('Enter a query')
  if ((launch().backend ?? 'python') === 'go') {
    throw new Error('v db supports the Python backend only. Check the Go run with v api or v logs.')
  }
  if (source && source !== 'backup') throw new Error('The only other database is backup')
  const file = source ? backupPath() : paths.db
  // Backups have the database's key
  const script = `
import json, pathlib, sys
from sqlcipher3 import dbapi2
from capri.core.db.engine import connect
from capri.core.security.encryption import database_key
key = database_key(pathlib.Path(sys.argv[1]))
conn = connect(pathlib.Path(sys.argv[2]), read_only=True, key=key)
conn.row_factory = dbapi2.Row
print(json.dumps([dict(r) for r in conn.execute(sys.argv[3])], indent=2))`
  return execFileSync(PYTHON, ['-I', '-c', script, paths.db, file, sql], { encoding: 'utf8' }).trim()
}

async function perform() {
  if (command === 'logs') {
    if (!LOGS.includes(args[0])) throw new Error(`Choose a log: ${LOGS.join(', ')}`)
    const file = path.join(paths.logs, `${args[0]}.log`)
    return existsSync(file) ? readFileSync(file, 'utf8').trimEnd() : '(empty)'
  }
  if (!existsSync(paths.state)) throw new Error(`Run "${run}" isn't up`)
  if (command === 'url') {
    const url = JSON.parse(readFileSync(paths.state, 'utf8'))[`${args[0]}Url`]
    if (!url) throw new Error('Choose api or llm')
    return url
  }
  if (command === 'db') return db(...args)
  return control(paths.socket, { command, args })
}

async function performAndRecord() {
  const entry = { at: new Date().toISOString(), command, args }
  try {
    entry.result = await perform()
    return entry.result
  } catch (e) {
    entry.error = e.message
    throw e
  } finally {
    if (existsSync(paths.dir)) {
      appendFileSync(path.join(launch().artifacts, 'actions.jsonl'), `${JSON.stringify(entry)}\n`)
    }
  }
}

try {
  if (command === 'up') print(await up())
  else if (command === 'doctor') await doctor()
  else if (command === 'down') print(await down())
  else if ([...PAGE_COMMANDS, 'db', 'logs', 'url'].includes(command)) print(await performAndRecord())
  else {
    console.error(USAGE)
    process.exitCode = 2
  }
} catch (e) {
  console.error(`error: ${e.message}`)
  process.exitCode = 1
}
