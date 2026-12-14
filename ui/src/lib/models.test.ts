import { describe, expect, it } from 'vitest'
import { modelName, modelOptions } from './models'

describe('modelName', () => {
  it('leaves out the provider', () => {
    expect(modelName('opencode/iceman')).toBe('iceman')
  })

  it('keeps the rest of an id that has its own slash', () => {
    expect(modelName('openrouter/anthropic/claude')).toBe('anthropic/claude')
  })

  it('keeps an id without a provider', () => {
    expect(modelName('gpt-5')).toBe('gpt-5')
  })
})

describe('modelOptions', () => {
  it('groups by provider, labels with the name, and keeps the full id as the value', () => {
    expect(modelOptions(['opencode/iceman', 'anthropic/claude-opus-5-5'], (id) => (id === 'opencode/iceman' ? ' (default)' : ''))).toEqual([
      { value: 'anthropic/claude-opus-5-5', label: 'claude-opus-5-5', group: 'anthropic' },
      { value: 'opencode/iceman', label: 'iceman (default)', group: 'opencode' },
    ])
  })

  it('orders providers by name, ignoring case, and keeps each provider\'s own model order', () => {
    const ids = ['zen/b', 'Local/z', 'zen/a', 'bare', 'anthropic/new', 'Local/a', 'anthropic/old']
    expect(modelOptions(ids).map((option) => option.value)).toEqual([
      'anthropic/new',
      'anthropic/old',
      'Local/z',
      'Local/a',
      'zen/b',
      'zen/a',
      'bare',
    ])
  })
})
