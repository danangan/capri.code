import type { Page } from '@playwright/test'
import { aria, expect, setUpApp, test, text } from './support/test'

setUpApp()

const openForm = async (page: Page) => {
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'verify-model (default)')).toBeVisible()
}
const pickModel = async (page: Page, model: string) => {
  await page.getByRole('combobox', { name: 'Model', exact: true }).click()
  await page.getByRole('option', { name: model, exact: true }).click()
}
const createButton = async (page: Page) => (await aria(page)).match(/button "Create task"[^\n]*/)?.[0] ?? ''

test('opens the form with nothing to create yet', async ({ page }) => {
  await openForm(page)
  await expect(text(page, 'Repositories (optional)')).toBeVisible()
  await expect(text(page, 'Add an instruction first.')).toBeVisible()
  expect(await createButton(page)).toMatch(/\[disabled\]/)
  expect(await aria(page)).not.toMatch(/Timeout \(minutes\)/)
})

test('enables Create task once there is an instruction', async ({ page }) => {
  await pickModel(page, 'verify-model-2')
  await page.getByLabel('Title (optional)', { exact: true }).fill('Haiku')
  await page.getByLabel('Instruction', { exact: true }).fill('Write one [calc]')
  expect(await createButton(page)).not.toMatch(/\[disabled\]/)
})

test('opens Advanced with a 15 minute timeout', async ({ page }) => {
  await text(page, 'Advanced', { exact: true }).click()
  await expect(text(page, 'Timeout (minutes)')).toBeVisible()
  expect(await page.evaluate("document.querySelector('input[type=number]')?.value")).toBe('15')
  await page.getByLabel('System prompt (optional)', { exact: true }).fill('You write haikus. Keep {braces} as they are.')
})

test('creates it and runs it', async ({ page }) => {
  await page.getByRole('button', { name: 'Create task', exact: true }).click()
  await expect(text(page, 'Haiku')).toBeVisible()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 90_000 })
  await text(page, 'Custom system prompt', { exact: true }).click()
  await expect(text(page, 'Keep {braces} as they are.')).toBeVisible()
})

test('saves no repository and sends the chosen model', async ({ app }) => {
  expect(app.db('SELECT title, system_prompt, repo, repos FROM tasks')).toEqual([
    { title: 'Haiku', system_prompt: 'You write haikus. Keep {braces} as they are.', repo: null, repos: '[]' },
  ])
  const calc = app.llmRequests().filter((r) => r.scenario === 'calc')
  expect(calc).toHaveLength(2)
  for (const r of calc) {
    expect(r.model).toBe('verify-model-2')
    expect(r.tools).toEqual(expect.arrayContaining(['run_github_command', 'call_github_api']))
  }
})

test('creates one with the keyboard', async ({ page, app }) => {
  await openForm(page)
  await page.getByLabel('Instruction', { exact: true }).fill('Shortcut job [calc]')
  await page.keyboard.press('Control+Enter')
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 90_000 })
  expect(app.db("SELECT COUNT(*) AS n FROM tasks WHERE instruction = 'Shortcut job [calc]'")[0].n).toBe(1)
})

test('creates a daily one', async ({ page, app }) => {
  await openForm(page)
  await page.getByLabel('Instruction', { exact: true }).fill('Scheduled haiku')
  await text(page, 'Advanced', { exact: true }).click()
  await page.getByLabel('System prompt (optional)', { exact: true }).fill('Be brief')
  await page.getByRole('button', { name: 'Scheduled', exact: true }).click()
  await expect(text(page, 'Every day at 09:00')).toBeVisible()
  await page.getByRole('button', { name: 'Create task', exact: true }).click()
  await expect(text(page, 'Next run')).toBeVisible()
  expect(app.db("SELECT schedule FROM tasks WHERE instruction = 'Scheduled haiku'")).toEqual([{ schedule: '0 9 * * *' }])
})

