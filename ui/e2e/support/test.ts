import path from 'node:path'
import { test as base, expect, type Locator, type Page } from '@playwright/test'
import { App } from './app'

let current: App | undefined

/** Polling and a few clicks stay far below this. */
const MAX_REQUESTS_PER_SECOND = 30

/**
 * Gives the spec file its own isolated app, started before its first test and stopped after
 * its last. Its tests share the app and page, in order, as one journey.
 */
export function setUpApp() {
  test.describe.configure({ mode: 'serial' })
  test.beforeAll(async ({ browser }, info) => {
    info.setTimeout(300_000)
    // Run names are 1-16 of a-z, 0-9 and -
    const name = `e2e-${path.basename(info.file, '.e2e.ts')}`.slice(0, 16).replace(/-$/, '')
    current = await App.start(browser, name)
  })
  test.afterAll(async () => {
    await current?.stop()
    current = undefined
  })
}

export const test = base.extend<{ app: App }>({
  // eslint-disable-next-line no-empty-pattern
  app: async ({}, use) => {
    if (!current) throw new Error('Call setUpApp() in the spec file')
    await use(current)
  },
  page: async ({ app }, use, info) => {
    const startedAt = Date.now()
    const sent = app.requests.length
    await use(app.page)
    // A render loop that refetches shows up as a flood of requests, whatever the test checks
    // Over at least 3 seconds, so a reload's burst in a short test isn't one
    const perSecond = (app.requests.length - sent) / Math.max(3, (Date.now() - startedAt) / 1000)
    expect(perSecond, `${Math.round(perSecond)} API requests a second`).toBeLessThan(MAX_REQUESTS_PER_SECOND)
    if (info.status !== info.expectedStatus) {
      await info.attach('page', { body: await app.page.screenshot(), contentType: 'image/png' })
      await info.attach('aria', { body: await app.page.locator('body').ariaSnapshot(), contentType: 'text/plain' })
    }
  },
})

export { expect }

/** The first visible element with this text, as a user would look for it. */
export const text = (page: Page, value: string | RegExp, options?: { exact?: boolean }) =>
  page.getByText(value, options).filter({ visible: true }).first()

/** Opens the link in the main area that contains this text, such as a history row. */
export const openRow = (page: Page, value: string) =>
  page.getByRole('main').getByRole('link').filter({ hasText: value }).click()

/** A link or button in the sidebar's main navigation, for names the page also has. */
export const nav = (page: Page) => page.getByRole('navigation', { name: 'Main' })

/** Goes to a route without reloading, as a link in the app does. */
export const goTo = (page: Page, hash: string) =>
  page.evaluate((value) => {
    window.location.hash = value
  }, hash)

/** Whether anything makes the page scroll sideways. */
export const overflows = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth)

/** The page's ARIA tree, for checks on names, states and order. */
export const aria = (page: Page) => page.locator('body').ariaSnapshot()

/** Drags a link onto another with the mouse, holding over the target first, as people often do. */
export async function dragLink(page: Page, from: Locator, to: Locator, holdMs = 0) {
  const source = await from.boundingBox()
  const target = await to.boundingBox()
  if (!source || !target) throw new Error('Both links must be visible')
  await page.mouse.move(source.x + source.width / 2, source.y + source.height / 2)
  await page.mouse.down()
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2, { steps: 10 })
  if (holdMs) await page.waitForTimeout(holdMs)
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2 + 1)
  await page.mouse.up()
}
