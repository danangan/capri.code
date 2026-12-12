// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { RepoMultiSelect } from './RepoMultiSelect'

const usePollingMock = vi.fn()

vi.mock('@/hooks/usePolling', () => ({
  usePolling: (...args: unknown[]) => usePollingMock(...args),
}))

vi.mock('./SettingsLink', () => ({
  SettingsLink: () => <a href="/settings">Open settings</a>,
}))

describe('RepoMultiSelect', () => {
  afterEach(() => {
    cleanup()
    usePollingMock.mockReset()
  })

  it('shows guidance when no repositories are available', () => {
    usePollingMock.mockReturnValue({ data: [], error: null, refresh: vi.fn() })

    render(<RepoMultiSelect value={[]} onChange={() => {}} />)

    expect(screen.getByRole('combobox', { name: 'Repositories' })).toBeDisabled()
    expect(screen.getByText(/No repositories found for this GitHub account/i)).toBeInTheDocument()
  })

  it('shows GitHub setup message when GitHub is not configured', () => {
    usePollingMock.mockReturnValue({
      data: null,
      error: 'Set up GitHub in settings to list repositories.',
      refresh: vi.fn(),
    })

    render(<RepoMultiSelect value={[]} onChange={() => {}} />)

    expect(screen.getByText(/Connect GitHub to choose repositories/i)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open settings' })).toBeInTheDocument()
  })

  it('shows retryable error for other failures', () => {
    const refresh = vi.fn()
    usePollingMock.mockReturnValue({ data: null, error: 'network down', refresh })

    render(<RepoMultiSelect value={[]} onChange={() => {}} />)

    expect(screen.getByRole('alert')).toHaveTextContent('network down')
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(refresh).toHaveBeenCalled()
  })
})
