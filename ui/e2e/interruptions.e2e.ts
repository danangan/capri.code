import { expect, openRow, setUpApp, test, text } from './support/test'

setUpApp()

test('starts a long run', async ({ page, app }) => {
  const res = await app.api('POST', '/tasks', { title: 'Slow job', instruction: 'Do it [slow]', repos: [], model: 'verify/verify-model' })
  expect(res.status, JSON.stringify(res.body)).toBeLessThan(300)
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await openRow(page, 'Slow job')
  await expect(text(page, 'Waiting for the model')).toBeVisible({ timeout: 90_000 })
})

let restarting: Promise<string>
test('shows it as interrupted while the worker is down', async ({ page, app }) => {
  restarting = app.restart('worker', 15)
  await expect(text(page, 'Interrupted. It continues when the worker starts again')).toBeVisible({ timeout: 12_000 })
  await expect(text(page, 'Cancel')).toBeVisible()
  expect(app.db('SELECT status, interruptions, history IS NOT NULL AS has_history FROM runs')).toEqual([{ status: 'interrupted', interruptions: 1, has_history: 1 }])
})

test('continues when the worker is back', async ({ page, app }) => {
  await restarting
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 60_000 })
  expect(app.db('SELECT COUNT(*) AS runs, MAX(status) AS status, MAX(history) AS history FROM runs')).toEqual([{ runs: 1, status: 'success', history: null }])
  const types = app.db(`SELECT CASE
      WHEN log LIKE '%"type":"system"%' THEN 'system'
      WHEN log LIKE '%"type":"interrupted"%' THEN 'interrupted'
      WHEN log LIKE '%"type":"human"%' THEN 'human'
      WHEN log LIKE '%"type":"ai"%' THEN 'ai' END AS type FROM logs ORDER BY id`).map((r) => r.type)
  expect(types).toEqual(['system', 'interrupted', 'human', 'ai'])
})

test('saves an interrupted reply', async ({ page, app }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Long one [slow]')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Working')).toBeVisible({ timeout: 15_000 })
  await app.restart('api')
  await page.reload()
  await expect(text(page, 'The agent was interrupted before it finished.')).toBeVisible({ timeout: 20_000 })
  await expect(text(page, 'Retry')).toBeVisible()
  const reply = app.db("SELECT status, content FROM chat_messages WHERE role != 'user' ORDER BY id").at(-1)
  expect(reply?.status).toBe('interrupted')
  expect(reply?.content).toMatch(/The app stopped before this reply finished/)
})

test('retries it', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(text(page, 'Working')).toBeVisible({ timeout: 15_000 })
  expect(app.llmRequests().filter((r) => r.scenario).at(-1)?.scenario).toBe('slow')
})
