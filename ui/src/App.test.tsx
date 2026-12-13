// @vitest-environment jsdom
import '@testing-library/jest-dom/vitest'
import { render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

vi.mock('@/components/app/AutoUpdater', () => ({ AutoUpdater: () => null }))
vi.mock('@/components/app/CommandPalette', () => ({ CommandPalette: () => null }))
vi.mock('@/components/app/DeepLink', () => ({ DeepLink: () => null }))
vi.mock('@/components/app/QuitWarning', () => ({ QuitWarning: () => null }))
vi.mock('@/components/app/LlmGate', () => ({ LlmGate: () => null }))
vi.mock('@/components/chat/Chat', () => ({ Chat: () => null }))
vi.mock('@/components/chat/ChatHistory', () => ({ ChatHistory: () => null }))
vi.mock('@/components/chat/NewChat', () => ({ NewChat: () => null }))
vi.mock('@/components/settings/Settings', () => ({ Settings: () => null }))
vi.mock('@/components/skills/Skills', () => ({ Skills: () => null }))
vi.mock('@/components/usage/Usage', () => ({ Usage: () => null }))
vi.mock('@/components/sidebar/Sidebar', () => ({ Sidebar: () => <div data-testid="sidebar" /> }))
vi.mock('@/components/task/TaskDetail', () => ({ TaskDetail: () => null }))
vi.mock('@/components/task/TaskEdit', () => ({ TaskEdit: () => null }))
vi.mock('@/components/task/TaskForm', () => ({ TaskForm: () => null }))
vi.mock('@/components/task/TaskHistory', () => ({ TaskHistory: () => null }))
vi.mock('@/components/task/RunLogsPage', () => ({ RunLogsPage: () => null }))
vi.mock('@/components/task/RunPage', () => ({ RunPage: () => null }))
vi.mock('@/api', () => ({
  listChats: vi.fn(async () => ({ items: [], total: 0 })),
  listTasks: vi.fn(async () => ({ items: [], total: 0 })),
  MAX_BATCH: 50,
}))
vi.mock('@/hooks/usePolling', () => ({
  usePolling: () => ({ data: [], loading: false, error: null, refresh: vi.fn() }),
}))
vi.mock('@/hooks/useHashRoute', () => ({
  useHashRoute: () => ({ section: 'task', view: 'new' }),
  detailHref: vi.fn(),
  newHref: vi.fn(),
}))
vi.mock('@/lib/features', () => ({ isEnabled: () => false }))

import App from './App'

describe('App', () => {
  it('renders a skip-to-content link targeting the main region', () => {
    render(<App />)
    const link = screen.getByRole('link', { name: 'Skip to content' })
    expect(link).toHaveAttribute('href', '#main-content')
    const main = screen.getByRole('main')
    expect(main).toHaveAttribute('id', 'main-content')
    expect(main).toHaveAttribute('tabindex', '-1')
  })
})
