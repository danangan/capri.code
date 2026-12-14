import type { ProviderType } from '@/api'

export interface ProviderTypeOption {
  value: ProviderType
  label: string
  /** Suggested for a new provider of this type */
  name: string
  apiUrl: string
}

/** In the order the form offers them. Each is reached through its OpenAI-compatible API. */
export const PROVIDER_TYPES: ProviderTypeOption[] = [
  { value: 'opencode-go', label: 'OpenCode Go', name: 'opencode-go', apiUrl: 'https://opencode.ai/inference/go/v1' },
  { value: 'anthropic', label: 'Anthropic', name: 'anthropic', apiUrl: 'https://api.anthropic.com/v1' },
  { value: 'openai', label: 'OpenAI-compatible endpoint', name: '', apiUrl: 'https://api.openai.com/v1' },
]

export const DEFAULT_PROVIDER_TYPE: ProviderType = 'openai'

export function providerType(value: ProviderType): ProviderTypeOption {
  return PROVIDER_TYPES.find((option) => option.value === value) ?? PROVIDER_TYPES[PROVIDER_TYPES.length - 1]
}

/** The draft's name and URL for another type. A value the user typed is kept; one the
 *  previous type suggested is replaced. */
export function switchProviderType(
  draft: { type: ProviderType; name: string; apiUrl: string },
  next: ProviderType,
): { type: ProviderType; name: string; apiUrl: string } {
  const before = providerType(draft.type)
  const after = providerType(next)
  const suggested = (value: string, previous: string) => value.trim() === '' || value === previous
  return {
    type: next,
    name: suggested(draft.name, before.name) ? after.name : draft.name,
    apiUrl: suggested(draft.apiUrl, before.apiUrl) ? after.apiUrl : draft.apiUrl,
  }
}
