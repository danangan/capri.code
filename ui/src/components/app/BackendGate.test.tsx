// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { act, cleanup, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { BackendGate } from './BackendGate'

const { checkHealth } = vi.hoisted(() => ({ checkHealth: vi.fn() }))
vi.mock('@/api', () => ({ checkHealth }))

async function advance(ms: number) {
  await act(() => vi.advanceTimersByTimeAsync(ms))
}

describe('BackendGate', () => {
  beforeEach(() => vi.useFakeTimers())
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    vi.useRealTimers()
  })

  it('waits for the LLM gateway after the API answers', async () => {
    checkHealth
      .mockRejectedValueOnce(new Error('not ready'))
      .mockResolvedValueOnce({ version: null, llm_gateway: false })
      .mockResolvedValue({ version: null, llm_gateway: true })
    render(<BackendGate>app</BackendGate>)

    await advance(0)
    expect(screen.getByRole('status')).toHaveTextContent('Starting up')
    await advance(500)
    expect(screen.queryByText('app')).toBeNull()
    await advance(500)
    expect(screen.getByText('app')).toBeInTheDocument()
  })

  it('stops waiting for a gateway that never starts', async () => {
    checkHealth.mockResolvedValue({ version: null, llm_gateway: false })
    render(<BackendGate>app</BackendGate>)

    await advance(14_000)
    expect(screen.queryByText('app')).toBeNull()
    await advance(2_000)
    expect(screen.getByText('app')).toBeInTheDocument()
  })
})
