import { describe, expect, it } from 'vitest'
import { instructionPreview, isLongInstruction, PREVIEW_CHARS, PREVIEW_LINES } from './instruction'

const lines = (count: number) => Array.from({ length: count }, (_, i) => `Step ${i + 1}`).join('\n')

describe('isLongInstruction', () => {
  it('keeps a short instruction as it is', () => {
    expect(isLongInstruction('Sum two numbers')).toBe(false)
    expect(isLongInstruction('')).toBe(false)
    expect(isLongInstruction(lines(PREVIEW_LINES))).toBe(false)
  })

  it('ignores a trailing newline, which adds no line to read', () => {
    expect(isLongInstruction(`${lines(PREVIEW_LINES)}\n`)).toBe(false)
  })

  it('cuts one with more lines than the preview shows', () => {
    expect(isLongInstruction(lines(PREVIEW_LINES + 1))).toBe(true)
  })

  it('cuts one long line that would still crowd the page', () => {
    expect(isLongInstruction('a'.repeat(PREVIEW_CHARS))).toBe(false)
    expect(isLongInstruction('a'.repeat(PREVIEW_CHARS + 1))).toBe(true)
  })
})

describe('instructionPreview', () => {
  it('shows the first lines and drops the rest', () => {
    const preview = instructionPreview(lines(20))
    expect(preview).toContain('Step 1')
    expect(preview).toContain(`Step ${PREVIEW_LINES}`)
    expect(preview).not.toContain(`Step ${PREVIEW_LINES + 1}`)
    expect(preview.endsWith('…')).toBe(true)
  })

  it('cuts a long line at a word', () => {
    const preview = instructionPreview('word '.repeat(200))
    expect(preview.length).toBeLessThanOrEqual(PREVIEW_CHARS + 1)
    expect(preview.endsWith('…')).toBe(true)
    expect(preview).not.toMatch(/wor…$/)
  })

  it('still cuts a line with no word to break at', () => {
    expect(instructionPreview('a'.repeat(1000))).toBe(`${'a'.repeat(PREVIEW_CHARS)}…`)
  })
})
