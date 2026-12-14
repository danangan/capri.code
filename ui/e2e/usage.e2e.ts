import { aria, expect, test, text, setUpApp } from './support/test'

setUpApp()

interface Day {
  date: string
  input_tokens: number
  output_tokens: number
  task_tokens: number
  chat_tokens: number
  task_input_tokens: number
  task_output_tokens: number
  chat_input_tokens: number
  chat_output_tokens: number
}

/** The page's own format for a count under a million: 950 or 4.7k. */
const compact = (n: number) => (n < 1000 ? String(n) : `${(n / 1000).toFixed(n >= 100_000 ? 0 : 1).replace(/\.0$/, '')}k`)
const shortDate = (date: string) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' })

test('shows no use before anything has run', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Usage', exact: true }).click()
  await expect(text(page, 'Tokens used in the last 7 days')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByRole('button', { name: '7 days', exact: true })).toHaveAttribute('aria-pressed', 'true')
  expect(await aria(page)).toMatch(/Tokens per day\./)

  const { body } = await app.api('GET', '/usage?days=7')
  expect(body.days).toHaveLength(7)
  expect(body.days.every((day: Day) => day.input_tokens + day.output_tokens === 0)).toBe(true)
  expect(body.total_tokens).toBe(0)
})

test('counts a chat reply', async ({ page }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Count my tokens')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
})

test('shows the range total, split by source', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Usage', exact: true }).click()
  await page.getByRole('button', { name: '14 days', exact: true }).click()
  await expect(text(page, 'Tokens used in the last 14 days')).toBeVisible()
  await expect(page.getByRole('list', { name: 'Legend' })).toBeVisible()

  const { body } = await app.api('GET', '/usage?days=14')
  expect(body.days).toHaveLength(14)
  expect(body.total_tokens).toBeGreaterThan(0)
  const today: Day = body.days.at(-1)
  expect(today.input_tokens).toBeGreaterThan(0)
  expect(today.output_tokens).toBeGreaterThan(0)
  expect(today.task_tokens + today.chat_tokens).toBe(today.input_tokens + today.output_tokens)
  expect(today.chat_tokens).toBeGreaterThan(0)
})

test('labels a month at its ends without cutting the dates short', async ({ page, app }) => {
  await page.getByRole('button', { name: '30 days', exact: true }).click()
  await expect(text(page, 'Tokens used in the last 30 days')).toBeVisible()
  const cut = await page.locator('figure span').evaluateAll((spans) =>
    spans.filter((s) => s.textContent && s.scrollWidth > s.clientWidth).map((s) => s.textContent),
  )
  expect(cut).toEqual([])
  const { body } = await app.api('GET', '/usage?days=30')
  await expect(text(page, shortDate(body.days[0].date))).toBeVisible()
  await expect(text(page, shortDate(body.days.at(-1).date))).toBeVisible()
})

test('counts only input or output tokens', async ({ page, app }) => {
  const { body } = await app.api('GET', '/usage?days=30')
  const sum = (key: keyof Day) => body.days.reduce((total: number, day: Day) => total + (day[key] as number), 0)
  for (const [button, key] of [['Input', 'input_tokens'], ['Output', 'output_tokens']] as const) {
    await page.getByRole('button', { name: button, exact: true }).click()
    await expect(text(page, `${button} tokens used in the last 30 days`)).toBeVisible()
    await expect(page.getByRole('button', { name: button, exact: true })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.locator('[data-slot=card-title]').first()).toHaveText(compact(sum(key)))
  }
  const today: Day = body.days.at(-1)
  expect(today.chat_input_tokens + today.task_input_tokens).toBe(today.input_tokens)
  expect(today.chat_output_tokens + today.task_output_tokens).toBe(today.output_tokens)
  await page.getByRole('button', { name: 'All', exact: true }).click()
  await expect(text(page, 'Tokens used in the last 30 days')).toBeVisible()
})
