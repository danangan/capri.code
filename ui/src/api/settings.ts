import { request } from './client'

export interface ModelList {
  /** null when the LLM server can't be used */
  default: string | null
  models: string[]
  error: string | null
  problem: 'not_configured' | 'unreachable' | null
}

export interface Repository {
  full_name: string
  default_branch: string
}

// The API never returns the saved API key
export interface LLMConfig {
  api_url: string
}

// Present once a token is saved, which the API never returns
export interface GitHubConfig {
  /** The task, run or chat id lines in a pull request signature, on by default */
  signature_ids: boolean
}

export interface GitHubConfigUpdate {
  api_token?: string
  signature_ids?: boolean
}

export interface SandboxConfig {
  enabled: boolean
}

export interface UpdaterConfig {
  enabled: boolean
  /** When the last daily check started, or null if none has run. */
  last_checked_at: string | null
}

export interface AgentConfig {
  /** Preselected for new chats and tasks while the LLM server lists it */
  default_model: string | null
  /** Tokens, by model ID. Takes the place of what the LLM server reports. */
  context_windows: Record<string, number>
}

export interface WorkerConfig {
  /** How many task runs happen at once, from 1 to 5 */
  max_concurrent_runs: number
}

export interface QuitWarningConfig {
  /** The warning before quitting with work running was turned off for good */
  disabled: boolean
}

export interface ContextWindows {
  /** What the LLM server reports, in tokens. The key "*" applies to every model. */
  detected: Record<string, number>
  /** For a model with neither a setting nor a reported window */
  default: number
}

export interface UserConfig {
  llm: LLMConfig | null
  github: GitHubConfig | null
  sandbox: SandboxConfig
  agent: AgentConfig
  worker: WorkerConfig
  updater: UpdaterConfig
  quit_warning: QuitWarningConfig
}

export const getConfig = () => request<UserConfig>('/config')

export const updateLLMConfig = (config: LLMConfig & { api_key?: string }) =>
  request<void>('/config/llm', { method: 'PUT', body: JSON.stringify(config) })

export const updateGitHubConfig = (config: GitHubConfigUpdate) =>
  request<void>('/config/github', { method: 'PUT', body: JSON.stringify(config) })

export const updateSandboxConfig = (config: SandboxConfig) =>
  request<void>('/config/sandbox', { method: 'PUT', body: JSON.stringify(config) })

export const updateUpdaterConfig = (config: { enabled: boolean }) =>
  request<void>('/config/updater', { method: 'PUT', body: JSON.stringify(config) })

/** Claims one daily check, including when it fails. */
export const claimUpdaterCheck = () =>
  request<{ check: boolean }>('/config/updater/check', { method: 'POST' })

export const updateAgentConfig = (config: AgentConfig) =>
  request<void>('/config/agent', { method: 'PUT', body: JSON.stringify(config) })

export const updateWorkerConfig = (config: WorkerConfig) =>
  request<void>('/config/worker', { method: 'PUT', body: JSON.stringify(config) })

export const updateQuitWarningConfig = (config: QuitWarningConfig) =>
  request<void>('/config/quit-warning', { method: 'PUT', body: JSON.stringify(config) })

export const listModels = () => request<ModelList>('/models')

export const getContextWindows = () => request<ContextWindows>('/models/context-windows')

export const listRepos = () => request<Repository[]>('/repos')
