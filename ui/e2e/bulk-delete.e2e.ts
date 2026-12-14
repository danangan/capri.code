import type { App } from './support/app'
import { aria, expect, openRow, overflows, setUpApp, test, text } from './support/test'

setUpApp()

async function createTask(app: App, title: string, instruction: string, repo: string, extra: object = {}) {
  const res = await app.api('POST', '/tasks', { title, instruction, repos: [repo], schedule: '0 9 * * 1', model: 'verify/verify-model', ...extra })
  expect(res.status, JSON.stringify(res.body)).toBe(202)
}
const report = (app: App, i: number) => createTask(app, `Report ${i}`, 'Make a report', 'verify/reports')
const count = (app: App) => app.db('SELECT COUNT(*) AS n FROM tasks')[0].n

test('sets up 13 scheduled tasks', async ({ app }) => {
  for (let i = 1; i <= 12; i++) await report(app, i)
  await createTask(app, 'Keep me', 'Something else', 'verify/keep')
  expect(count(app)).toBe(13)
})

test('selects two on different pages', async ({ page }) => {
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'Page 1 of 2')).toBeVisible()
  await page.getByRole('checkbox', { name: 'Select Report 12', exact: true }).click()
  await expect(text(page, '1 selected')).toBeVisible()
  await page.getByRole('button', { name: 'Next', exact: true }).click()
  await expect(text(page, 'Page 2 of 2')).toBeVisible()
  await page.getByRole('checkbox', { name: 'Select Report 1', exact: true }).click()
  await expect(text(page, '2 selected')).toBeVisible()
})

test('cancels, then deletes them', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Delete 2 tasks', exact: true }).click()
  await expect(text(page, 'Delete 2 tasks?')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, '2 selected')).toBeVisible()
  expect(count(app)).toBe(13)
  await page.getByRole('button', { name: 'Delete 2 tasks', exact: true }).click()
  await expect(text(page, 'Delete 2 tasks?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, '2 selected')).toBeHidden()
  expect(app.db("SELECT COUNT(*) AS tasks, SUM(title IN ('Report 1', 'Report 12')) AS deleted_ones FROM tasks")).toEqual([{ tasks: 11, deleted_ones: 0 }])
})

test('clears the selection when the search changes', async ({ page }) => {
  await page.getByRole('checkbox', { name: 'Select all on this page', exact: true }).click()
  await expect(text(page, 'selected')).toBeVisible()
  await page.getByLabel('Search tasks', { exact: true }).fill('report')
  await expect(text(page, 'selected')).toBeHidden()
  await expect(text(page, 'verify/reports')).toBeVisible()
})

