import { expect, overflows, setUpApp, test, text } from './support/test'
import type { Page } from '@playwright/test'

setUpApp()

const html = (page: Page) => page.locator('html')
const dark = /(^|\s)dark(\s|$)/
const button = (page: Page, name: string) => page.getByRole('button', { name, exact: true })

test('follows the system theme', async ({ page }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model (default)')).toBeVisible()
  await page.emulateMedia({ colorScheme: 'dark' })
  await expect(html(page)).toHaveClass(dark)
  await page.emulateMedia({ colorScheme: 'light' })
  await expect(html(page)).not.toHaveClass(dark)
  await expect(button(page, 'System theme')).toHaveAttribute('aria-pressed', 'true')
})

test('chooses dark over a light system', async ({ page }) => {
  await button(page, 'Dark theme').click()
  await expect(html(page)).toHaveClass(dark)
  await expect(button(page, 'Dark theme')).toHaveAttribute('aria-pressed', 'true')
})

test('shows code in dark, with a brand-coloured link', async ({ page }) => {
  await page.getByLabel('Message', { exact: true }).fill('Show a function [code]')
  await button(page, 'Send').click()
  await expect(text(page, 'Stub reply: code')).toBeVisible({ timeout: 30_000 })
  const background = (selector: string) => page.locator(selector).first().evaluate((el) => getComputedStyle(el).backgroundColor)
  expect(await background('main pre')).not.toBe(await background('main'))
  const link = page.getByRole('main').getByRole('link', { name: 'the docs', exact: true })
  // Not the browser's default blue
  expect(await link.evaluate((el) => getComputedStyle(el).color)).not.toBe('rgb(0, 0, 238)')
})

test('keeps the choice after a reload', async ({ page }) => {
  await page.reload()
  await expect(text(page, 'Stub reply: code')).toBeVisible()
  await expect(html(page)).toHaveClass(dark)
})

test('chooses light over a dark system', async ({ page }) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  await button(page, 'Light theme').click()
  await expect(html(page)).not.toHaveClass(dark)
})

test('follows the system again', async ({ page }) => {
  await button(page, 'System theme').click()
  await expect(html(page)).toHaveClass(dark)
})

test("tells the window's title bar the theme", async ({ app }) => {
  expect(app.windowThemes).toEqual([null, 'dark', 'dark', 'light', null])
})

test('fits a small window', async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 700 })
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'Connect GitHub to choose repositories')).toBeVisible()
  expect(await overflows(page)).toBe(false)
  await page.setViewportSize({ width: 480, height: 600 })
  expect(await overflows(page)).toBe(false)
  await button(page, 'Menu').click()
  await page.getByRole('link', { name: 'Show a function [code]', exact: true }).click()
  await expect(text(page, 'Stub reply: code')).toBeVisible()
  expect(await overflows(page)).toBe(false)
  await button(page, 'Menu').click()
  await button(page, 'Light theme').click()
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'Task options')).toBeVisible()
  expect(await overflows(page)).toBe(false)
})
