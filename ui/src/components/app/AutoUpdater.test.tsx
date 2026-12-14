// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { AutoUpdater } from './AutoUpdater'
import { resetLaunchCheckForTest, setUpdatesEnabled } from './updater'

const { availableUpdate, checkHealth, claimUpdaterCheck, check, relaunch, listen, listeners } =
  vi.hoisted(() => {
    const listeners: Record<string, () => void> = {}
    return {
      listeners,
      listen: vi.fn(async (event: string, handler: () => void) => {
        listeners[event] = handler
        return () => {}
      }),
      availableUpdate: {
        version: '1.2.3',
        close: vi.fn(async () => {}),
        downloadAndInstall: vi.fn(async () => {}),
      },
      checkHealth: vi.fn(),
      claimUpdaterCheck: vi.fn(),
      check: vi.fn(),
      relaunch: vi.fn(async () => {}),
    }
  })

vi.mock('@/api', () => ({ checkHealth, claimUpdaterCheck }))
vi.mock('@tauri-apps/plugin-updater', () => ({ check }))
vi.mock('@tauri-apps/plugin-process', () => ({ relaunch }))
vi.mock('@tauri-apps/api/event', () => ({ listen }))

describe('AutoUpdater', () => {
  afterEach(() => {
    cleanup()
    resetLaunchCheckForTest()
    setUpdatesEnabled(true)
    vi.clearAllMocks()
  })

  it('checks once and offers update now, not now and next time', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: true })
    check.mockResolvedValue(availableUpdate)
    render(<AutoUpdater />)

    expect(await screen.findByText('A newer version of Capri is available')).toBeVisible()
    expect(screen.getByText((_, element) => element?.textContent?.startsWith('Version 1.2.3 is available.') ?? false)).toBeVisible()
    expect(check).toHaveBeenCalledOnce()

    fireEvent.click(screen.getByRole('button', { name: 'Not now' }))
    await waitFor(() => expect(screen.queryByText('A newer version of Capri is available')).toBeNull())
    expect(availableUpdate.close).toHaveBeenCalledOnce()
    expect(availableUpdate.downloadAndInstall).not.toHaveBeenCalled()
    expect(relaunch).not.toHaveBeenCalled()
  })

  it('updates and relaunches only after confirmation', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: true })
    check.mockResolvedValue(availableUpdate)
    render(<AutoUpdater />)

    fireEvent.click(await screen.findByRole('button', { name: 'Update now' }))
    await waitFor(() => expect(availableUpdate.downloadAndInstall).toHaveBeenCalledOnce())
    expect(relaunch).toHaveBeenCalledOnce()
  })

  it('reminds at the next scheduled check without updating', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: true })
    check.mockResolvedValue(availableUpdate)
    render(<AutoUpdater />)

    fireEvent.click(await screen.findByRole('button', { name: 'Remind me next time' }))
    await waitFor(() => expect(screen.queryByText('A newer version of Capri is available')).toBeNull())
    expect(claimUpdaterCheck).toHaveBeenCalledOnce()
    expect(availableUpdate.downloadAndInstall).not.toHaveBeenCalled()
    expect(relaunch).not.toHaveBeenCalled()
  })

  it('does not show an update found after the user disables checks', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: true })
    check.mockImplementation(async () => {
      setUpdatesEnabled(false)
      return availableUpdate
    })
    render(<AutoUpdater />)

    await waitFor(() => expect(availableUpdate.close).toHaveBeenCalledOnce())
    expect(screen.queryByText('A newer version of Capri is available')).toBeNull()
  })

  it('stops before the updater when the daily check is disabled or already claimed', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: false })
    render(<AutoUpdater />)

    await waitFor(() => expect(claimUpdaterCheck).toHaveBeenCalledOnce())
    expect(check).not.toHaveBeenCalled()
  })

  it('checks when the menu asks, even after the daily check was claimed', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: false })
    check.mockResolvedValue(availableUpdate)
    render(<AutoUpdater />)
    await waitFor(() => expect(listeners['check-for-updates']).toBeDefined())

    listeners['check-for-updates']()
    expect(await screen.findByText('A newer version of Capri is available')).toBeVisible()
    expect(check).toHaveBeenCalledOnce()
  })

  it('says so when the menu check finds nothing or fails', async () => {
    checkHealth.mockResolvedValue({ version: '1.0.0' })
    claimUpdaterCheck.mockResolvedValue({ check: false })
    check.mockResolvedValue(null)
    render(<AutoUpdater />)
    await waitFor(() => expect(listeners['check-for-updates']).toBeDefined())

    listeners['check-for-updates']()
    expect(await screen.findByText('Capri is up to date')).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'OK' }))
    await waitFor(() => expect(screen.queryByText('Capri is up to date')).toBeNull())

    check.mockRejectedValue(new Error('offline'))
    listeners['check-for-updates']()
    expect(await screen.findByText('Could not check for updates')).toBeVisible()
    expect(screen.getByText('offline')).toBeVisible()
  })
})
