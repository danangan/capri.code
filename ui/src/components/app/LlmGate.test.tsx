// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { LlmGate } from './LlmGate'

const { getConfig, listModels } = vi.hoisted(() => ({
  getConfig: vi.fn(),
  listModels: vi.fn(),
}))

vi.mock('@/api', () => ({
  getConfig,
  listModels,
}))

describe('LlmGate', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('passes model refresh errors to children while keeping loaded models', async () => {
    getConfig.mockResolvedValue({ providers: [{ name: 'local', api_url: 'http://localhost:11434/v1' }] })
    listModels
      .mockResolvedValueOnce({
        default: 'local/m1',
        models: ['local/m1', 'local/m2'],
        provider_errors: {},
        problem: null,
        error: null,
      })
      .mockRejectedValueOnce(new Error('network down'))

    const child = vi.fn((models, refresh, modelsError) => (
      <div>
        <div data-testid="model">{models?.default ?? 'none'}</div>
        <div data-testid="error">{modelsError ?? ''}</div>
        <button onClick={() => void refresh()}>refresh</button>
      </div>
    ))

    render(<LlmGate title="New chat">{child}</LlmGate>)

    expect(await screen.findByTestId('model')).toHaveTextContent('m1')
    expect(screen.getByTestId('error')).toHaveTextContent('')

    fireEvent.click(screen.getByRole('button', { name: 'refresh' }))

    expect(await screen.findByTestId('error')).toHaveTextContent('network down')
    // Loaded models remain available (no blocking gate takeover).
    expect(screen.getByTestId('model')).toHaveTextContent('m1')
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
