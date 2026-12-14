import { request, streamEvents } from './client'
import { type Filters, type Page, bulkDelete, pageQuery } from './shared'

export type ReplyStatus = 'pending' | 'running' | 'cancelling' | 'success' | 'failed' | 'cancelled' | 'interrupted'

export interface ChatMessage {
  id: number
  role: 'user' | 'assistant'
  content: string
  status: ReplyStatus
  steps: string[]
  created_at: string
}

export interface ChatSummary {
  id: string
  title: string
  repo: string | null
  updated_at: string
  pinned: boolean
  pinned_at: string | null
  /** The start of its latest message. */
  preview: string | null
}

export interface Chat extends ChatSummary {
  base_branch: string | null
  repos: string[]
  model: string
  created_at: string
  messages: ChatMessage[]
  /** Every model call of its replies and title */
  input_tokens: number
  output_tokens: number
  /** The conversation's size at the last model call, 0 if the LLM provider didn't report it */
  context_tokens: number
  /** The model's */
  context_window: number
}

export interface ChatRequest {
  message: string
  repo?: string
  repos?: string[]
  base_branch?: string
  model: string
}

export interface ToolConfirmation {
  id: string
  tool: string
  args: Record<string, unknown>
}

/** An OpenAI chat.completion.chunk, with the chat's ID. A step is a tool call. */
export interface ChatChunk {
  chat_id: string
  choices: { delta: { role?: string; content?: string; step?: string; confirmation?: ToolConfirmation }; finish_reason: string | null }[]
}

export interface ChatError {
  chat_id: string
  error: { message: string }
}

export type ChatEvent = ChatChunk | ChatError

const chatPath = (id: string) => `/chats/${encodeURIComponent(id)}`

/** Streams the reply to the chat's first message. */
export const createChat = (chat: ChatRequest, signal?: AbortSignal) =>
  streamEvents<ChatEvent>('/chats', chat, signal)

/** Filters: search and has_repo. */
export const listChats = (limit: number, offset: number, filters: Filters = {}) =>
  request<Page<ChatSummary>>(`/chats?${pageQuery(limit, offset, filters)}`)

export const getChat = (id: string) => request<Chat>(chatPath(id))

export const pinChat = (id: string) => request<Chat>(`${chatPath(id)}/pin`, { method: 'POST' })

export const unpinChat = (id: string) => request<Chat>(`${chatPath(id)}/unpin`, { method: 'POST' })

export const updateChatModel = (id: string, model: string) =>
  request<Chat>(`${chatPath(id)}/model?model=${encodeURIComponent(model)}`, { method: 'PATCH' })

export const updateChatRepos = (id: string, repos: string[], base_branch?: string) =>
  request<Chat>(`${chatPath(id)}/repos`, { method: 'PATCH', body: JSON.stringify({ repos, base_branch }) })

export const renameChat = (id: string, title: string) =>
  request<Chat>(`${chatPath(id)}/title`, { method: 'PATCH', body: JSON.stringify({ title }) })

/** Streams the reply. */
export const sendMessage = (id: string, message: string, signal?: AbortSignal) =>
  streamEvents<ChatEvent>(`${chatPath(id)}/messages`, { message }, signal)

export const deleteChat = (id: string) => request<void>(chatPath(id), { method: 'DELETE' })

export const deleteChats = (ids: string[]) => bulkDelete('/chats', ids)

export const confirmTool = (chatId: string, confirmationId: string, confirmed: boolean) =>
  request<void>(`${chatPath(chatId)}/confirmations/${encodeURIComponent(confirmationId)}`, {
    method: 'POST',
    body: JSON.stringify({ confirmed }),
  })
