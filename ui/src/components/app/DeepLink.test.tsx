// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { DeepLink } from './DeepLink'

const { getCurrent, onOpenUrl, openUrl } = vi.hoisted(() => {
  const handlers: ((urls: string[]) => void)[] = []
  return {
    getCurrent: vi.fn(async (): Promise<string[] | null> => null),
    onOpenUrl: vi.fn(async (handler: (urls: string[]) => void) => {
      handlers.push(handler)
      return () => {}
    }),
    /** What the shell does when the app is asked to open a link while it runs. */
    openUrl: (...urls: string[]) => handlers.forEach((handler) => handler(urls)),
  }
})

vi.mock('@tauri-apps/plugin-deep-link', () => ({ getCurrent, onOpenUrl }))

describe('DeepLink', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    window.location.hash = ''
  })

  it('opens the page of the link that started the app', async () => {
    getCurrent.mockResolvedValueOnce(['capri://task/task-1'])
    render(<DeepLink />)

    await waitFor(() => expect(window.location.hash).toBe('#/tasks/task-1'))
  })

  it('opens the task a link names in the running app', async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    openUrl('capri://task/task-1')
    await waitFor(() => expect(window.location.hash).toBe('#/tasks/task-1'))
  })

  it("opens a run's page from a link that names only the run", async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    openUrl('capri://run/run-1')
    await waitFor(() => expect(window.location.hash).toBe('#/runs/run-1'))
  })

  it('opens a chat from a link that names it', async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    openUrl('capri://chats/chat-1')
    await waitFor(() => expect(window.location.hash).toBe('#/chats/chat-1'))
  })

  it('opens the page a link names, not a chat page', async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    openUrl('capri://task/task-1')
    await waitFor(() => expect(window.location.hash).toBe('#/tasks/task-1'))
  })

  it('says so when a link points at nothing in the app', async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    openUrl('capri://settings/task-1')
    expect(await screen.findByText("Capri can't open that link")).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'OK' }))
    await waitFor(() => expect(screen.queryByText("Capri can't open that link")).toBeNull())
    expect(window.location.hash).toBe('')
  })

  it('says so when a link has a malformed percent-escape, instead of throwing', async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    // A stray `%` makes `decodeURIComponent` throw, which used to blank the whole window
    openUrl('capri://task/%E0%A4%A')
    expect(await screen.findByText("Capri can't open that link")).toBeVisible()
    expect(window.location.hash).toBe('')
  })

  it('opens a link whose escape is valid, as it always has', async () => {
    render(<DeepLink />)
    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())

    openUrl('capri://task/task%2F1')
    await waitFor(() => expect(window.location.hash).toBe('#/tasks/task%2F1'))
    expect(screen.queryByText("Capri can't open that link")).toBeNull()
  })

  it('opens without the shell, as in a browser, and stays quiet', async () => {
    getCurrent.mockRejectedValueOnce(new Error('no shell'))
    onOpenUrl.mockRejectedValueOnce(new Error('no shell'))
    render(<DeepLink />)

    await waitFor(() => expect(onOpenUrl).toHaveBeenCalled())
    expect(screen.queryByText("Capri can't open that link")).toBeNull()
  })
})
