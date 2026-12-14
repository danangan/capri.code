import type { Page } from '@playwright/test'
import type { App } from './support/app'
import { aria, expect, setUpApp, test, text } from './support/test'

setUpApp()

interface Config {
  providers: { name: string; type: string; api_url: string }[]
  github: { signature_ids: boolean } | null
  sandbox: { enabled: boolean }
  worker: { max_concurrent_runs: number }
  updater: { enabled: boolean }
  quit_warning: { disabled: boolean }
}

const config = async (app: App) => (await app.api('GET', '/config')).body as Config
const checked = async (page: Page, name: string) => new RegExp(`checkbox "${name}" \\[checked\\]`).test(await aria(page))

test('opens with About last and section links', async ({ page }) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM providers')).toBeVisible()
  const titles = await page.locator('[data-slot=card-title]').allTextContents()
  const order = ['LLM providers', 'Agent', 'GitHub', 'Sandbox', 'About'].map((name) => titles.indexOf(name))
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
  await page.getByRole('button', { name: 'Edit verify', exact: true }).click()
  await page.getByLabel('API key', { exact: true }).fill('verify-key-2')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Saved')).toBeVisible({ timeout: 15_000 })

  // It isn't shown again, and the settings don't carry it back
  await page.getByRole('button', { name: 'Edit verify', exact: true }).click()
  await expect(page.locator('#provider-api-key')).toHaveValue('')
  await page.getByRole('button', { name: 'Cancel', exact: true }).click()
  await page.reload()
  await expect(text(page, 'LLM providers')).toBeVisible()
  expect(JSON.stringify(await config(app))).not.toMatch(/verify-key-2/)
  expect(app.db("SELECT config LIKE '%verify-key-2%' AS key_is_plaintext FROM user_config")).toEqual([
    { key_is_plaintext: 0 },
  ])
})

