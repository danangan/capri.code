import { request } from './client'

export type AuthMethod = 'bearer_token'

/** The API never returns its secret. */
export interface ApiIntegration {
  id: string
  name: string
  description: string
  auth_method: AuthMethod
  base_url: string
  created_at: string
  updated_at: string
}

export interface NewApiIntegration {
  name: string
  description: string
  auth_method: AuthMethod
  base_url: string
  secret: string
}

export const listApiIntegrations = () => request<ApiIntegration[]>('/api-integrations')

export const createApiIntegration = (integration: NewApiIntegration) =>
  request<ApiIntegration>('/api-integrations', { method: 'POST', body: JSON.stringify(integration) })

export const deleteApiIntegration = (id: string) =>
  request<void>(`/api-integrations/${encodeURIComponent(id)}`, { method: 'DELETE' })
