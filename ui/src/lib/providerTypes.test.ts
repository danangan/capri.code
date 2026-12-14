import { describe, expect, it } from 'vitest'
import { switchProviderType } from './providerTypes'

describe('switchProviderType', () => {
  it('fills the name and URL the type suggests', () => {
    expect(switchProviderType({ type: 'openai', name: '', apiUrl: 'https://api.openai.com/v1' }, 'anthropic')).toEqual({
      type: 'anthropic',
      name: 'anthropic',
      apiUrl: 'https://api.anthropic.com/v1',
    })
  })

  it('replaces a suggestion when the type changes again', () => {
    const anthropic = switchProviderType({ type: 'openai', name: '', apiUrl: '' }, 'anthropic')
    expect(switchProviderType(anthropic, 'opencode-go')).toEqual({
      type: 'opencode-go',
      name: 'opencode-go',
      apiUrl: 'https://opencode.ai/inference/go/v1',
    })
  })

  it('keeps what the user typed', () => {
    expect(switchProviderType({ type: 'openai', name: 'work', apiUrl: 'https://llm.example.com/v1' }, 'anthropic')).toEqual({
      type: 'anthropic',
      name: 'work',
      apiUrl: 'https://llm.example.com/v1',
    })
  })
})
