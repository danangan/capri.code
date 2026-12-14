import type { Page } from '@playwright/test'
import { expect, setUpApp, test, text } from './support/test'

setUpApp()

async function newIntegration(page: Page, name: string, description: string, url: string, secret: string) {
  await page.getByRole('link', { name: 'New API integration', exact: true }).click()
  await expect(text(page, 'Authentication method')).toBeVisible()
  await page.getByLabel('Name', { exact: true }).fill(name)
  await page.getByLabel('Description', { exact: true }).fill(description)
  await page.getByLabel('Base URL', { exact: true }).fill(url)
  await page.getByLabel('Secret', { exact: true }).fill(secret)
  await page.getByRole('button', { name: 'Save New API integration', exact: true }).click()
}

async function chat(page: Page, message: string, reply: string) {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await page.getByLabel('Message', { exact: true }).fill(message)
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  await expect(text(page, reply)).toBeVisible({ timeout: 60_000 })
}

const openTab = async (page: Page) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await page.getByRole('link', { name: 'API integrations', exact: true }).click()
}

test('opens empty', async ({ page }) => {
  await openTab(page)
  await expect(text(page, 'No API integrations yet')).toBeVisible()
})

test('gives the agent no tools without one', async ({ page }) => {
  await chat(page, 'Before [api]', 'Stub reply: no API integrations')
})

test('adds one', async ({ page }) => {
  await openTab(page)
  await newIntegration(page, 'GitLab', 'Issues and merge requests', 'https://gitlab.example.com/api/v4/', 'glpat-verify-secret')
  await expect(text(page, 'Issues and merge requests')).toBeVisible()
  await expect(text(page, 'https://gitlab.example.com/api/v4 · Bearer token')).toBeVisible()
})

test('keeps the secret out of the API and encrypted', async ({ app }) => {
  const { body } = await app.api('GET', '/api-integrations')
  expect(!JSON.stringify(body).includes('glpat'), JSON.stringify(body)).toBeTruthy()
  expect(!JSON.stringify(body).includes('"secret"'), JSON.stringify(body)).toBeTruthy()
  expect(app.db("SELECT name, secret LIKE '%glpat%' AS plaintext FROM api_integrations")).toEqual([{ name: 'GitLab', plaintext: 0 }])
})

test('lets the agent discover it', async ({ page, app }) => {
  await chat(page, 'Which APIs [api]', 'Stub reply: APIs')
  await expect(text(page, 'Issues and merge requests')).toBeVisible()
  await expect(text(page, 'https://gitlab.example.com/api/v4')).toBeVisible()
  const [reply] = app.db("SELECT content FROM chat_messages WHERE content LIKE 'Stub reply: APIs%'")
  expect(reply.content).not.toContain('glpat')
  const tools = app.llmRequests().filter((r) => r.scenario === 'api').map((r) => r.tools)
  expect(tools.some((t) => t.includes('discover_api_integrations') && t.includes('authenticated_curl')), JSON.stringify(tools)).toBe(true)
})

test('refuses a duplicate name', async ({ page }) => {
  await openTab(page)
  await newIntegration(page, 'GitLab', 'Again', 'https://a.example.com', 'x')
  await expect(text(page, 'Another API integration has this name')).toBeVisible()
})

test('deletes it', async ({ page, app }) => {
  await page.getByRole('link', { name: 'All API integrations', exact: true }).click()
  await page.getByRole('button', { name: 'Delete GitLab', exact: true }).click()
  await expect(text(page, 'Delete GitLab?')).toBeVisible()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'No API integrations yet')).toBeVisible()
  expect(app.db('SELECT COUNT(*) AS n FROM api_integrations')).toEqual([{ n: 0 }])
})
