import type { App } from './support/app'
import { expect, openRow, overflows, setUpApp, test, text } from './support/test'

setUpApp()

async function createTask(app: App, body: object) {
  const res = await app.api('POST', '/tasks', { model: 'verify/verify-model', ...body })
  expect(res.status, JSON.stringify(res.body)).toBe(202)
}

test('shows a finished task by its title', async ({ page, app }) => {
  await createTask(app, { title: 'Login page', instruction: 'Add things up [calc]', repos: ['verify/web'] })
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await openRow(page, 'Login page')
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 90_000 })
  await expect(text(page, 'verify/web')).toBeVisible()
})

test('pages the scheduled tasks, with their next and last runs', async ({ page, app }) => {
  for (let i = 1; i <= 11; i++) {
    await createTask(app, { instruction: 'Weekly report', repos: ['verify/reports'], schedule: '0 9 * * 1', timezone: 'UTC' })
  }
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await expect(text(page, 'verify/web')).toBeHidden()
  await expect(text(page, 'Next run in')).toBeVisible()
  await page.getByRole('button', { name: 'Next', exact: true }).click()
  await expect(text(page, 'Page 2 of 2')).toBeVisible()
  await expect(text(page, 'Last run')).toBeVisible()
})

test('searches titles, instructions and repositories', async ({ page }) => {
  await page.getByLabel('Search tasks', { exact: true }).fill('LOGIN')
  await expect(text(page, 'verify/reports')).toBeHidden()
  await expect(text(page, 'verify/web')).toBeVisible()
  await page.getByLabel('Search tasks', { exact: true }).fill('verify/rep')
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await expect(text(page, 'verify/web')).toBeHidden()
  await page.getByLabel('Search tasks', { exact: true }).fill('add things')
  await expect(text(page, 'verify/reports')).toBeHidden()
  await expect(text(page, 'verify/web')).toBeVisible()
})

test('filters by type', async ({ page }) => {
  await page.getByLabel('Search tasks', { exact: true }).fill('')
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await page.getByLabel('Type', { exact: true }).selectOption({ label: 'One-time' })
  await expect(text(page, 'verify/reports')).toBeHidden()
  await expect(text(page, 'verify/web')).toBeVisible()
  await page.getByLabel('Type', { exact: true }).selectOption({ label: 'Scheduled' })
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await expect(text(page, 'verify/web')).toBeHidden()
})

test('combines the search and filters', async ({ page, app }) => {
  await page.getByLabel('Type', { exact: true }).selectOption({ label: 'One-time' })
  await page.getByLabel('Status', { exact: true }).selectOption({ label: 'Success' })
  await page.getByLabel('Search tasks', { exact: true }).fill('login')
  // The search is sent once typing pauses, with the filters
  const combined = (r: string) =>
    r.startsWith('GET /tasks?') && ['search=login', 'status=success', 'scheduled=false'].every((p) => r.includes(p))
  await expect.poll(() => app.requests.some(combined)).toBe(true)
  await expect(text(page, 'verify/web')).toBeVisible()
  await expect(text(page, 'verify/reports')).toBeHidden()
  const { body } = await app.api('GET', '/tasks?search=login&status=success&scheduled=false')
  expect(body.items).toHaveLength(1)
  // The task has to match all three
  await page.getByLabel('Status', { exact: true }).selectOption({ label: 'Failed' })
  await expect(text(page, 'No matches.')).toBeVisible()
})

test("doesn't treat symbols as wildcards", async ({ page }) => {
  await page.getByLabel('Type', { exact: true }).selectOption({ label: 'All types' })
  await page.getByLabel('Status', { exact: true }).selectOption({ label: 'All statuses' })
  await page.getByLabel('Search tasks', { exact: true }).fill('')
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await page.getByLabel('Search tasks', { exact: true }).fill('%')
  await expect(text(page, 'No matches.')).toBeVisible()
})

test("doesn't search the system prompt", async ({ page, app }) => {
  await createTask(app, { instruction: 'Write notes', system_prompt: 'Zebra rules', schedule: '0 9 * * 1' })
  await page.getByLabel('Search tasks', { exact: true }).fill('')
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await page.getByLabel('Search tasks', { exact: true }).fill('zebra')
  await expect(text(page, 'No matches.')).toBeVisible()
  const { body } = await app.api('GET', '/tasks?search=zebra')
  expect((body.items ?? body).length).toBe(0)
  await page.getByLabel('Search tasks', { exact: true }).fill('NOTES')
  await expect(text(page, 'Select all on this page')).toBeVisible()
  await expect(text(page, 'No matches.')).toBeHidden()
  await openRow(page, 'Write notes')
  await expect(text(page, 'System prompt')).toBeVisible()
  await page.getByRole('link', { name: 'Scheduled Write notes', exact: true }).click()
  await expect(text(page, 'System prompt')).toBeVisible()
})

test('starts a task or chat from the history', async ({ page, app }) => {
  for (const [message, repo] of [['Explain Docker'], ['Fix the build', 'verify/docker']]) {
    expect((await app.api('POST', '/chats', { message, repo, model: 'verify/verify-model' })).status).toBe(200)
  }
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await page.getByRole('link', { name: 'Create task', exact: true }).click()
  await expect(text(page, 'Task options')).toBeVisible()
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await page.getByRole('link', { name: 'Start chat', exact: true }).click()
  await expect(text(page, 'Connect GitHub to choose repositories')).toBeVisible()
})

test('searches and filters the chats', async ({ page, app }) => {
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await expect(text(page, 'verify/docker')).toBeVisible()
  await page.getByLabel('Search chats', { exact: true }).fill('docker')
  await expect(text(page, 'verify/docker')).toBeVisible()
  await expect(text(page, 'Explain Docker')).toBeVisible()
  const { body } = await app.api('GET', '/chats?search=docker')
  expect((body.items ?? body).length).toBe(2)
  await page.getByLabel('Repository', { exact: true }).selectOption({ label: 'Without a repository' })
  await expect(text(page, 'verify/docker')).toBeHidden()
  await expect(text(page, 'Explain Docker')).toBeVisible()
  await page.getByLabel('Repository', { exact: true }).selectOption({ label: 'With a repository' })
  await expect(text(page, 'verify/docker')).toBeVisible()
  await openRow(page, 'Fix the build')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
})

test('fits a small window', async ({ page }) => {
  await page.setViewportSize({ width: 480, height: 600 })
  try {
    await page.getByRole('button', { name: 'Menu', exact: true }).click()
    await page.getByRole('link', { name: 'All tasks', exact: true }).click()
    await expect(text(page, 'Page 1 of 2')).toBeVisible()
    expect(await overflows(page)).toBe(false)
  } finally {
    await page.setViewportSize({ width: 1200, height: 800 })
  }
})
