#!/usr/bin/env node
import { execFileSync, spawn, spawnSync } from 'node:child_process'
import { appendFileSync, cpSync, existsSync, mkdirSync, openSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { control, fingerprint, GO, GO_SOURCE, REPO, runPaths, SKILL } from './common.mjs'

const USAGE = `usage: verify [--run <name>] <command>

  up [--no-page]                  Start an isolated app and open its UI. With --no-page,
                                  only the servers start, for a test runner to open the UI
  doctor                          Check the run without changing anything
  down                            Stop the run and keep its evidence

  goto <#/route>                  Open a route
  reload                          Reload the page
  click <role> <name>             Click by ARIA role and exact name
  click-first <role> <name>       The first match, when the page has several
  click-nav <role> <name>         The same, within the main navigation
  click-text <text>               Click the visible text, such as a section to open
  drag <from> <to> [seconds]      Drag a link onto another, by their exact names, holding
                                  over it this long before dropping (default: 0)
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
  db <sql>                        Query this run's database (read-only)
  url <api|llm>                   Print a server's URL
  restart <api|worker> [seconds]  Stop it with SIGTERM, migrate, and start it again, as the
                                  app does when the backend's version changes. Waits this
                                  long before starting it (default: 0).
  logs <api|worker|llm-gateway|llm|browser|supervisor>
  eval <expression>                The expression's value in the page, as JSON`

const PAGE_COMMANDS = ['goto', 'reload', 'click', 'click-first', 'click-nav', 'click-text', 'drag', 'open', 'fill', 'select', 'upload', 'press', 'wait', 'gone', 'system-theme', 'resize', 'delay', 'fail', 'respond', 'snapshot', 'eval', 'capture', 'api', 'restart']
const LOGS = ['api', 'worker', 'llm-gateway', 'llm', 'browser', 'supervisor']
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
    return /\/capri-go (api|worker|llm-gateway)\b/.test(ps.stdout)
  })
}

async function up() {
  if (args.length > 1 || (args.length && args[0] !== '--no-page')) throw new Error('up only takes --no-page')
  const noPage = args[0] === '--no-page'
  for (const [file, fix] of [
    [path.join(REPO, 'ui/node_modules/vite'), 'cd ui && pnpm install --frozen-lockfile'],
    ...(noPage ? [] : [[path.join(SKILL, 'node_modules/playwright-core'), `cd ${path.relative(REPO, SKILL)} && npm ci --ignore-scripts`]]),
  ]) {
    if (!existsSync(file)) throw new Error(`Missing ${file}. From the repo root, run: ${fix}`)
  }
  try {
    execFileSync(GO, ['version'], { stdio: 'ignore' })
  } catch {
    throw new Error('Missing Go. Install it from https://go.dev/dl/')
  }
  try {
    mkdirSync(paths.dir, { mode: 0o700 })
  } catch (e) {
    if (e.code !== 'EEXIST') throw e
    throw new Error(`Run "${run}" already exists. If it's yours, run down. Otherwise, use another --run name.`)
  }
  for (const dir of [paths.home, paths.logs, path.join(paths.dir, 'tmp')]) mkdirSync(dir)
  writeFileSync(path.join(paths.dir, 'empty.env'), '')
  const artifacts = path.join(SKILL, 'artifacts', `${run}-${new Date().toISOString().replace(/[:.]/g, '-')}`)
  mkdirSync(artifacts, { recursive: true })
  // Built once, so restarts and doctor use the same binary the run started with
  try {
    for (const [output, pkg] of [[paths.goBin, './cmd/capri'], [paths.dbQuery, './cmd/dbquery']]) {
      execFileSync(GO, ['build', '-trimpath', '-o', output, pkg], { cwd: GO_SOURCE, stdio: 'inherit' })
    }
  } catch (e) {
    rmSync(paths.dir, { recursive: true, force: true })
    throw new Error(`Could not build the Go backend: ${e.message}`)
  }

  const log = openSync(path.join(paths.logs, 'supervisor.log'), 'a')
  const child = spawn(
    process.execPath,
    [path.join(SKILL, 'scripts/supervisor.mjs'), run, artifacts, ...args],
    { cwd: paths.dir, detached: true, stdio: ['ignore', log, log] },
  )
  writeFileSync(path.join(paths.dir, 'launch.json'), JSON.stringify({ pid: child.pid, artifacts }))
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

async function doctor() {
  if (!existsSync(paths.state)) throw new Error(`Run "${run}" isn't up`)
  const status = await control(paths.socket, { command: 'ping' })
  const launched = launch()
  const listener = execFileSync(
    'lsof',
    ['-nP', '-t', '-sTCP:LISTEN', `-iTCP:${new URL(status.apiUrl).port}`],
    { encoding: 'utf8' },
  ).trim()
  const request = async (headers) => (await fetch(`${status.apiUrl}/config`, { headers })).status
  const token = readFileSync(paths.token, 'utf8').trim()
  const current = fingerprint()
  const checks = {
    'supervisor is ours': status.pid === launched.pid && isSupervisor(status.pid),
    'gateway, API and worker are running': ['llm-gateway', 'api', 'worker'].every(
      (role) => status.children[role]?.running,
    ),
    'API port is ours': listener === String(status.children.api?.pid),
    'backend is the run\'s own build': existsSync(paths.goBin),
    'source is unchanged since launch': current === status.source,
    'UI responds': (await fetch(status.uiUrl)).ok,
    'API accepts our token': (await request({ Authorization: `Bearer ${token}` })) === 200,
    'API rejects requests without a token': (await request({})) === 401,
    'run database exists': existsSync(paths.db),
    'LLM gateway wrote its endpoint': existsSync(path.join(path.dirname(paths.db), 'llm-gateway.json')),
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

function db(sql) {
  if (!sql) throw new Error('Enter a query')
  return execFileSync(paths.dbQuery, [paths.db, sql], { encoding: 'utf8' }).trim()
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
