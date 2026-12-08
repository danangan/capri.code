import { useEffect, useState } from 'react'

export type Section = 'chat' | 'task'

export type SettingsPage = 'general' | 'api-integrations'

export type Route =
  | { section: Section; view: 'new' | 'history' }
  | { section: Section; view: 'detail'; id: string }
  | { section: 'task'; view: 'edit'; id: string }
  | { section: 'skills' }
  | {
      section: 'settings'
      page: SettingsPage
      /** On the API integrations page, shows the form to add one. */
      adding: boolean
    }

const PATHS: Record<Section, string> = { chat: '#/chats', task: '#/tasks' }

export const skillsHref = '#/skills'
const settingsHref = '#/settings'
export const settingsPageHref = (page: SettingsPage) =>
  page === 'general' ? settingsHref : `${settingsHref}/${page}`
export const newApiIntegrationHref = `${settingsPageHref('api-integrations')}/new`
export const historyHref = (section: Section) => PATHS[section]
export const newHref = (section: Section) => `${PATHS[section]}/new`
export const detailHref = (section: Section, id: string) =>
  `${PATHS[section]}/${encodeURIComponent(id)}`
export const editTaskHref = (id: string) => `${detailHref('task', id)}/edit`

function parse(hash: string): Route {
  if (hash === skillsHref) return { section: 'skills' }
  const settings = hash.match(/^#\/settings(?:\/(api-integrations)(\/new)?)?$/)
  if (settings) {
    const page = (settings[1] ?? 'general') as SettingsPage
    return { section: 'settings', page, adding: settings[2] !== undefined }
  }
  const match = hash.match(/^#\/(chats|tasks)(?:\/(.+))?$/)
  if (!match) return { section: 'task', view: 'new' }
  const section = match[1] === 'chats' ? 'chat' : 'task'
  if (!match[2]) return { section, view: 'history' }
  if (match[2] === 'new') return { section, view: 'new' }
  const edit = section === 'task' && match[2].match(/^(.+)\/edit$/)
  if (edit) return { section, view: 'edit', id: decodeURIComponent(edit[1]) }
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
