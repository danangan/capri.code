import type { Page } from '@playwright/test'
import { aria, expect, nav, openRow, setUpApp, test, text } from './support/test'

setUpApp()

const send = async (page: Page, message: string) => {
  await page.getByLabel('Message', { exact: true }).fill(message)
  await page.keyboard.press('Enter')
}
const pickModel = async (page: Page, model: string) => {
  await page.getByRole('combobox', { name: 'Model', exact: true }).click()
  await page.getByRole('option', { name: model, exact: true }).click()
}

test('opens a new chat with the defaults', async ({ page }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model (default)')).toBeVisible()
  await expect(text(page, 'No repository')).toBeVisible()
})

test('sends with the button and shows the tool step', async ({ page, app }) => {
  await pickModel(page, 'verify-model-2')
  await page.getByLabel('Message', { exact: true }).fill('Work this out [calc]')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 30_000 })
  await expect(text(page, 'verify-model-2')).toBeVisible()
  await text(page, '1 step', { exact: true }).click()
  await expect(text(page, 'calculator 6*7')).toBeVisible()
  expect(app.db('SELECT title, model FROM chats')).toEqual([{ title: 'Work this out [calc]', model: 'verify/verify-model-2' }])
})

test('copies the reply', async ({ page }) => {
  await page.getByRole('button', { name: 'Copy reply', exact: true }).click()
  await expect(text(page, 'Copied')).toBeVisible()
})

test('sends with Enter', async ({ page }) => {
  await send(page, 'And a plain one')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
})

test('shows a failure and retries it', async ({ page, app }) => {
  await send(page, 'Now break [fail]')
  await expect(text(page, 'Stub LLM failure')).toBeVisible({ timeout: 30_000 })
  await expect(text(page, 'Retry')).toBeVisible()
  await page.getByRole('button', { name: 'Retry', exact: true }).first().click()
  await expect.poll(() => app.db("SELECT COUNT(*) AS n FROM chat_messages WHERE content = 'Now break [fail]'")[0].n, { timeout: 30_000 }).toEqual(2)
  await expect(text(page, 'Retry')).toBeVisible({ timeout: 30_000 })
})

test('saves the messages and requests', async ({ app }) => {
  await expect.poll(() => app.db("SELECT COUNT(*) AS n FROM chat_messages WHERE role = 'assistant' AND status = 'failed'")[0].n, { timeout: 30_000 }).toEqual(2)
  const rows = app.db('SELECT role, status, steps FROM chat_messages ORDER BY id')
  expect(rows.length).toBe(8)
  const replies = rows.filter((r) => r.role === 'assistant')
  expect(replies.map((r) => r.status)).toEqual(['success', 'success', 'failed', 'failed'])
  expect(replies.map((r) => Boolean(r.steps && r.steps !== '[]' && r.steps !== 'null'))).toEqual([true, false, false, false])
  const counts: Record<string, number> = {}
  for (const r of app.llmRequests().filter((r) => r.scenario)) {
    counts[r.scenario] = (counts[r.scenario] ?? 0) + 1
    expect(r.model).toBe('verify-model-2')
  }
  expect(counts).toEqual({ calc: 2, title: 1, plain: 1, fail: 2 })
})

test('waits during a slow reply', async ({ page, app }) => {
  await send(page, 'Take your time [slow]')
  await expect(text(page, 'Working…')).toBeVisible({ timeout: 30_000 })
  const during = await aria(page)
  expect(during).toMatch(/button "Stop"/)
  expect(during).not.toMatch(/button "Send"/)
  await expect(text(page, 'Stub reply: slow')).toBeVisible({ timeout: 150_000 })
  expect(app.db('SELECT role, status FROM chat_messages ORDER BY id DESC LIMIT 2')).toEqual([{ role: 'assistant', status: 'success' }, { role: 'user', status: 'success' }])
})

test('deletes a chat during a reply', async ({ page, app }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model (default)')).toBeVisible()
  await send(page, 'Delete me [slow]')
  await expect(text(page, 'Working…')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Chat options', exact: true }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'A reply in progress stops')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Working…')).toBeHidden()
  expect(app.db("SELECT COUNT(*) AS n FROM chat_messages WHERE content LIKE 'Delete me%'")).toEqual([{ n: 0 }])
})

test('renames it', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Work this out [calc]', exact: true }).click()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
  await page.getByRole('button', { name: 'Chat options', exact: true }).click()
  await page.getByRole('button', { name: 'Rename', exact: true }).click()
  await page.getByLabel('Title', { exact: true }).fill('Calculator check')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(text(page, 'Calculator check')).toBeVisible()
  expect(app.db('SELECT title FROM chats')).toEqual([{ title: 'Calculator check' }])
})

