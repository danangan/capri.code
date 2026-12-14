import { describe, expect, it } from 'vitest'
import { isLlmServerError } from './llmError'

describe('isLlmServerError', () => {
  it('matches the LLM client errors', () => {
    expect(isLlmServerError('the LLM provider returned HTTP 400 for model local/m: bad')).toBe(true)
    expect(isLlmServerError('the connection to the LLM gateway failed: EOF')).toBe(true)
  })

  it("doesn't match other failures", () => {
    expect(isLlmServerError('git push failed: permission denied')).toBe(false)
  })
})
