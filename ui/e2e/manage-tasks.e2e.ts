import type { Page } from '@playwright/test'
import type { App } from './support/app'
import { aria, expect, openRow, overflows, setUpApp, test, text } from './support/test'

setUpApp()

const REPOS = [
  { full_name: 'verify/example', default_branch: 'main' },
  { full_name: 'verify/api', default_branch: 'develop' },
]

async function createTask(app: App, body: object) {
  const res = await app.api('POST', '/tasks', { repos: ['verify/example'], model: 'verify/verify-model', ...body })
  expect(res.status, JSON.stringify(res.body)).toBe(202)
}
async function openTask(page: Page, text: string) {
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await openRow(page, text)
}
/** The form asks for repositories when it opens, twice in development; GitHub isn't set up. */
async function openEdit(page: Page, app: App) {
  app.respond('GET', '/repos', REPOS)
  app.respond('GET', '/repos', REPOS)
  await page.getByRole('link', { name: 'Edit', exact: true }).click()
  await expect(text(page, 'Changes apply to the next run.')).toBeVisible()
}
const runId = (app: App) => app.db('SELECT id FROM runs')[0].id

test('shows a successful run', async ({ page, app }) => {
  await createTask(app, { instruction: 'Sum job [calc]' })
  await openTask(page, 'Sum job [calc]')
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible({ timeout: 90_000 })
})

