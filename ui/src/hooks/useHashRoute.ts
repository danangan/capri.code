import { useEffect, useState } from 'react'

export type Section = 'chat' | 'task'

export type SettingsPage = 'general' | 'api-integrations' | 'secrets'

export type Route =
  | { section: Section; view: 'new' | 'history' }
  | { section: Section; view: 'detail'; id: string }
  | { section: 'task'; view: 'edit'; id: string }
  /** A run's own page, with its result and activity, and the task it belongs to. A link
   * that names only the run has no task, which the page reads from the run instead. */
  | { section: 'task'; view: 'run'; id?: string; runId: string }
  /** A run's logs, on their own page so a long run isn't rendered at once. */
  | { section: 'task'; view: 'logs'; id: string; runId: string }
  | { section: 'skills' }
  | { section: 'usage' }
  | {
      section: 'settings'
      page: SettingsPage
      /** On the API integrations or Secrets page, shows the form to add one. */
      adding: boolean
      /** On the Secrets page, the secret to edit. */
      editing?: string
    }

const PATHS: Record<Section, string> = { chat: '#/chats', task: '#/tasks' }

export const skillsHref = '#/skills'
export const usageHref = '#/usage'
const settingsHref = '#/settings'
export const settingsPageHref = (page: SettingsPage) =>
  page === 'general' ? settingsHref : `${settingsHref}/${page}`
export const newApiIntegrationHref = `${settingsPageHref('api-integrations')}/new`
export const newAgentSecretHref = `${settingsPageHref('secrets')}/new`
export const editAgentSecretHref = (id: string) =>
  `${settingsPageHref('secrets')}/${encodeURIComponent(id)}/edit`
export const historyHref = (section: Section) => PATHS[section]
export const newHref = (section: Section) => `${PATHS[section]}/new`
export const detailHref = (section: Section, id: string) =>
  `${PATHS[section]}/${encodeURIComponent(id)}`
export const editTaskHref = (id: string) => `${detailHref('task', id)}/edit`
/** A run's own page. The task is in the link so the sidebar keeps it selected and the
 * page has somewhere to return to; the run's API response says which task it belongs to,
 * so a stale task in the link doesn't show the wrong one. */
export const runHref = (taskId: string, runId: string) =>
  `${detailHref('task', taskId)}/runs/${encodeURIComponent(runId)}`
export const runLogsHref = (taskId: string, runId: string) => `${runHref(taskId, runId)}/logs`
/** A run's page from a link that knows only the run, as a `capri://run/{id}` link does.
 * The page reads the task from the run, and the sidebar leaves the task alone. */
export const runOnlyHref = (runId: string) => `#/runs/${encodeURIComponent(runId)}`

function parse(hash: string): Route {
  if (hash === skillsHref) return { section: 'skills' }
  if (hash === usageHref) return { section: 'usage' }
  // The page, then /new for the form, or /{id}/edit for a saved secret's
  const settings = hash.match(
    /^#\/settings(?:\/(api-integrations|secrets)(?:\/(new)|\/(.+)\/edit)?)?$/,
  )
  if (settings) {
    const page = (settings[1] ?? 'general') as SettingsPage
    if (settings[3] !== undefined) {
      return { section: 'settings', page, adding: false, editing: decodeURIComponent(settings[3]) }
    }
    return { section: 'settings', page, adding: settings[2] === 'new' }
  }
  const onlyRun = hash.match(/^#\/runs\/(.+)$/)
  if (onlyRun) return { section: 'task', view: 'run', runId: decodeURIComponent(onlyRun[1]) }
  const match = hash.match(/^#\/(chats|tasks)(?:\/(.+))?$/)
  if (!match) return { section: 'task', view: 'new' }
  const section = match[1] === 'chats' ? 'chat' : 'task'
  if (!match[2]) return { section, view: 'history' }
  if (match[2] === 'new') return { section, view: 'new' }
  const edit = section === 'task' && match[2].match(/^(.+)\/edit$/)
  if (edit) return { section, view: 'edit', id: decodeURIComponent(edit[1]) }
  const run = section === 'task' && match[2].match(/^(.+)\/runs\/(.+?)(\/logs)?$/)
  if (run) {
    return {
      section,
      view: run[3] ? 'logs' : 'run',
      id: decodeURIComponent(run[1]),
      runId: decodeURIComponent(run[2]),
    }
  }
  return { section, view: 'detail', id: decodeURIComponent(match[2]) }
}

export function useHashRoute() {
  const [route, setRoute] = useState(() => parse(window.location.hash))
  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash))
    window.addEventListener('hashchange', onChange)
    return () => window.removeEventListener('hashchange', onChange)
  }, [])
  return route
}
