import type { Page } from '@playwright/test'
import type { App } from './support/app'
import { aria, expect, setUpApp, test, text } from './support/test'

setUpApp()

const config = async (app: App) => (await app.api('GET', '/config')).body
const checked = async (page: Page, name: string) => new RegExp(`checkbox "${name}" \\[checked\\]`).test(await aria(page))

test('opens with About last and section links', async ({ page }) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM server')).toBeVisible()
  const titles = await page.locator('[data-slot=card-title]').allTextContents()
  const order = ['LLM server', 'Agent', 'GitHub', 'Sandbox', 'About'].map((name) => titles.indexOf(name))
  expect(order.every((at) => at >= 0), `missing a section in ${titles}`).toBeTruthy()
  expect([...order].sort((a, b) => a - b)).toEqual(order)
  expect(titles.at(-1)).toBe('About')
  expect(await aria(page)).toMatch(/navigation "Sections"/)

  await page.getByRole('button', { name: 'About', exact: true }).click()
  await expect(text(page, 'Development build')).toBeVisible()
  expect(await page.evaluate('location.hash')).toMatch(/^#\/settings$/)
})

test('turns update checks off and back on', async ({ page, app }) => {
  await expect(text(page, 'Updates')).toBeVisible()
  await text(page, 'Check for updates automatically', { exact: true }).click()
  await page.getByRole('button', { name: 'Save Updates', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).updater.enabled).toEqual(false)
  await page.reload()
  await expect(text(page, 'Updates')).toBeVisible()
  expect(await checked(page, 'Check for updates automatically')).toBe(false)

  await text(page, 'Check for updates automatically', { exact: true }).click()
  await page.getByRole('button', { name: 'Save Updates', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).updater.enabled).toEqual(true)
})

test('shows a source build as a development build', async ({ page, app }) => {
  await expect(text(page, 'Development build')).toBeVisible()
  const { body } = await app.api('GET', '/healthz')
  expect(body.version ?? null).toBe(null)
})

test('saves a new key without showing it', async ({ page, app }) => {
  await page.getByLabel('API key', { exact: true }).fill('verify-key-2')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Saved')).toBeVisible()
  await expect(page.locator('#llm-api-key')).toHaveValue('')

  await page.reload()
  await expect(text(page, 'LLM server')).toBeVisible()
  expect(JSON.stringify(await config(app))).not.toMatch(/verify-key-2/)
  expect(app.db("SELECT config LIKE '%verify-key-2%' AS key_is_plaintext FROM user_config")).toEqual([
    { key_is_plaintext: 0 },
  ])
})

test('uses the new key', async ({ page, app }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Check the key')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
  expect(app.llmRequests().map((r) => r.auth)).toContain('Bearer verify-key-2')
})

test('chooses the default model', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'Default model')).toBeVisible()
  await page.getByRole('combobox', { name: 'Default model', exact: true }).click()
  await page.getByRole('option', { name: 'verify-model-2', exact: true }).click()
  await page.getByRole('button', { name: 'Save Agent', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  expect(app.db(`SELECT config LIKE '%"default_model":"verify-model-2"%' AS model FROM user_config`)).toEqual([{ model: 1 }])
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model-2 (default)')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'verify-model-2 (default)')).toBeVisible({ timeout: 15_000 })
})

test('needs the key again to change only the URL', async ({ page, app }) => {
  const before = (await config(app)).llm.api_url
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM server')).toBeVisible()
  await page.getByLabel('API URL', { exact: true }).fill('http://127.0.0.1:9/v1')
  await page.keyboard.press('Enter')
  await expect.poll(async () => (await config(app)).llm.api_url).toEqual(before)
})