test('shows the details', async ({ page }) => {
  await expect(text(page, 'verify-model')).toBeVisible()
  await expect(text(page, 'Timeout')).toBeVisible()
  await expect(text(page, 'Run again')).toBeVisible()
  await page.getByRole('button', { name: 'Task options', exact: true }).click()
  await expect(text(page, 'Copy task ID')).toBeVisible()
  await page.keyboard.press('Escape')
  const tree = await aria(page)
  for (const part of [/heading "Sum job \[calc\]/, /One-time/, /Updated/, /link "Edit"/, /verify\/example/, /Runs/]) {
    expect(tree).toMatch(part)
  }
  expect(tree).not.toMatch(/Show full instruction/)
  await page.setViewportSize({ width: 480, height: 600 })
  try {
    expect(await overflows(page)).toBe(false)
  } finally {
    await page.setViewportSize({ width: 1200, height: 800 })
  }
})

test('reads the logs', async ({ page, app }) => {
  await page.getByRole('link', { name: 'See logs', exact: true }).click()
  await expect(text(page, 'Agent · calculator')).toBeVisible()
  expect(app.db('SELECT r.status, COUNT(*) AS logs FROM runs r JOIN logs l ON l.run_id = r.id GROUP BY r.id')).toEqual([{ status: 'success', logs: 5 }])
})

test('expands and collapses the logs', async ({ page }) => {
  await page.getByRole('button', { name: 'Collapse all', exact: true }).click()
  await expect(text(page, '6*7')).toBeHidden()
  await page.getByRole('button', { name: 'Expand all', exact: true }).click()
  await expect(text(page, 'You are a senior software engineer working on a task')).toBeVisible()
  await expect(text(page, '6*7')).toBeVisible()
  await page.getByRole('button', { name: 'Collapse all', exact: true }).click()
  await expect(text(page, 'You are a senior software engineer working on a task')).toBeHidden()
})

test('sorts the logs and pages them in the API', async ({ page, app }) => {
  await page.getByLabel('Sort direction', { exact: true }).selectOption({ label: 'Desc' })
  await page.getByLabel('Sort direction', { exact: true }).selectOption({ label: 'Asc' })
  const { body } = await app.api('GET', `/runs/${runId(app)}/logs?limit=2&order=desc`)
  expect(body.total).toBe(5)
  expect(body.items.length).toBe(2)
})

test("opens and reloads the run's page", async ({ page, app }) => {
  await page.getByRole('link', { name: 'Back', exact: true }).click()
  await expect(text(page, 'See logs')).toBeVisible()
  await page.getByRole('link', { name: 'Open run', exact: true }).click()
  await expect(text(page, 'Run ID')).toBeVisible()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
  await expect(text(page, 'Elapsed time')).toBeVisible()
  await page.reload()
  await expect(text(page, 'Run ID')).toBeVisible()
  await expect(text(page, runId(app))).toBeVisible()
})

test('goes back to the task', async ({ page }) => {
  await page.getByRole('link', { name: 'Back to task', exact: true }).click()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
})

test('filters and sorts the runs once there are two', async ({ page }) => {
  expect(await aria(page)).not.toMatch(/combobox "Status"/)
  await page.getByRole('button', { name: 'Run again', exact: true }).click()
  await expect.poll(async () => /combobox "Status"/.test(await aria(page)), { timeout: 90_000 }).toEqual(true)
  await expect(text(page, 'Run again')).toBeVisible({ timeout: 90_000 })
  await page.getByLabel('Status', { exact: true }).selectOption({ label: 'Success' })
  await expect(text(page, 'See logs')).toBeVisible()
  await page.getByLabel('Sort direction', { exact: true }).selectOption({ label: 'Asc' })
  await page.getByLabel('Status', { exact: true }).selectOption({ label: 'Failed' })
  await expect(text(page, 'No runs match')).toBeVisible()
  await page.getByLabel('Status', { exact: true }).selectOption({ label: 'All statuses' })
  await expect(text(page, 'See logs')).toBeVisible()
})

test('opens it from recent tasks', async ({ page }) => {
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await page.getByRole('link', { name: 'Success Sum job [calc]', exact: true }).click()
  await expect(text(page, 'Stub reply: calculator returned 42')).toBeVisible()
})

test('opens the edit form with nothing changed', async ({ page, app }) => {
  await openEdit(page, app)
  const tree = await aria(page)
  expect(tree).toMatch(/verify\/example/)
  expect(tree).toMatch(/verify-model \(default\)/)
  expect(tree).toMatch(/button "One-time" \[pressed\]/)
  expect(tree).toMatch(/button "Save changes" \[disabled\]/)
})

test('changes everything', async ({ page, app }) => {
  await page.getByLabel('Title (optional)', { exact: true }).fill('Edited job')
  await page.getByLabel('Instruction', { exact: true }).fill('Edited job [calc]')
  await page.getByRole('combobox', { name: 'Model', exact: true }).click()
  await page.getByRole('option', { name: 'verify-model-2', exact: true }).click()
  await page.getByRole('combobox', { name: 'Repositories (optional)', exact: true }).click()
  await page.getByRole('option', { name: 'verify/api', exact: true }).click()
  await page.keyboard.press('Escape')
  await text(page, 'Advanced', { exact: true }).click()
  await page.getByLabel('System prompt (optional)', { exact: true }).fill('Be brief')
  await page.getByRole('button', { name: 'Scheduled', exact: true }).click()
  await expect(text(page, 'Every day at 09:00')).toBeVisible()
  await page.getByRole('button', { name: 'Save changes', exact: true }).click()
  await expect(text(page, 'Edited job [calc]')).toBeVisible()
  await expect(text(page, 'verify/api')).toBeVisible()
  await expect(text(page, 'Every day at 09:00')).toBeVisible()
  expect(app.db('SELECT title, instruction, model, repos, system_prompt, schedule, next_run_at IS NOT NULL AS has_next_run FROM tasks')).toEqual([{
    title: 'Edited job', instruction: 'Edited job [calc]', model: 'verify/verify-model-2', repos: '["verify/example","verify/api"]',
    system_prompt: 'Be brief', schedule: '0 9 * * *', has_next_run: 1,
  }])
})

test('runs it again with the changes', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Run again', exact: true }).click()
  await expect(text(page, 'Run again')).toBeHidden()
  await expect(text(page, 'Run again')).toBeVisible({ timeout: 90_000 })
  const rows = app.db(`SELECT log LIKE '%Repositories: verify/example, verify/api%' AS has_repos, log LIKE '%Edited job [calc]%' AS has_instruction FROM logs WHERE log LIKE '%"type":"human"%' ORDER BY id`)
  expect(rows.at(-1)).toEqual({ has_repos: 1, has_instruction: 1 })
})

test('removes the schedule, system prompt and a repository', async ({ page, app }) => {
  await openEdit(page, app)
  await page.getByRole('button', { name: 'One-time', exact: true }).click()
  await page.getByLabel('System prompt (optional)', { exact: true }).fill('')
  await page.getByRole('combobox', { name: 'Repositories (optional)', exact: true }).click()
  await page.getByRole('option', { name: 'verify/api', exact: true }).click()
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Save changes', exact: true }).click()
  await expect(text(page, 'Every day at 09:00')).toBeHidden()
  await expect(text(page, 'verify/api')).toBeHidden()
  expect(app.db('SELECT repos, system_prompt, schedule, timezone, next_run_at FROM tasks')).toEqual([{ repos: '["verify/example"]', system_prompt: null, schedule: null, timezone: null, next_run_at: null }])
})

