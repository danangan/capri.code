// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { GitHubSettings } from './GitHubSettings'

const { updateGitHubConfig, onSaved } = vi.hoisted(() => ({
  updateGitHubConfig: vi.fn(async () => {}),
  onSaved: vi.fn(async () => {}),
}))

vi.mock('@/api', () => ({ updateGitHubConfig }))

const TOKEN = 'token'

describe('GitHubSettings', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('names the task, run or chat in a pull request by default', async () => {
    render(<GitHubSettings saved={{ signature_ids: true }} onSaved={onSaved} />)
    const checkbox = screen.getByRole('checkbox', {
      name: 'Task/Chat info in Pull Request',
    })
    expect(checkbox).toBeChecked()

    fireEvent.change(screen.getByLabelText('Personal access token'), {
      target: { value: TOKEN },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Save GitHub' }))

    await waitFor(() =>
      expect(updateGitHubConfig).toHaveBeenCalledWith({ api_token: TOKEN, signature_ids: true }),
    )
    expect(onSaved).toHaveBeenCalledOnce()
  })

  it('turns the id lines off and keeps the saved token', async () => {
    render(<GitHubSettings saved={{ signature_ids: true }} onSaved={onSaved} />)
    const checkbox = screen.getByRole('checkbox', {
      name: 'Task/Chat info in Pull Request',
    })

    fireEvent.click(checkbox)
    expect(checkbox).not.toBeChecked()
    fireEvent.click(screen.getByRole('button', { name: 'Save GitHub' }))

    await waitFor(() =>
      expect(updateGitHubConfig).toHaveBeenCalledWith({
        api_token: undefined,
        signature_ids: false,
      }),
    )
  })

  it('reads a saved choice as off', () => {
    render(<GitHubSettings saved={{ signature_ids: false }} onSaved={onSaved} />)
    expect(
      screen.getByRole('checkbox', { name: 'Task/Chat info in Pull Request' }),
    ).not.toBeChecked()
  })
})
