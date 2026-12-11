// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, render } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { runHref, runLogsHref, runOnlyHref, type Route, useHashRoute } from './useHashRoute'

/** The route the app parses for this hash. */
function routeOf(hash: string): Route {
  window.location.hash = hash
  function Show() {
    const route = useHashRoute()
    return <p data-testid={`route-${hash.slice(2)}`}>{JSON.stringify(route)}</p>
  }
  const { container } = render(<Show />)
  return JSON.parse(container.textContent ?? 'null') as Route
}

describe('useHashRoute', () => {
  afterEach(() => {
    cleanup()
    window.location.hash = ''
  })

  it('gives a run its own page, and its logs theirs', () => {
    const run = { section: 'task', view: 'run', id: 'task-1', runId: 'run-1' }
    expect(routeOf(runHref('task-1', 'run-1'))).toEqual(run)
    cleanup()
    expect(routeOf(runLogsHref('task-1', 'run-1'))).toEqual({ ...run, view: 'logs' })
  })

  it('opens a run whose link names only the run, as a capri://run link does', () => {
    expect(routeOf(runOnlyHref('run-1'))).toEqual({ section: 'task', view: 'run', runId: 'run-1' })
    cleanup()
    expect(routeOf(runOnlyHref('run/1'))).toEqual({
      section: 'task',
      view: 'run',
      runId: 'run/1',
    })
  })

  it('keeps the task page and its edit form apart from a run', () => {
    expect(routeOf('#/tasks/task-1')).toEqual({ section: 'task', view: 'detail', id: 'task-1' })
    cleanup()
    expect(routeOf('#/tasks/task-1/edit')).toEqual({ section: 'task', view: 'edit', id: 'task-1' })
  })

  it('falls back to a new task for a hash whose percent-escape is malformed', () => {
    for (const hash of [
      '#/tasks/%E0%A4%A',
      '#/tasks/task%',
      '#/chats/%',
      '#/runs/%ZZ',
      '#/tasks/%E0%A4%A/edit',
      '#/tasks/%E0%A4%A/runs/run-1',
      '#/tasks/task-1/runs/%E0%A4%A',
      '#/settings/secrets/%E0%A4%A/edit',
    ]) {
      expect(() => routeOf(hash)).not.toThrow()
      expect(routeOf(hash)).toEqual({ section: 'task', view: 'new' })
      cleanup()
    }
  })

  it('decodes the ids in the link', () => {
    expect(routeOf(runHref('task/1', 'run/1'))).toEqual({
      section: 'task',
      view: 'run',
      id: 'task/1',
      runId: 'run/1',
    })
  })
})
