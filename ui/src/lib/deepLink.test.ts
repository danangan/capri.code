import { describe, expect, it } from 'vitest'
import { parseDeepLink } from './deepLink'

describe('parseDeepLink', () => {
  it('opens the task, run or chat a link names', () => {
    expect(parseDeepLink('capri://task/task-1')).toEqual({ kind: 'task', id: 'task-1' })
    expect(parseDeepLink('capri://run/run-1')).toEqual({ kind: 'run', id: 'run-1' })
    expect(parseDeepLink('capri://chat/chat-1')).toEqual({ kind: 'chat', id: 'chat-1' })
  })

  it('takes the plural names, as the pull request signature writes them', () => {
    expect(parseDeepLink('capri://tasks/task-1')).toEqual({ kind: 'task', id: 'task-1' })
    expect(parseDeepLink('capri://runs/run-1')).toEqual({ kind: 'run', id: 'run-1' })
    expect(parseDeepLink('capri://chats/chat-1')).toEqual({ kind: 'chat', id: 'chat-1' })
  })

  it('keeps an id that has characters a URL escapes', () => {
    expect(parseDeepLink('capri://task/task%2F1')).toEqual({ kind: 'task', id: 'task/1' })
  })

  it('takes a link without a host, as the shell may pass it', () => {
    expect(parseDeepLink('capri:///task/task-1')).toEqual({ kind: 'task', id: 'task-1' })
    expect(parseDeepLink('capri:task/task-1')).toEqual({ kind: 'task', id: 'task-1' })
  })

  it('ignores a link whose percent-escape is malformed, instead of throwing', () => {
    for (const url of [
      'capri://task/%E0%A4%A',
      'capri://task/task%',
      'capri://run/%',
      'capri://chat/%ZZ',
      'capri:///task/%E0%A4%A',
    ]) {
      expect(() => parseDeepLink(url)).not.toThrow()
      expect(parseDeepLink(url)).toBeNull()
    }
  })

  it('ignores a link that points at nothing in the app', () => {
    expect(parseDeepLink('capri://task')).toBeNull()
    expect(parseDeepLink('capri://settings/task-1')).toBeNull()
    expect(parseDeepLink('capri://task/task-1/runs/run-1')).toBeNull()
    expect(parseDeepLink('capri://')).toBeNull()
    expect(parseDeepLink('https://example.com/task/task-1')).toBeNull()
    expect(parseDeepLink('not a link')).toBeNull()
  })
})
