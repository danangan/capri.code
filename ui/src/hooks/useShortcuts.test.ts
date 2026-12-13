// @vitest-environment jsdom
import { renderHook } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { useShortcuts } from './useShortcuts'

const press = (key: string, init: KeyboardEventInit = {}) =>
  window.dispatchEvent(new KeyboardEvent('keydown', { key, cancelable: true, ...init }))

describe('useShortcuts', () => {
  it('runs the action for ⌘ or Ctrl with the key, and Shift as its own key', () => {
    const k = vi.fn()
    const n = vi.fn()
    const shiftN = vi.fn()
    renderHook(() => useShortcuts({ k, n, 'shift+n': shiftN }))

    press('k', { metaKey: true })
    press('n', { ctrlKey: true })
    press('N', { metaKey: true, shiftKey: true })

    expect(k).toHaveBeenCalledOnce()
    expect(n).toHaveBeenCalledOnce()
    expect(shiftN).toHaveBeenCalledOnce()
  })

  it('ignores the key alone, and with Option', () => {
    const k = vi.fn()
    renderHook(() => useShortcuts({ k }))

    press('k')
    press('k', { metaKey: true, altKey: true })

    expect(k).not.toHaveBeenCalled()
  })
})