test('cancels an edit', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Edit', exact: true }).click()
  await page.getByLabel('Instruction', { exact: true }).fill('Not saved')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, 'Run again')).toBeVisible()
  await expect(text(page, 'Not saved')).toBeHidden()
  expect(app.db('SELECT instruction FROM tasks')).toEqual([{ instruction: 'Edited job [calc]' }])
})

test('deletes it', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Task options', exact: true }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Delete this task?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Task options')).toBeVisible()
  expect(await page.evaluate('location.hash')).toBe('#/tasks/new')
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'No tasks yet.')).toBeVisible()
  expect(app.db('SELECT (SELECT COUNT(*) FROM tasks) AS tasks, (SELECT COUNT(*) FROM runs) AS runs, (SELECT COUNT(*) FROM logs) AS logs')).toEqual([{ tasks: 0, runs: 0, logs: 0 }])
})

test('runs a scheduled task now and keeps its schedule', async ({ page, app }) => {
  await createTask(app, { instruction: 'Weekly job', schedule: '0 9 * * 1', timezone: 'UTC' })
  await openTask(page, 'Weekly job')
  await expect(text(page, 'Next run')).toBeVisible()
  await expect(text(page, 'No runs yet.')).toBeVisible()
  await expect(text(page, 'UTC')).toBeVisible()
  expect(await aria(page)).not.toMatch(/combobox "Status"/)
  await page.getByRole('button', { name: 'Run now', exact: true }).click()
  await expect(text(page, 'Success')).toBeVisible({ timeout: 90_000 })
  await expect(text(page, 'Next run')).toBeVisible()
  await expect.poll(() => app.db("SELECT t.schedule, r.status FROM tasks t JOIN runs r ON r.task_id = t.id WHERE t.instruction = 'Weekly job'"), { timeout: 90_000 }).toEqual([{ schedule: '0 9 * * 1', status: 'success' }])
})

test('disables and enables it', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Disable', exact: true }).click()
  await expect(text(page, 'Enable')).toBeVisible()
  await expect(text(page, 'Next run')).toBeHidden()
  await expect(text(page, 'Disabled')).toBeVisible()
  expect(app.db("SELECT disabled, queued, next_run_at FROM tasks WHERE instruction = 'Weekly job'")).toEqual([{ disabled: 1, queued: 0, next_run_at: null }])
  await page.getByRole('button', { name: 'Enable', exact: true }).click()
  await expect(text(page, 'Next run')).toBeVisible()
  await expect(text(page, 'Enable')).toBeHidden()
})

test('explains an LLM failure and keeps both failed runs', async ({ page, app }) => {
  await createTask(app, { instruction: 'Broken job [fail]' })
  await openTask(page, 'Broken job [fail]')
  await expect(text(page, 'Stub LLM failure')).toBeVisible({ timeout: 90_000 })
  await expect(text(page, 'Retry')).toBeVisible()
  await expect(text(page, 'Check its URL and key')).toBeVisible()
  await expect(text(page, 'Open settings')).toBeVisible()
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(text(page, 'Retry')).toBeHidden()
  await expect(text(page, 'Retry')).toBeVisible({ timeout: 90_000 })
  const runs = app.db("SELECT r.status FROM tasks t JOIN runs r ON r.task_id = t.id WHERE t.instruction = 'Broken job [fail]'")
  expect(runs).toEqual([{ status: 'failed' }, { status: 'failed' }])
})

test('lets runs and chats see other tasks', async ({ page, app }) => {
  await createTask(app, { instruction: 'Find tasks [tasks]' })
  await openTask(page, 'Find tasks [tasks]')
  await expect(text(page, 'Stub reply: tasks')).toBeVisible({ timeout: 90_000 })
  expect(app.db(`SELECT r.result LIKE '%status=failed%' AS lists_failed, r.result LIKE '%schedule: 0 9 * * 1%' AS lists_scheduled
    FROM tasks t JOIN runs r ON r.task_id = t.id WHERE t.instruction = 'Find tasks [tasks]'`)).toEqual([{ lists_failed: 1, lists_scheduled: 1 }])
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Which tasks [tasks]')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Stub reply: tasks')).toBeVisible({ timeout: 30_000 })
  await text(page, '1 step', { exact: true }).click()
  await expect(text(page, 'list_tasks')).toBeVisible()
})

