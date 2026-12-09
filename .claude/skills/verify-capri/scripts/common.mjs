import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, realpathSync } from 'node:fs'
import http from 'node:http'
import { tmpdir } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const SKILL = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const REPO = path.resolve(SKILL, '../../..')
export const PYTHON = path.join(REPO, 'backend/.venv/bin/python')
export const GO = 'go'
export const GO_SOURCE = path.join(REPO, 'backend-go')

export function runPaths(run) {
  // Short, since macOS limits socket paths to 104 characters
  if (!/^[a-z0-9-]{1,16}$/.test(run)) throw new Error('--run must be 1-16 of a-z, 0-9 or -')
  const dir = path.join(realpathSync(tmpdir()), `cav-${run}`)
  const home = path.join(dir, 'home')
  return {
    dir,
    home,
    logs: path.join(dir, 'logs'),
    socket: path.join(dir, 'ctl.sock'),
    state: path.join(dir, 'state.json'),
    db: path.join(home, '.capri/data/capri.db'),
    goDb: path.join(home, '.capri/data/capri-go.db'),
    goBin: path.join(dir, 'capri-go'),
    token: path.join(dir, 'api-token'),
  }
}

/** Detects source changes after launch. */
export function fingerprint(backend = 'python') {
  const hash = createHash('sha256')
  const roots = backend === 'go' ? ['backend-go', 'ui/src'] : ['backend/src', 'ui/src']
  for (const root of roots) {
    const files = readdirSync(path.join(REPO, root), { recursive: true, withFileTypes: true })
      .filter((f) => f.isFile() && !f.name.endsWith('.pyc') && f.name !== '.DS_Store')
      .map((f) => path.join(f.parentPath ?? f.path, f.name))
      .sort()
    for (const file of files) hash.update(path.relative(REPO, file)).update('\0').update(readFileSync(file))
  }
  return hash.digest('hex').slice(0, 12)
}

export function control(socketPath, message) {
  return new Promise((resolve, reject) => {
    const req = http.request({ socketPath, method: 'POST' }, async (res) => {
      let body = ''
      for await (const chunk of res) body += chunk
      const { result, error } = JSON.parse(body)
      if (error) reject(new Error(error))
      else resolve(result)
    })
    req.on('error', reject)
    req.end(JSON.stringify(message))
  })
}
