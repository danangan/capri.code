// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { UpdaterSettings } from './UpdaterSettings'
import { setUpdatesEnabled } from '@/components/app/updater'

const { updateUpdaterConfig, onSaved } = vi.hoisted(() => ({
  updateUpdaterConfig: vi.fn(async () => {}),
  onSaved: vi.fn(async () => {}),
}))

vi.mock('@/api', () => ({ updateUpdaterConfig }))
vi.mock('@/components/app/updater', () => ({ setUpdatesEnabled: vi.fn() }))

describe('UpdaterSettings', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('defaults to enabled and persists disabling automatic checks', async () => {
    render(
      <UpdaterSettings
        saved={{ enabled: true, last_checked_at: null }}
        onSaved={onSaved}
      />,
    )
    const checkbox = screen.getByRole('checkbox', {
      name: 'Check for updates automatically',
    })
    expect(checkbox).toBeChecked()
    fireEvent.click(checkbox)
    expect(checkbox).not.toBeChecked()
    fireEvent.click(screen.getByRole('button', { name: 'Save Updates' }))

    await waitFor(() =>
      expect(updateUpdaterConfig).toHaveBeenCalledWith({ enabled: false }),
    )
    expect(onSaved).toHaveBeenCalledOnce()
    expect(setUpdatesEnabled).toHaveBeenCalledWith(false)
  })
})