test('keeps the delete dialog open on Escape until the delete fails', async ({ page, app }) => {
  await createTask(app, { instruction: 'Not deleted', schedule: '0 9 * * 1' })
  await openTask(page, 'Not deleted')
  await page.getByRole('button', { name: 'Task options', exact: true }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Delete this task?')).toBeVisible()
  const [{ id }] = app.db("SELECT id FROM tasks WHERE instruction = 'Not deleted'")
  app.fail('DELETE', `/tasks/${id}`, 3)
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Deleting…')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(text(page, 'Stub API failure')).toBeVisible({ timeout: 10_000 })
  await page.keyboard.press('Escape')
  await expect(text(page, 'Delete this task?')).toBeHidden()
})

test('shows a long run in progress', async ({ page, app }) => {
  await createTask(app, { instruction: 'Long job [slow]' })
  await openTask(page, 'Long job [slow]')
  await expect(text(page, 'In progress')).toBeVisible({ timeout: 90_000 })
  await expect(text(page, "Waiting for the model's first response")).toBeVisible()
  await expect(text(page, 'Running for')).toBeVisible()
  await expect(text(page, 'Last update')).toBeVisible()
  await page.getByRole('button', { name: 'Task options', exact: true }).click()
  expect(await aria(page)).toMatch(/button "Delete" \[disabled\]/)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: 'Activity', exact: true }).click()
  await expect(text(page, 'Running for')).toBeHidden()
  await page.getByRole('button', { name: 'Activity', exact: true }).click()
  await expect(text(page, 'Running for')).toBeVisible()
})

test('cancels a task before its first run', async ({ page, app }) => {
  await createTask(app, { instruction: 'Unstarted job' })
  await openTask(page, 'Unstarted job')
  await expect(text(page, 'Pending')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, 'Cancel this run?')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click()
  await expect(text(page, 'Cancelled')).toBeVisible()
  await expect(text(page, 'No runs yet.')).toBeVisible()
  expect(app.db("SELECT queued, (SELECT COUNT(*) FROM runs r WHERE r.task_id = t.id) AS runs FROM tasks t WHERE instruction = 'Unstarted job'")).toEqual([{ queued: 0, runs: 0 }])
})

test('cancels a queued retry back to failed', async ({ page, app }) => {
  await openTask(page, 'Broken job [fail]')
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(text(page, 'Pending')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, 'Cancel this run?')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click()
  await expect(text(page, 'Pending')).toBeHidden()
  await expect(text(page, 'Retry')).toBeVisible()
  expect(app.db("SELECT t.queued, r.status FROM tasks t JOIN runs r ON r.task_id = t.id WHERE t.instruction = 'Broken job [fail]'")).toEqual([{ queued: 0, status: 'failed' }, { queued: 0, status: 'failed' }])
})

test('cancels the long run and retries it', async ({ page, app }) => {
  await openTask(page, 'Long job [slow]')
  await expect(text(page, 'In progress')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await expect(text(page, 'Cancel this run?')).toBeVisible()
  await page.getByRole('button', { name: 'Cancel run', exact: true }).click()
  await expect(text(page, 'Cancelled')).toBeVisible({ timeout: 150_000 })
  await expect(text(page, 'Running for')).toBeHidden()
  expect(app.db("SELECT t.queued, r.status, r.finished_at IS NOT NULL AS finished FROM tasks t JOIN runs r ON r.task_id = t.id WHERE t.instruction = 'Long job [slow]'")).toEqual([{ queued: 0, status: 'cancelled', finished: 1 }])
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(text(page, 'Retry')).toBeHidden()
  const { body } = await app.api('GET', '/tasks')
  const long = body.items.find((t: { instruction: string }) => t.instruction === 'Long job [slow]')
  expect(JSON.stringify(long)).toMatch(/"(pending|running)"/)
})

test('folds a long instruction', async ({ page, app }) => {
  await createTask(app, { instruction: 'Refactor the payment module.\nReplace the inline Stripe calls in the checkout handler with the shared client.\nKeep the existing log lines.\nAdd a test for a declined card.\nRun the payments tests.\nUpdate the changelog entry.\nOpen a draft pull request.' })
  await openTask(page, 'Refactor the payment module.')
  await expect(text(page, 'Show full instruction')).toBeVisible()
  await expect(text(page, 'Open a draft pull request.')).toBeHidden()
  await page.getByRole('button', { name: 'Show full instruction', exact: true }).click()
  await expect(text(page, 'Open a draft pull request.')).toBeVisible()
  await page.getByRole('button', { name: 'Hide full instruction', exact: true }).click()
  await expect(text(page, 'Open a draft pull request.')).toBeHidden()
})
