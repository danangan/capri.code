import type { Page } from '@playwright/test'
import type { App } from './support/app'
import { expect, setUpApp, test, text } from './support/test'

setUpApp()

const plaintext = (app: App) => app.db("SELECT name, value LIKE '%sk-verify%' AS plaintext FROM agent_secrets")

async function newSecret(page: Page, name: string, description: string, value: string) {
  await page.getByRole('link', { name: 'New secret', exact: true }).click()
  await page.getByLabel('Name', { exact: true }).fill(name)
  await page.getByLabel('Description', { exact: true }).fill(description)
  await page.getByLabel('Value', { exact: true }).fill(value)
  await page.getByRole('button', { name: 'Save', exact: true }).click()
}

const openTab = async (page: Page) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await page.getByRole('link', { name: 'Secrets', exact: true }).click()
}

test('opens empty', async ({ page }) => {
  await openTab(page)
  await expect(text(page, 'No secrets yet')).toBeVisible()
})

test('adds one without showing or storing its value', async ({ page, app }) => {
  await newSecret(page, 'OPENAI_API_KEY', 'The OpenAI key the evals run with', 'sk-verify-secret-value')
  await expect(text(page, 'The OpenAI key the evals run with')).toBeVisible()
  await expect(text(page, 'OPENAI_API_KEY')).toBeVisible()
  await expect(text(page, 'sk-verify-secret-value')).toBeHidden()
  const { body } = await app.api('GET', '/secrets')
  expect(!JSON.stringify(body).includes('sk-verify'), JSON.stringify(body)).toBeTruthy()
  await expect.poll(() => plaintext(app)).toEqual([{ name: 'OPENAI_API_KEY', plaintext: 0 }])
})

test('renames it without a value', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Edit OPENAI_API_KEY', exact: true }).click()
  await expect(text(page, 'Edit OPENAI_API_KEY')).toBeVisible()
  await page.getByLabel('Name', { exact: true }).fill('OPENAI_KEY')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(text(page, 'OPENAI_KEY')).toBeVisible()
  await expect.poll(() => plaintext(app)).toEqual([{ name: 'OPENAI_KEY', plaintext: 0 }])
})

test('lets the agent list names but not values', async ({ page, app }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill('Which keys [secrets]')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Stub reply: secrets')).toBeVisible({ timeout: 30_000 })
  const rows = app.db("SELECT content LIKE '%OPENAI_KEY%' AS lists_name, content LIKE '%sk-verify%' AS leaks_value FROM chat_messages WHERE content LIKE 'Stub reply: secrets%'")
  expect(rows).toEqual([{ lists_name: 1, leaks_value: 0 }])
  await openTab(page)
})

test('refuses a duplicate name', async ({ page }) => {
  await newSecret(page, 'OPENAI_KEY', 'Again', 'x')
  await expect(text(page, 'Another secret has this name')).toBeVisible()
})

test("refuses a name that isn't a variable's", async ({ page }) => {
  await page.getByRole('link', { name: 'All secrets', exact: true }).click()
  await newSecret(page, 'not a name', 'Bad', 'x')
  await expect(text(page, 'The name must be an environment variable’s name')).toBeVisible()
})

test('deletes it', async ({ page, app }) => {
  await page.getByRole('link', { name: 'All secrets', exact: true }).click()
  await page.getByRole('button', { name: 'Delete OPENAI_KEY', exact: true }).click()
  await expect(text(page, 'Delete OPENAI_KEY?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'No secrets yet')).toBeVisible()
  expect(app.db('SELECT COUNT(*) AS n FROM agent_secrets')).toEqual([{ n: 0 }])
})
