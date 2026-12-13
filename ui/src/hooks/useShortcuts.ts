import { useEffect, useRef } from 'react'

/** Keys pressed with ⌘, or Ctrl in the browser during development, mapped to what they do.
 * A key is the lower-case `KeyboardEvent.key`, prefixed with `shift+` when Shift is held. */
export function useShortcuts(shortcuts: Record<string, () => void>) {
  const current = useRef(shortcuts)
  current.current = shortcuts

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (!(e.metaKey || e.ctrlKey) || e.altKey) return
      const action = current.current[`${e.shiftKey ? 'shift+' : ''}${e.key.toLowerCase()}`]
      if (!action) return
      e.preventDefault()
      action()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
}
