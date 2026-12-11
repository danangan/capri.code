// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RunPage } from './RunPage'

const { getRun, getRunLogs, getLatestRunLog } = vi.hoisted(() => ({
  getRun: vi.fn(),
  getRunLogs: vi.fn(async () => ({ items: [], total: 0, run: { status: 'failed' } })),
  getLatestRunLog: vi.fn(async () => null),
}))

vi.mock('@/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api')>()),
  getRun,
  getRunLogs,
  getLatestRunLog,
}))

const run = {
  id: 'run-1',
  model: 'a-model',
  status: 'failed' as const,
  result: 'The agent gave up',
  pr_url: null,
  results: [],
  started_at: '2026-12-10T09:00:00Z',
  finished_at: '2026-12-10T09:02:30Z',
  input_tokens: 1500,
  output_tokens: 200,
  context_tokens: 1700,
  context_window: 200000,
  task: { id: 'task-1', title: 'Sum job', instruction: 'Sum two numbers' },
}

describe('RunPage', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('shows the run on its own, with the task it belongs to and a link to its logs', async () => {
    getRun.mockResolvedValue(run)
    render(<RunPage runId="run-1" />)

    // The run's facts, which the task page's run rows show too
    expect(await screen.findByText('a-model')).toBeInTheDocument()
    expect(screen.getByText('run-1')).toBeInTheDocument()
    expect(screen.getByText(/1\.5k in/)).toBeInTheDocument()
    expect(screen.getByText(/2m 30s/)).toBeInTheDocument()
    expect(screen.getAllByText('Failed').length).toBeGreaterThan(0)

    // Its error, without opening the task page first
    expect(screen.getByText('The agent gave up')).toBeInTheDocument()

    // The task it belongs to, and its logs page, are one link away
    expect(screen.getByRole('link', { name: 'Sum job' })).toHaveAttribute('href', '#/tasks/task-1')
    expect(screen.getByRole('link', { name: 'Back to task' })).toHaveAttribute('href', '#/tasks/task-1')
    expect(screen.getByRole('link', { name: 'See logs' })).toHaveAttribute(
      'href',
      '#/tasks/task-1/runs/run-1/logs',
    )
    expect(getRun).toHaveBeenCalledWith('run-1')
    // The run page no longer renders a logs preview; logs live on their own page.
    expect(getRunLogs).not.toHaveBeenCalled()
  })

  it('says so when the run does not exist', async () => {
    getRun.mockRejectedValue(new Error('Run not found'))
    render(<RunPage runId="missing" />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Run not found')
  })
})
