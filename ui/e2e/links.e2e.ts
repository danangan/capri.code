import { expect, goTo, openRow, setUpApp, test, text } from './support/test'

setUpApp()

test('runs a task to link to', async ({ page, app }) => {
  const res = await app.api('POST', '/tasks', { instruction: 'Link job [calc]', repos: ['verify/example'], model: 'verify/verify-model' })
  expect(res.status).toBe(202)
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await openRow(page, 'Link job [calc]')
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 90_000 })
})

test("opens a task's page by its ID", async ({ page, app }) => {
  await goTo(page, `#/tasks/${app.db('SELECT id FROM tasks')[0].id}`)
  await expect(text(page, 'Link job [calc]')).toBeVisible()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
})

test("opens a run's page by its ID alone, and again after a reload", async ({ page, app }) => {
  await goTo(page, `#/runs/${app.db('SELECT id FROM runs')[0].id}`)
  await expect(text(page, 'Run ID')).toBeVisible()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
  await page.reload()
  await expect(text(page, 'Run ID')).toBeVisible()
  await page.getByRole('link', { name: 'Back to task', exact: true }).click()
  await expect(text(page, 'Link job [calc]')).toBeVisible()
  await expect(text(page, 'Run again')).toBeVisible()
})

test("shows what's missing for unknown IDs", async ({ page }) => {
  await goTo(page, '#/tasks/no-such-task')
  await expect(text(page, 'Task not found')).toBeVisible()
  await goTo(page, '#/runs/no-such-run')
  await expect(text(page, 'Run not found')).toBeVisible()
  await goTo(page, '#/chats/no-such-chat')
  await expect(text(page, 'Chat not found')).toBeVisible()
})

test("opens a chat's page by its ID", async ({ page, app }) => {
  const res = await app.api('POST', '/chats', { message: 'Link chat [calc]', model: 'verify/verify-model' })
  expect(res.status).toBe(200)
  await goTo(page, `#/chats/${app.db('SELECT id FROM chats')[0].id}`)
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
})

test('leaves a missing page for another', async ({ page }) => {
  await goTo(page, '#/tasks/no-such-task')
  await expect(text(page, 'Task not found')).toBeVisible()
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'Link job [calc]')).toBeVisible()
})