test('adds a provider and deletes it', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Add provider', exact: true }).click()
  await page.getByLabel('Label', { exact: true }).fill('extra')
  await page.getByLabel('API URL', { exact: true }).fill(app.llmUrl)
  await page.getByLabel('API key', { exact: true }).fill('extra-key')
  await page.getByRole('button', { name: 'Add provider', exact: true }).click()
  // A 201 without a body shouldn't surface WebKit's json() error
  await expect(text(page, 'Saved')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByLabel('Label', { exact: true })).toBeHidden()
  await expect.poll(async () => (await config(app)).providers.map((p) => p.name)).toEqual(['verify', 'extra'])

  await page.getByRole('button', { name: 'Delete extra', exact: true }).click()
  await expect(text(page, 'Delete extra?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect.poll(async () => (await config(app)).providers.map((p) => p.name)).toEqual(['verify'])
})

test('suggests a name and URL for the provider type, and sends that type its headers', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Add provider', exact: true }).click()
  await page.getByLabel('Provider', { exact: true }).selectOption({ label: 'Anthropic' })
  await expect(page.getByLabel('Label', { exact: true })).toHaveValue('anthropic')
  await expect(page.getByLabel('API URL', { exact: true })).toHaveValue('https://api.anthropic.com/v1')
  await page.getByLabel('Provider', { exact: true }).selectOption({ label: 'OpenCode Go' })
  await expect(page.getByLabel('Label', { exact: true })).toHaveValue('opencode-go')
  await expect(page.getByLabel('API URL', { exact: true })).toHaveValue('https://opencode.ai/inference/go/v1')
  await page.getByLabel('Provider', { exact: true }).selectOption({ label: 'Anthropic' })

  // The stub stands in for Anthropic
  await page.getByLabel('API URL', { exact: true }).fill(app.llmUrl)
  await page.getByLabel('API key', { exact: true }).fill('claude-key')
  await page.getByRole('button', { name: 'Add provider', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('· Anthropic')).toBeVisible()
  await expect
    .poll(async () => (await config(app)).providers.map(({ name, type }) => ({ name, type })))
    .toEqual([
      { name: 'verify', type: 'openai' },
      { name: 'anthropic', type: 'anthropic' },
    ])

  expect((await app.api('POST', '/chats', { message: 'Check the headers', model: 'anthropic/verify-model' })).status).toBe(200)
  const reached = () =>
    app.llmRequests().find((r) => r.path === '/v1/chat/completions' && r.headers?.['x-api-key'] === 'claude-key')
  await expect.poll(reached, { timeout: 30_000 }).toBeTruthy()
  expect(reached()).toMatchObject({ model: 'verify-model', headers: { 'anthropic-version': '2023-06-01' } })
  expect(reached().auth).toBeUndefined()
  expect(app.llmRequests().some((r) => r.path === '/v1/models?limit=1000' && r.headers?.['x-api-key'] === 'claude-key')).toBe(true)

  // Changing the type keeps the key, and the gateway uses the new type's headers next time
  await page.getByRole('button', { name: 'Edit anthropic', exact: true }).click()
  await page.getByLabel('Provider', { exact: true }).selectOption({ label: 'OpenAI-compatible endpoint' })
  await expect(page.getByLabel('API URL', { exact: true })).toHaveValue(app.llmUrl)
  await page.getByRole('button', { name: 'Save provider', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible({ timeout: 15_000 })
  await expect.poll(async () => (await config(app)).providers.find((p) => p.name === 'anthropic')?.type).toBe('openai')
  expect((await app.api('POST', '/chats', { message: 'Check the new headers', model: 'anthropic/verify-model' })).status).toBe(200)
  const bearer = () =>
    app.llmRequests().find((r) => r.path === '/v1/chat/completions' && r.auth === 'Bearer claude-key')
  await expect.poll(bearer, { timeout: 30_000 }).toBeTruthy()
  expect(bearer().headers?.['x-api-key']).toBeUndefined()

  expect((await app.api('DELETE', '/config/providers/anthropic')).status).toBe(204)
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
  expect(app.db(`SELECT config LIKE '%"default_model":"verify/verify-model-2"%' AS model FROM user_config`)).toEqual([{ model: 1 }])
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model-2 (default)')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'verify-model-2 (default)')).toBeVisible({ timeout: 15_000 })
})

test('needs the key again to change only the URL', async ({ page, app }) => {
  const before = (await config(app)).providers[0].api_url
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM providers')).toBeVisible()
  await page.getByRole('button', { name: 'Edit verify', exact: true }).click()
  await page.getByLabel('API URL', { exact: true }).fill('http://127.0.0.1:9/v1')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Enter the API key, which is required for a new URL')).toBeVisible()
  expect((await config(app)).providers[0].api_url).toEqual(before)
})

test('warns before turning the sandbox off, and discards an unsaved change', async ({ page, app }) => {
  await page.getByRole('checkbox', { name: 'Enable sandbox mode', exact: true }).click()
  await expect(text(page, 'Without the sandbox, the agent runs directly on your computer')).toBeVisible()
  await page.reload()
  await expect(text(page, 'LLM providers')).toBeVisible()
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
  await expect(text(page, 'LLM providers')).toBeVisible()
})

test('turns the id lines off and back on', async ({ page, app }) => {
  await page.getByRole('checkbox', { name: 'Task/Chat info in Pull Request', exact: true }).click()
  await page.getByRole('button', { name: 'Save GitHub', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).github?.signature_ids).toEqual(false)
  await page.reload()
  await expect(text(page, 'LLM providers')).toBeVisible()
  expect(await checked(page, 'Task/Chat info in Pull Request')).toBe(false)

  await page.getByRole('checkbox', { name: 'Task/Chat info in Pull Request', exact: true }).click()
  await page.getByRole('button', { name: 'Save GitHub', exact: true }).click()
  await expect(text(page, 'Saved')).toBeVisible()
  await expect.poll(async () => (await config(app)).github?.signature_ids).toEqual(true)
})

test('keeps the saved key when the field is blank', async ({ page }) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM providers')).toBeVisible()
  await page.getByRole('button', { name: 'Edit verify', exact: true }).click()
  await page.getByLabel('API key', { exact: true }).fill('   ')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Saved')).toBeVisible()
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Still works')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
})

test('refuses blank values in the API', async ({ app }) => {
  const provider = await app.api('POST', '/config/providers', {
    name: 'blank',
    api_url: app.llmUrl,
    api_key: '   ',
  })
  expect(provider.status).toBe(422)
  expect(JSON.stringify(provider.body)).toMatch(/Enter the API key/)
  const agent = await app.api('PUT', '/config/agent', { default_model: '   ' })
  expect(agent.status).toBe(422)
  expect(JSON.stringify(agent.body)).toMatch(/default_model must not be empty/)
})
