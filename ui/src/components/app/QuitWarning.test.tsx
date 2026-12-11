// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { QuitWarning } from './QuitWarning'

const { invoke, listen, updateQuitWarningConfig, listeners } = vi.hoisted(() => {
  const listeners: Record<string, () => void> = {}
  return {
    listeners,
    invoke: vi.fn(async () => {}),
    listen: vi.fn(async (event: string, handler: () => void) => {
      listeners[event] = handler
      return () => {}
    }),
    updateQuitWarningConfig: vi.fn(async () => {}),
  }
})

vi.mock('@tauri-apps/api/core', () => ({ invoke }))
vi.mock('@tauri-apps/api/event', () => ({ listen }))
vi.mock('@/api', () => ({ updateQuitWarningConfig }))

/** What the shell does when something is running and the user quits. */
async function askToQuit() {
  listeners['quit-warning']()
  return screen.findByText('Quit Capri?')
}

describe('QuitWarning', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('stays hidden until the app asks', async () => {
    render(<QuitWarning />)
    await waitFor(() => expect(listen).toHaveBeenCalledWith('quit-warning', expect.any(Function)))
    expect(screen.queryByText('Quit Capri?')).toBeNull()
  })

  it('shows the warning and tells the app it is up', async () => {
    render(<QuitWarning />)
    expect(await askToQuit()).toBeVisible()
    expect(
      screen.getByText((_, element) => element?.textContent?.startsWith('Quitting the app would interrupt') ?? false),
    ).toBeVisible()
    expect(screen.getByRole('checkbox', { name: "Don't show me again" })).not.toBeChecked()
    expect(invoke).toHaveBeenCalledWith('ack_quit_warning')
  })

  it('cancelling keeps the app open and asks again next time', async () => {
    render(<QuitWarning />)
    await askToQuit()
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    await waitFor(() => expect(screen.queryByText('Quit Capri?')).toBeNull())
    expect(invoke).toHaveBeenCalledWith('cancel_quit')
    expect(invoke).not.toHaveBeenCalledWith('quit_app')
    expect(updateQuitWarningConfig).not.toHaveBeenCalled()
  })

  it('quitting closes the app without saving the preference', async () => {
    render(<QuitWarning />)
    await askToQuit()
    fireEvent.click(screen.getByRole('button', { name: 'Quit' }))

    await waitFor(() => expect(invoke).toHaveBeenCalledWith('quit_app'))
    expect(updateQuitWarningConfig).not.toHaveBeenCalled()
  })

  it('"Don\'t show me again" is saved before quitting', async () => {
    render(<QuitWarning />)
    await askToQuit()
    fireEvent.click(screen.getByRole('checkbox', { name: "Don't show me again" }))
    fireEvent.click(screen.getByRole('button', { name: 'Quit' }))

    await waitFor(() => expect(updateQuitWarningConfig).toHaveBeenCalledWith({ disabled: true }))
    expect(invoke).toHaveBeenCalledWith('quit_app')
  })

  it('"Don\'t show me again" is forgotten when the warning is dismissed', async () => {
    render(<QuitWarning />)
    await askToQuit()
    fireEvent.click(screen.getByRole('checkbox', { name: "Don't show me again" }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    await waitFor(() => expect(screen.queryByText('Quit Capri?')).toBeNull())

    await askToQuit()
    expect(screen.getByRole('checkbox', { name: "Don't show me again" })).not.toBeChecked()
  })
})