test('creates a weekly one with another model', async ({ page, app }) => {
  await openForm(page)
  await pickModel(page, 'verify-model-2')
  await page.getByLabel('Instruction', { exact: true }).fill('Weekly haiku')
  await text(page, 'Advanced', { exact: true }).click()
  await page.getByLabel('System prompt (optional)', { exact: true }).fill('Be brief')
  await page.getByRole('button', { name: 'Scheduled', exact: true }).click()
  await page.getByLabel('Repeats', { exact: true }).selectOption({ label: 'Every few hours' })
  await page.getByLabel('Every', { exact: true }).selectOption({ label: '6 hours' })
  await expect(text(page, 'Every 6 hours')).toBeVisible()
  await expect(text(page, 'Starting from 00:00')).toBeVisible()
  await page.getByLabel('Repeats', { exact: true }).selectOption({ label: 'Every week' })
  await text(page, 'Weekdays', { exact: true }).click()
  await expect(text(page, 'Every weekday at 09:00')).toBeVisible()
  for (const day of ['Tuesday', 'Thursday', 'Friday']) await page.getByRole('button', { name: day, exact: true }).click()
  await page.getByLabel('Time', { exact: true }).fill('10:30')
  await expect(text(page, 'Every Monday, Wednesday at 10:30')).toBeVisible()
  await page.getByRole('button', { name: 'Create task', exact: true }).click()
  await expect(text(page, 'Next run')).toBeVisible()
  expect(app.db("SELECT model, schedule FROM tasks WHERE instruction = 'Weekly haiku'")).toEqual([{ model: 'verify/verify-model-2', schedule: '30 10 * * 1,3' }])
})

test('creates one every 5 minutes', async ({ page, app }) => {
  await openForm(page)
  await page.getByLabel('Instruction', { exact: true }).fill('Minutes haiku')
  await page.getByRole('button', { name: 'Scheduled', exact: true }).click()
  await page.getByLabel('Repeats', { exact: true }).selectOption({ label: 'Every few minutes' })
  await page.getByLabel('Every', { exact: true }).selectOption({ label: '5 minutes' })
  await expect(text(page, 'Every 5 minutes')).toBeVisible()
  await expect(text(page, 'Starting from :00')).toBeVisible()
  await page.getByRole('button', { name: 'Create task', exact: true }).click()
  await expect(text(page, 'Next run')).toBeVisible()
  expect(app.db("SELECT schedule FROM tasks WHERE instruction = 'Minutes haiku'")).toEqual([{ schedule: '*/5 * * * *' }])
})

test('stores UTC for an empty time zone and refuses a blank one', async ({ app }) => {
  const empty = await app.api('POST', '/tasks', { instruction: 'No zone', schedule: '0 9 * * *', timezone: '', model: 'verify/verify-model' })
  expect(empty.status, JSON.stringify(empty.body)).toBeLessThan(300)
  expect(app.db("SELECT timezone, next_run_at IS NOT NULL AS has_next_run FROM tasks WHERE instruction = 'No zone'")).toEqual([{ timezone: 'UTC', has_next_run: 1 }])
  const blank = await app.api('POST', '/tasks', { instruction: 'No zone', schedule: '0 9 * * *', timezone: '   ', model: 'verify/verify-model' })
  expect(blank.status).toBe(422)
})

test('refuses a blank instruction or no model', async ({ page, app }) => {
  await openForm(page)
  await page.getByLabel('Instruction', { exact: true }).fill('   ')
  await text(page, 'Advanced', { exact: true }).click()
  await page.getByLabel('System prompt (optional)', { exact: true }).fill('Be brief')
  expect(await createButton(page)).toMatch(/\[disabled\]/)
  expect((await app.api('POST', '/tasks', { instruction: '  ', system_prompt: 'Be brief', model: 'verify/verify-model' })).status).toBe(422)
  expect((await app.api('POST', '/tasks', { instruction: 'No model' })).status).toBe(422)
})

test('creates one in a chosen repository', async ({ page, app }) => {
  // The form asks for repositories when it opens, twice in development
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await expect(text(page, 'No chats yet.')).toBeVisible()
  const repos = [
    { full_name: 'verify/example', default_branch: 'main' },
    { full_name: 'verify/api', default_branch: 'develop' },
  ]
  app.respond('GET', '/repos', repos)
  app.respond('GET', '/repos', repos)
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'Repositories (optional)')).toBeVisible()
  await page.getByRole('combobox', { name: 'Repositories (optional)', exact: true }).click()
  await page.getByRole('option', { name: 'verify/example', exact: true }).click()
  await page.keyboard.press('Escape')
  await expect(text(page, 'verify/example')).toBeVisible()
  await page.getByLabel('Instruction', { exact: true }).fill('Repository job [calc]')
  await page.getByRole('button', { name: 'Create task', exact: true }).click()
  await expect(text(page, 'Repository job [calc]')).toBeVisible()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 90_000 })
  expect(app.db("SELECT repo, repos FROM tasks WHERE instruction = 'Repository job [calc]'")).toEqual([{ repo: 'verify/example', repos: '["verify/example"]' }])
})
