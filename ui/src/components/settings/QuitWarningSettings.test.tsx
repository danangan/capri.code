// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { QuitWarningSettings } from './QuitWarningSettings'

const { updateQuitWarningConfig, onSaved } = vi.hoisted(() => ({
  updateQuitWarningConfig: vi.fn(async () => {}),
  onSaved: vi.fn(async () => {}),
}))

vi.mock('@/api', () => ({ updateQuitWarningConfig }))

describe('QuitWarningSettings', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('is on by default and saves turning it off', async () => {
    render(<QuitWarningSettings saved={{ disabled: false }} onSaved={onSaved} />)
    const checkbox = screen.getByRole('checkbox', { name: 'Warn me before quitting' })
    expect(checkbox).toBeChecked()

    fireEvent.click(checkbox)
    expect(checkbox).not.toBeChecked()
    fireEvent.click(screen.getByRole('button', { name: 'Save Quitting' }))

    await waitFor(() => expect(updateQuitWarningConfig).toHaveBeenCalledWith({ disabled: true }))
    expect(onSaved).toHaveBeenCalledOnce()
  })

  it('turns the warning back on after it was turned off in the dialog', async () => {
    render(<QuitWarningSettings saved={{ disabled: true }} onSaved={onSaved} />)
    const checkbox = screen.getByRole('checkbox', { name: 'Warn me before quitting' })
    expect(checkbox).not.toBeChecked()

    fireEvent.click(checkbox)
    fireEvent.click(screen.getByRole('button', { name: 'Save Quitting' }))

    await waitFor(() => expect(updateQuitWarningConfig).toHaveBeenCalledWith({ disabled: false }))
  })
})