test('warns before turning the sandbox off, and discards an unsaved change', async ({ page, app }) => {
  await page.getByRole('checkbox', { name: 'Enable sandbox mode', exact: true }).click()
  await expect(text(page, 'Without the sandbox, the agent runs directly on your computer')).toBeVisible()
  await page.reload()
  await expect(text(page, 'LLM server')).toBeVisible()
  await expect(text(page, 'Without the sandbox, the agent runs directly on your computer')).toBeHidden()
  expect(await checked(page, 'Enable sandbox mode')).toBe(true)
  await expect.poll(async () => (await config(app)).sandbox.enabled).toEqual(true)
})

test('sets how many runs happen at once', async ({ page, app }) => {
  await page.getByLabel('Tasks at once', { exact: true }).selectOption({ label: '3' })
  await page.getByRole('button', { name: 'Save Task runs', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).worker.max_concurrent_runs).toEqual(3)
  expect(app.db(`SELECT config LIKE '%"max_concurrent_runs":3%' AS runs_is_3, config LIKE '%"max_concurrent_runs":1%' AS runs_is_1 FROM user_config`)).toEqual([{ runs_is_3: 1, runs_is_1: 0 }])

  await page.reload()
  await expect(text(page, 'Tasks at once')).toBeVisible()
  expect(await page.evaluate("document.getElementById('max-concurrent-runs').value")).toBe('3')
  await page.getByLabel('Tasks at once', { exact: true }).selectOption({ label: '1' })
  await page.getByRole('button', { name: 'Save Task runs', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).worker.max_concurrent_runs).toEqual(1)
})

test('turns the quit warning off and on', async ({ page, app }) => {
  await page.getByRole('checkbox', { name: 'Warn me before quitting', exact: true }).click()
  await page.getByRole('button', { name: 'Save Quitting', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).quit_warning.disabled).toEqual(true)
  expect(app.db(`SELECT config LIKE '%"disabled":true%' AS quit_warning_off FROM user_config`)).toEqual([
    { quit_warning_off: 1 },
  ])
  await page.getByRole('checkbox', { name: 'Warn me before quitting', exact: true }).click()
  await page.getByRole('button', { name: 'Save Quitting', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).quit_warning.disabled).toEqual(false)
})

test('reports nothing running for the quit warning', async ({ app }) => {
  const { body } = await app.api('GET', '/status')
  expect(body.running).toBe(false)
})

test('saves a GitHub token without showing it', async ({ page, app }) => {
  await page.getByLabel('Personal access token', { exact: true }).fill('verify-github-token')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).github).toEqual({ signature_ids: true })
  expect(app.db("SELECT config LIKE '%verify-github-token%' AS token_is_plaintext FROM user_config")).toEqual([
    { token_is_plaintext: 0 },
  ])
  await page.reload()
  await expect(text(page, 'LLM server')).toBeVisible()
})

test('turns the id lines off and back on', async ({ page, app }) => {
  await page.getByRole('checkbox', { name: 'Task/Chat info in Pull Request', exact: true }).click()
  await page.getByRole('button', { name: 'Save GitHub', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).github.signature_ids).toEqual(false)
  await page.reload()
  await expect(text(page, 'LLM server')).toBeVisible()
  expect(await checked(page, 'Task/Chat info in Pull Request')).toBe(false)

  await page.getByRole('checkbox', { name: 'Task/Chat info in Pull Request', exact: true }).click()
  await page.getByRole('button', { name: 'Save GitHub', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).github.signature_ids).toEqual(true)
})

test('keeps the saved key when the field is blank', async ({ page }) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM server')).toBeVisible()
  await page.getByLabel('API key', { exact: true }).fill('   ')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Saved')).toBeVisible()
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Still works')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
})

test('refuses blank values in the API', async ({ app }) => {
  const llm = await app.api('PUT', '/config/llm', { api_url: app.llmUrl, api_key: '   ' })
  expect(llm.status).toBe(422)
  expect(JSON.stringify(llm.body)).toMatch(/api_key must not be empty/)
  const agent = await app.api('PUT', '/config/agent', { default_model: '   ' })
  expect(agent.status).toBe(422)
  expect(JSON.stringify(agent.body)).toMatch(/default_model must not be empty/)
})