test('pins and unpins it from its page', async ({ page }) => {
  await page.getByRole('button', { name: 'Chat options', exact: true }).click()
  await page.getByRole('button', { name: 'Pin', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeVisible()
  await page.getByRole('button', { name: 'Chat options', exact: true }).click()
  await page.getByRole('button', { name: 'Unpin', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeHidden()
})

test('refuses a blank model', async ({ app }) => {
  const [{ id }] = app.db("SELECT id FROM chats WHERE title = 'Calculator check'")
  const res = await app.api('PATCH', `/chats/${id}/model`, { model: '  ' })
  expect(res.status).toBe(422)
  expect(JSON.stringify(res.body)).toMatch(/model must not be empty/)
})

test('stops a reply', async ({ page, app }) => {
  await send(page, 'Stop me [slow]')
  await expect(text(page, 'Working…')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Stop', exact: true }).click()
  await expect(text(page, 'The reply was stopped')).toBeVisible({ timeout: 150_000 })
  await expect(text(page, 'Retry')).toBeVisible()
  const [reply] = app.db('SELECT role, status FROM chat_messages ORDER BY id DESC LIMIT 1')
  expect(reply).toEqual({ role: 'assistant', status: 'failed' })
})

test('reopens from history and recents', async ({ page }) => {
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
  await openRow(page, 'Calculator check')
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByRole('link', { name: 'Calculator check', exact: true }).click()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
})

test('deletes it', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Chat options', exact: true }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Delete this chat?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Connect GitHub to choose repositories')).toBeVisible()
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await expect(text(page, 'No chats yet.')).toBeVisible()
  expect(app.db('SELECT (SELECT COUNT(*) FROM chats) AS chats, (SELECT COUNT(*) FROM chat_messages) AS messages')).toEqual([{ chats: 0, messages: 0 }])
})

test('creates a task after confirmation', async ({ page, app }) => {
  await nav(page).getByRole('link', { name: 'New chat', exact: true }).click()
  await pickModel(page, 'verify-model (default)')
  await send(page, 'Set this up for me [create-task]')
  await expect(text(page, 'Confirm action')).toBeVisible({ timeout: 30_000 })
  await expect(text(page, 'create_task')).toBeVisible()
  await page.getByRole('button', { name: 'Confirm', exact: true }).click()
  await expect(text(page, 'Stub reply: created')).toBeVisible({ timeout: 30_000 })
  await text(page, '1 step', { exact: true }).click()
  await expect(text(page, 'create_task')).toBeVisible()
  const [task] = app.db('SELECT title, repos, model, timeout_minutes FROM tasks')
  expect(task).toEqual({
    title: 'Patch versions [create-task]',
    repos: '["example/repo"]',
    model: 'verify/verify-model',
    timeout_minutes: 20,
  })
})

test('cancels a task action', async ({ page, app }) => {
  await send(page, 'Set this up for me [create-task]')
  await expect(text(page, 'Confirm action')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, 'Confirm action')).toBeHidden({ timeout: 30_000 })
  expect(app.db('SELECT COUNT(*) AS n FROM tasks')).toEqual([{ n: 1 }])
})

test('lists the created task', async ({ page }) => {
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'Patch versions [create-task]')).toBeVisible()
})

test('lets the agent read tasks', async ({ page, app }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await pickModel(page, 'verify-model (default)')
  await send(page, 'Which tasks are there [tasks]')
  await expect(text(page, 'Stub reply: tasks')).toBeVisible({ timeout: 30_000 })
  await expect(text(page, 'Patch versions')).toBeVisible()
  await text(page, '1 step', { exact: true }).click()
  await expect(text(page, 'list_tasks')).toBeVisible()
  expect(app.db('SELECT COUNT(*) AS n FROM tasks')).toEqual([{ n: 1 }])
})

test('keeps the repository hint behind an info button, on one row with the model', async ({ page, app }) => {
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  const repos = [{ full_name: 'verify/example', default_branch: 'main' }]
  // The page asks for repositories when it opens, twice in development; GitHub isn't set up
  app.respond('GET', '/repos', repos)
  app.respond('GET', '/repos', repos)
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model (default)')).toBeVisible()
  await expect(text(page, 'Choose a repository to let the agent work on it')).toBeHidden()
  const top = async (name: string) => (await page.getByRole('combobox', { name, exact: true }).boundingBox())?.y
  expect(await top('Repositories (optional)')).toBe(await top('Model'))
  await page.getByRole('button', { name: 'About repositories', exact: true }).click()
  await expect(text(page, 'Choose a repository to let the agent work on it')).toBeVisible()
  })
