import { useSyncExternalStore } from 'react'
import type { ChatEvent } from '@/api'
import { errorMessage } from '@/lib/errors'

/** A reply that's streaming, or that ended but isn't in the loaded chat yet */
export interface LiveReply {
  message: string
  content: string
  steps: string[]
  error: string | null
  done: boolean
  /** How many messages the chat had before. The reply is in a chat that has more. */
  after: number
}

const replies = new Map<string, LiveReply>()
const listeners = new Set<() => void>()

function update(chatId: string, change: Partial<LiveReply>) {
  const reply = replies.get(chatId)
  if (!reply) return
  replies.set(chatId, { ...reply, ...change })
  listeners.forEach((listener) => listener())
}

/**
 * Reads the first event, so request errors are thrown, and returns the chat's ID. The
 * rest is read in the background, also after the chat's page closes.
 */
export async function startReply(events: AsyncGenerator<ChatEvent>, message: string, after: number) {
  const first = await events.next()
  if (first.done) throw new Error('No reply')
  const chatId = first.value.chat_id
  replies.set(chatId, { message, content: '', steps: [], error: null, done: false, after })
  listeners.forEach((listener) => listener())
  void (async () => {
    try {
      for await (const event of events) {
        const reply = replies.get(chatId)!
        if ('error' in event) {
          update(chatId, { error: event.error.message })
          continue
        }
        const { content, step } = event.choices[0].delta
        if (content) update(chatId, { content: reply.content + content })
        if (step) update(chatId, { steps: [...reply.steps, step] })
      }
    } catch (e) {
      update(chatId, { error: errorMessage(e) })
    } finally {
      update(chatId, { done: true })
    }
  })()
  return chatId
}

export function clearReply(chatId: string) {
  if (replies.delete(chatId)) listeners.forEach((listener) => listener())
}

function subscribe(listener: () => void) {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useLiveReply(chatId: string): LiveReply | undefined {
  return useSyncExternalStore(subscribe, () => replies.get(chatId))
}