test('selects a page, then every result', async ({ page, app }) => {
  await report(app, 13)
  await report(app, 14)
  await expect(text(page, 'Page 1 of 2')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('checkbox', { name: 'Select all on this page', exact: true }).click()
  await expect(text(page, '10 selected')).toBeVisible()
  await page.getByRole('button', { name: 'Select all 12', exact: true }).click()
  await expect(text(page, '12 selected')).toBeVisible()
  await page.getByRole('button', { name: 'Clear', exact: true }).click()
  await expect(text(page, 'selected')).toBeHidden()
  await page.getByRole('checkbox', { name: 'Select all on this page', exact: true }).click()
  await page.getByRole('button', { name: 'Select all 12', exact: true }).click()
  await expect(text(page, '12 selected')).toBeVisible()
})

test("deletes only what was selected, not a task added since", async ({ page, app }) => {
  await createTask(app, 'Late report', 'Make a report', 'verify/late')
  await expect(text(page, 'verify/late')).toBeVisible({ timeout: 15_000 })
  await expect(text(page, '12 selected')).toBeVisible()
  await page.getByRole('button', { name: 'Delete 12 tasks', exact: true }).click()
  await expect(text(page, 'Delete 12 tasks?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, '12 selected')).toBeHidden()
  expect(app.db('SELECT title FROM tasks ORDER BY title').map((r) => r.title)).toEqual(['Keep me', 'Late report'])
})

test('keeps a running task selected', async ({ page, app }) => {
  const res = await app.api('POST', '/tasks', { title: 'Busy', instruction: 'Busy [slow]', repos: ['verify/busy'], model: 'verify/verify-model' })
  expect(res.status).toBe(202)
  await page.getByLabel('Search tasks', { exact: true }).fill('')
  await expect(text(page, 'verify/busy')).toBeVisible({ timeout: 15_000 })
  await openRow(page, 'Busy')
  await expect(text(page, 'In progress')).toBeVisible({ timeout: 90_000 })
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'verify/busy')).toBeVisible()
  await page.getByRole('checkbox', { name: 'Select all on this page', exact: true }).click()
  await expect(text(page, '3 selected')).toBeVisible()
  await page.getByRole('button', { name: 'Delete 3 tasks', exact: true }).click()
  await expect(text(page, 'Delete 3 tasks?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, '1 task is running')).toBeVisible()
  await expect(text(page, '1 selected')).toBeVisible()
  expect(app.db('SELECT t.title, r.status FROM tasks t LEFT JOIN runs r ON r.task_id = t.id')).toEqual([{ title: 'Busy', status: 'running' }])
})

test('clears the warning', async ({ page, app }) => {
  await createTask(app, 'Idle', 'Idle', 'verify/idle')
  await expect(text(page, 'verify/idle')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('button', { name: 'Clear', exact: true }).click()
  await page.getByRole('checkbox', { name: 'Select Idle', exact: true }).click()
  await expect(text(page, '1 selected')).toBeVisible()
  await expect(text(page, '1 task is running')).toBeHidden()
})

test('deletes more than one batch when the second fails', async ({ page, app }) => {
  for (let i = 1; i <= 103; i++) await createTask(app, `Batch ${i}`, 'Batch', 'verify/batch')
  await page.getByLabel('Search tasks', { exact: true }).fill('Batch')
  await expect(text(page, 'verify/busy')).toBeHidden()
  await expect(text(page, 'Page 1 of 11')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('checkbox', { name: 'Select all on this page', exact: true }).click()
  app.delay('GET', '/tasks?limit=100', 3)
  await page.getByRole('button', { name: 'Select all 103', exact: true }).click()
  await expect(text(page, 'Selecting…')).toBeVisible()
  const selecting = await aria(page)
  expect(selecting).toMatch(/button "Clear" \[disabled\]/)
  const boxes = selecting.split('\n').filter((line) => line.includes('checkbox "'))
  expect(boxes.length > 0 && boxes.every((line) => line.includes('[disabled]')), boxes.join('\n')).toBeTruthy()
  await expect(text(page, '103 selected')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('button', { name: 'Delete 103 tasks', exact: true }).click()
  await expect(text(page, 'Delete 103 tasks?')).toBeVisible()
  app.delay('POST', '/tasks/bulk-delete', 1)
  app.fail('POST', '/tasks/bulk-delete')
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Stub API failure')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, '103 selected')).toBeHidden()
  await expect(text(page, '3 selected')).toBeVisible()
  expect(app.db("SELECT COUNT(*) AS n FROM tasks WHERE title LIKE 'Batch %'")[0].n).toBe(3)
  await page.getByRole('button', { name: 'Delete 3 tasks', exact: true }).click()
  await expect(text(page, 'Delete 3 tasks?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'No matches.')).toBeVisible()
  expect(app.db('SELECT title FROM tasks ORDER BY title').map((r) => r.title)).toEqual(['Busy', 'Idle'])
})

test('deletes chats', async ({ page, app }) => {
  for (const i of [1, 2, 3]) {
    expect((await app.api('POST', '/chats', { message: `Chat number ${i}`, model: 'verify/verify-model' })).status).toBe(200)
  }
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await openRow(page, 'Chat number 3')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await page.getByRole('checkbox', { name: 'Select Chat number 1', exact: true }).click()
  await page.getByRole('checkbox', { name: 'Select Chat number 2', exact: true }).click()
  await page.getByRole('button', { name: 'Delete 2 chats', exact: true }).click()
  await expect(text(page, 'Delete 2 chats?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, '2 selected')).toBeHidden()
  await expect.poll(() => app.db('SELECT (SELECT GROUP_CONCAT(title) FROM chats) AS chats, (SELECT COUNT(*) FROM chat_messages) AS messages')).toEqual([{ chats: 'Chat number 3', messages: 2 }])
  await expect(text(page, 'Chat number 1')).toBeHidden()
})

test('fits a small window', async ({ page }) => {
  await page.setViewportSize({ width: 480, height: 600 })
  try {
    await page.getByRole('checkbox', { name: 'Select all on this page', exact: true }).click()
    await expect(text(page, '1 selected')).toBeVisible()
    expect(await overflows(page)).toBe(false)
  } finally {
    await page.setViewportSize({ width: 1200, height: 800 })
  }
})
