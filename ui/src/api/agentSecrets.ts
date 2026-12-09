import { request } from './client'

/** The API never returns its value. */
export interface AgentSecret {
  id: string
  /** An environment variable's name, such as `OPENAI_API_KEY`. */
  name: string
  description: string
  created_at: string
  updated_at: string
}

export interface NewAgentSecret {
  name: string
  description: string
  value: string
}

/** Without a value, the saved one is kept. */
export interface AgentSecretUpdate {
  name: string
  description: string
  value?: string
}

export const listAgentSecrets = () => request<AgentSecret[]>('/secrets')

export const createAgentSecret = (secret: NewAgentSecret) =>
  request<AgentSecret>('/secrets', { method: 'POST', body: JSON.stringify(secret) })

export const updateAgentSecret = (id: string, secret: AgentSecretUpdate) =>
  request<AgentSecret>(`/secrets/${encodeURIComponent(id)}`, {
    method: 'PUT',
    body: JSON.stringify(secret),
  })

export const deleteAgentSecret = (id: string) =>
  request<void>(`/secrets/${encodeURIComponent(id)}`, { method: 'DELETE' })
