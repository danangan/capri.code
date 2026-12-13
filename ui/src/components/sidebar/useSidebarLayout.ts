import { useCallback, useState } from 'react'

const WIDTH_KEY = 'capri.sidebar.width'
const HIDDEN_KEY = 'capri.sidebar.hidden'
export const DEFAULT_WIDTH = 260
export const MIN_WIDTH = 200
export const MAX_WIDTH = 420

const clamp = (width: number) => Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, Math.round(width)))

function read(key: string) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value)
  } catch {
    // Private browsing can refuse storage; the layout still changes until a reload
  }
}

/** The wide window's sidebar: its width, and whether it's hidden, kept across reloads. */
export function useSidebarLayout() {
  const [width, setWidthState] = useState(() => clamp(Number(read(WIDTH_KEY)) || DEFAULT_WIDTH))
  const [hidden, setHiddenState] = useState(() => read(HIDDEN_KEY) === 'true')

  const setWidth = useCallback((next: number) => {
    const value = clamp(next)
    setWidthState(value)
    write(WIDTH_KEY, String(value))
  }, [])

  const setHidden = useCallback((next: boolean) => {
    setHiddenState(next)
    write(HIDDEN_KEY, String(next))
  }, [])

  return { width, setWidth, hidden, setHidden }
}
