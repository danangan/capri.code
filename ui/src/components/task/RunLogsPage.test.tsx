// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RunLogsPage } from './RunLogsPage'

const { getRunLogs } = vi.hoisted(() => ({
  getRunLogs: vi.fn(),
}))

vi.mock('@/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api')>()),
  getRunLogs,
}))

const runningRun = {
  id: 'run-1',
  task: { id: 'task-1', title: 'Job' },
  status: 'running' as const,
  started_at: '2026-12-10T09:00:00Z',
  finished_at: null,
}

const finishedRun = {
  ...runningRun,
  status: 'success' as const,
  finished_at: '2026-12-10T09:02:00Z',
}

const logs = [{ seq: 1, log: { type: 'human', content: 'hello' } }]

async function flush() {
  await act(async () => { await Promise.resolve() })
  await act(async () => { await Promise.resolve() })
}

describe('RunLogsPage', () => {
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.clearAllMocks()
  })

  it('lets a running run pause and resume log updates', async () => {
    vi.useFakeTimers()
    getRunLogs.mockResolvedValue({ items: logs, total: 1, run: runningRun })
    render(<RunLogsPage taskId="task-1" runId="run-1" />)
    await flush()

    expect(screen.getByText('Updating live')).toBeInTheDocument()
    const pause = screen.getByRole('button', { name: 'Pause log updates' })
    expect(pause).toHaveAttribute('aria-pressed', 'false')

    fireEvent.click(pause)
    await flush()
    expect(screen.getByRole('button', { name: 'Resume log updates' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByText('Updates paused')).toBeInTheDocument()
    const callsAfterPause = getRunLogs.mock.calls.length

    await act(async () => { await vi.advanceTimersByTimeAsync(9000) })
    expect(getRunLogs.mock.calls.length).toBe(callsAfterPause)

    fireEvent.click(screen.getByRole('button', { name: 'Resume log updates' }))
    await flush()
    expect(getRunLogs.mock.calls.length).toBeGreaterThan(callsAfterPause)
    expect(screen.getByText('Updating live')).toBeInTheDocument()
  })

  it('does not show pause control for a finished run', async () => {
    getRunLogs.mockResolvedValue({ items: logs, total: 1, run: finishedRun })
    render(<RunLogsPage taskId="task-1" runId="run-1" />)
    await flush()

    expect(screen.getByText('Success')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Pause log updates' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Resume log updates' })).not.toBeInTheDocument()
    expect(screen.queryByText('Updating live')).not.toBeInTheDocument()
  })

  it('shows pause/resume and expand/collapse controls in one row for an unfinished run with logs', async () => {
    getRunLogs.mockResolvedValue({ items: logs, total: 1, run: runningRun })
    render(<RunLogsPage taskId="task-1" runId="run-1" />)
    await flush()

    const pause = screen.getByRole('button', { name: 'Pause log updates' })
    const expand = screen.getByRole('button', { name: 'Expand all' })
    const collapse = screen.getByRole('button', { name: 'Collapse all' })

    // All log-view controls share a single row container.
    expect(pause.parentElement).toBe(expand.parentElement)
    expect(expand.parentElement).toBe(collapse.parentElement)
  })

  it('shows expand/collapse controls for a finished run with logs', async () => {
    getRunLogs.mockResolvedValue({ items: logs, total: 1, run: finishedRun })
    render(<RunLogsPage taskId="task-1" runId="run-1" />)
    await flush()

    expect(screen.getByRole('button', { name: 'Expand all' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Collapse all' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Pause log updates' })).not.toBeInTheDocument()
  })
})
