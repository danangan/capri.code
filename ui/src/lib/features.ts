import features from '@features'

/** Features missing from feature.json are on. */
export function isEnabled(feature: string): boolean {
  return (features as Record<string, boolean>)[feature] ?? true
}

export const isIntegrationEnabled = (id: string) => isEnabled(`integration_${id}`)
