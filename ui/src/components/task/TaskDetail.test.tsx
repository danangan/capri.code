// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { TaskDetail } from './TaskDetail'

const { getTask, getTaskTokens, listModels, listRuns } = vi.hoisted(() => ({
  getTask: vi.fn(),
  getTaskTokens: vi.fn(async () => ({ input_tokens: 0, output_tokens: 0 })),
  listModels: vi.fn(async () => ({ default: 'a-model', models: [] })),
  listRuns: vi.fn(async () => ({ items: [], total: 0 })),
}))

vi.mock('@/api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/api')>()),
  getTask,
  getTaskTokens,
  listModels,
  listRuns,
}))

// RunList has its own polling/fetch behavior; stub it to keep this test focused on TaskDetail.
vi.mock('./RunList', () => ({
  RunList: ({ polling }: { polling: boolean }) => <div data-testid="run-list" data-polling={String(polling)} />,
}))

const baseTask = {
  id: 'task-1',
  title: 'Sum job',
  instruction: 'Sum two numbers',
  repos: [],
  system_prompt: '',
  model: 'a-model',
  timeout_minutes: 30,
  status: 'success' as const,
  pinned: false,
  disabled: false,
  schedule: null,
  timezone: 'UTC',
  next_run_at: null,
  created_at: '2026-12-10T09:00:00Z',
  updated_at: '2026-12-10T09:02:30Z',
}

describe('TaskDetail', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.clearAllMocks()
  })

  it('stops polling the task after it is no longer active', async () => {
    getTask.mockResolvedValue({ ...baseTask, status: 'success' })
    const onChanged = vi.fn()
    const onDeleted = vi.fn()

    render(<TaskDetail id="task-1" onChanged={onChanged} onDeleted={onDeleted} />)

    expect(await screen.findByText('Sum job')).toBeInTheDocument()
    expect(screen.getByTestId('run-list')).toHaveAttribute('data-polling', 'false')

    // Let the stop-transition effect settle (usePolling refreshes once when interval becomes null).
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    const callsAfterSettled = getTask.mock.calls.length
    expect(callsAfterSettled).toBeGreaterThanOrEqual(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(9000)
    })

    // No ongoing 3s polling after a finished status.
    expect(getTask).toHaveBeenCalledTimes(callsAfterSettled)
  })

  it('keeps polling while the task is active', async () => {
    getTask.mockResolvedValue({ ...baseTask, status: 'running' })
    const onChanged = vi.fn()
    const onDeleted = vi.fn()

    render(<TaskDetail id="task-1" onChanged={onChanged} onDeleted={onDeleted} />)

    expect(await screen.findByText('Sum job')).toBeInTheDocument()
    expect(screen.getByTestId('run-list')).toHaveAttribute('data-polling', 'true')
    const callsAfterMount = getTask.mock.calls.length

    await act(async () => {
      await vi.advanceTimersByTimeAsync(7000)
    })

    expect(getTask.mock.calls.length).toBeGreaterThan(callsAfterMount)
  })
})
