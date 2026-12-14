import type { Page } from '@playwright/test'
import { aria, dragLink, expect, nav, openRow, overflows, setUpApp, test, text } from './support/test'

setUpApp()

/** The text of the links marked as the open page. */
const current = async (page: Page) => (await page.locator('[aria-current=page]').allTextContents()).map((t) => t.trim())

/** Where each name is in the snapshot, to check their order. */
const order = (tree: string, names: string[]) => names.map((name) => tree.indexOf(`"${name}"`))

test('lists the menu in order', async ({ page }) => {
  const tree = await aria(page)
  const at = order(tree, ['New chat', 'New task', 'Skills', 'Recent chats', 'All chats', 'Recent tasks', 'All tasks', 'Usage', 'Settings'])
  expect(at.every((i) => i >= 0), `missing in:\n${tree}`).toBe(true)
  expect([...at].sort((a, b) => a - b)).toEqual(at)
  expect(tree).toMatch(/navigation "App"/)
})

test('opens each page from the menu', async ({ page }) => {
  await page.getByRole('link', { name: 'All chats', exact: true }).click()
  await expect(text(page, 'No chats yet.')).toBeVisible()
  expect(await current(page)).toEqual(['All chats'])
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await expect(text(page, 'No tasks yet.')).toBeVisible()
  expect(await current(page)).toEqual(['All tasks'])
  await nav(page).getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'Connect GitHub to choose repositories')).toBeVisible()
  await nav(page).getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'Task options')).toBeVisible()
  await page.getByRole('link', { name: 'Skills', exact: true }).click()
  await expect(text(page, 'No skills yet.')).toBeVisible()
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM providers')).toBeVisible()
  expect(await current(page)).toEqual(['Settings', 'General'])
})

test('opens every settings page', async ({ page }) => {
  await page.getByRole('link', { name: 'API integrations', exact: true }).click()
  await expect(text(page, 'No API integrations yet')).toBeVisible()
  expect(await current(page)).toEqual(['Settings', 'API integrations'])
  await page.getByRole('link', { name: 'Secrets', exact: true }).click()
  await expect(text(page, 'No secrets yet')).toBeVisible()
  expect(await current(page)).toEqual(['Settings', 'Secrets'])
  await page.getByRole('link', { name: 'API integrations', exact: true }).click()
  await page.getByRole('link', { name: 'New API integration', exact: true }).click()
  await expect(text(page, 'Authentication method')).toBeVisible()
  expect(await current(page)).toEqual(['Settings', 'API integrations'])
})

test('lists the latest tasks and remembers which lists are open', async ({ page, app }) => {
  expect((await app.api('POST', '/chats', { message: 'Talk about menus', model: 'verify/verify-model' })).status).toBe(200)
  for (let i = 1; i <= 6; i++) {
    const res = await app.api('POST', '/tasks', { instruction: `Recent job ${i}`, repos: ['verify/example'], schedule: '0 9 * * 1', model: 'verify/verify-model' })
    expect(res.status).toBe(202)
  }
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'Recent job 6')).toBeVisible({ timeout: 15_000 })
  await expect(text(page, 'Recent job 2')).toBeVisible()
  await expect(text(page, 'Recent job 1')).toBeHidden()
  await page.getByRole('link', { name: 'Talk about menus', exact: true }).click()
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })

  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await page.getByRole('button', { name: 'Recent chats', exact: true }).click()
  await expect(text(page, 'Talk about menus')).toBeHidden()
  await expect(text(page, 'Recent job 6')).toBeVisible()
  await page.getByRole('button', { name: 'Recent tasks', exact: true }).click()
  await expect(text(page, 'Recent job 6')).toBeHidden()
  await page.getByRole('button', { name: 'Recent chats', exact: true }).click()
  await expect(text(page, 'Talk about menus')).toBeVisible()
  await page.reload()
  await expect(text(page, 'Talk about menus')).toBeVisible()
  await expect(text(page, 'Recent job 6')).toBeHidden()
  await page.getByRole('button', { name: 'Recent tasks', exact: true }).click()
  await expect(text(page, 'Recent job 6')).toBeVisible()
})

test('pins a chat and a task, past a reload and an API restart', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Options for Talk about menus', exact: true }).first().click()
  await page.getByRole('button', { name: 'Pin', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeVisible()
  await page.getByRole('button', { name: 'Options for Recent job 6', exact: true }).first().click()
  await page.getByRole('button', { name: 'Pin', exact: true }).click()
  // The next task takes the pinned one's place in Recent tasks
  await expect(text(page, 'Recent job 1')).toBeVisible({ timeout: 15_000 })
  await page.reload()
  await expect(text(page, 'Pinned items')).toBeVisible()
  await app.restart('api')
  await expect(text(page, 'Pinned items')).toBeVisible()
  expect(app.db('SELECT title, pinned, pinned_at IS NOT NULL AS has_pinned_at FROM chats UNION ALL SELECT title, pinned, pinned_at IS NOT NULL FROM tasks WHERE pinned = 1')).toEqual([{ title: 'Talk about menus', pinned: 1, has_pinned_at: 1 }, { title: null, pinned: 1, has_pinned_at: 1 }])
})

test('renames, moves and edits from the menu', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Options for Talk about menus', exact: true }).first().click()
  await page.getByRole('button', { name: 'Rename', exact: true }).click()
  await page.getByLabel('Title', { exact: true }).fill('Menu talk')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(text(page, 'Menu talk')).toBeVisible()
  expect(app.db('SELECT title FROM chats')).toEqual([{ title: 'Menu talk' }])
  await page.getByRole('button', { name: 'Options for Menu talk', exact: true }).first().click()
  await page.getByRole('button', { name: 'Move down', exact: true }).click()
  await expect.poll(async () => {
    const tree = await aria(page)
    return tree.indexOf('"Options for Recent job 6"') < tree.indexOf('"Options for Menu talk"')
  }).toEqual(true)
  await page.getByRole('button', { name: 'Options for Recent job 6', exact: true }).first().click()
  await page.getByRole('link', { name: 'Edit', exact: true }).click()
  await expect(text(page, 'Save changes')).toBeVisible()

  await page.getByRole('button', { name: 'Options for Menu talk', exact: true }).first().click()
  await page.getByRole('button', { name: 'Rename', exact: true }).click()
  await page.getByLabel('Title', { exact: true }).fill('Talk about menus')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(text(page, 'Talk about menus')).toBeVisible()
})

test('reorders the pinned items by dragging', async ({ page, app }) => {
  // The task is first, since the chat moved down. Hold the chat over it past a sidebar refresh.
  const pinned = page.getByRole('list', { name: 'Pinned items' })
  const link = (name: string) => pinned.getByRole('link', { name, exact: true })
  await dragLink(page, link('Talk about menus'), link('Scheduled Recent job 6'), 6_000)
  await page.reload()
  await expect(text(page, 'Pinned items')).toBeVisible()
  const order = app.db('SELECT title, pinned_at FROM chats WHERE pinned = 1 UNION ALL SELECT instruction, pinned_at FROM tasks WHERE pinned = 1 ORDER BY pinned_at')
  expect(order.map((r) => r.title)).toEqual(['Talk about menus', 'Recent job 6'])
})

test('unpins and deletes from the pinned list', async ({ page, app }) => {
  await page.getByRole('button', { name: 'Options for Talk about menus', exact: true }).first().click()
  await page.getByRole('button', { name: 'Unpin', exact: true }).click()
  await expect.poll(() => app.db('SELECT COUNT(*) AS n FROM chats WHERE pinned = 1')[0].n).toEqual(0)
  await page.getByRole('button', { name: 'Options for Recent job 6', exact: true }).first().click()
  await page.getByRole('button', { name: 'Unpin', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeHidden()

  await page.getByRole('button', { name: 'Options for Talk about menus', exact: true }).first().click()
  await page.getByRole('button', { name: 'Pin', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeVisible()
  await page.getByRole('button', { name: 'Options for Talk about menus', exact: true }).first().click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeHidden()
  expect(app.db('SELECT COUNT(*) AS chats FROM chats')).toEqual([{ chats: 0 }])
})

test('lists recent tasks by their latest change', async ({ page }) => {
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await openRow(page, 'Recent job 1')
  await page.getByRole('link', { name: 'Edit', exact: true }).click()
  await page.getByLabel('Instruction', { exact: true }).fill('Recent job 1 edited')
  await page.getByRole('button', { name: 'Save changes', exact: true }).click()
  await page.getByRole('link', { name: 'New task', exact: true }).click()
  await expect(text(page, 'Recent job 1 edited')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByRole('list', { name: 'Recent tasks' }).getByRole('listitem').first()).toHaveText('Recent job 1 edited')
})

test('pins a task from its page', async ({ page }) => {
  await page.getByRole('link', { name: 'Scheduled Recent job 1 edited', exact: true }).click()
  await page.getByRole('button', { name: 'Pin task', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeVisible()
  await expect.poll(async () => /button "Unpin task" \[pressed\]/.test(await aria(page))).toEqual(true)
  await page.getByRole('button', { name: 'Unpin task', exact: true }).click()
  await expect(text(page, 'Pinned items')).toBeHidden()
})

test('jumps with the palette', async ({ page, app }) => {
  expect((await app.api('POST', '/chats', { message: 'Talk about menus', model: 'verify/verify-model' })).status).toBe(200)
  await page.keyboard.press('Control+k')
  await expect(text(page, 'Pages')).toBeVisible()
  await page.getByLabel('Search pages, chats and tasks', { exact: true }).fill('menus')
  await expect(text(page, 'Talk about menus')).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(text(page, 'Stub reply: ok')).toBeVisible({ timeout: 30_000 })
  await page.keyboard.press('Control+k')
  await page.getByLabel('Search pages, chats and tasks', { exact: true }).fill('usage')
  await page.keyboard.press('Enter')
  await expect(text(page, 'Tokens used in the last 7 days')).toBeVisible({ timeout: 15_000 })
})

test('opens pages with shortcuts', async ({ page }) => {
  await page.keyboard.press('Control+n')
  await expect(text(page, 'Connect GitHub to choose repositories')).toBeVisible()
  await page.keyboard.press('Control+Shift+N')
  await expect(text(page, 'Task options')).toBeVisible()
})

test('hides the sidebar, past a reload', async ({ page }) => {
  await page.keyboard.press('Control+b')
  await expect(text(page, 'Recent tasks')).toBeHidden()
  await page.reload()
  await expect(text(page, 'Task options')).toBeVisible()
  await expect(text(page, 'Recent tasks')).toBeHidden()
  await page.getByRole('button', { name: 'Show sidebar', exact: true }).click()
  await expect(text(page, 'Recent tasks')).toBeVisible()
  await page.getByRole('button', { name: 'Hide sidebar', exact: true }).click()
  await expect(text(page, 'Recent tasks')).toBeHidden()
  await page.keyboard.press('Control+b')
  await expect(text(page, 'Recent tasks')).toBeVisible()
})

test('puts the menu in a drawer in a small window', async ({ page }) => {
  await page.setViewportSize({ width: 480, height: 600 })
  try {
    await expect(text(page, 'New chat')).toBeHidden()
    expect(await overflows(page)).toBe(false)
    await page.getByRole('button', { name: 'Menu', exact: true }).click()
    await expect(text(page, 'Settings')).toBeVisible()
    await page.getByRole('link', { name: 'All tasks', exact: true }).click()
    await expect(text(page, 'New chat')).toBeHidden()
    await expect(text(page, 'verify/example')).toBeVisible()

    await page.getByRole('button', { name: 'Menu', exact: true }).click()
    await expect(text(page, 'New chat')).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(text(page, 'New chat')).toBeHidden()
    // Escape focuses the menu button, so Enter opens it again
    await page.keyboard.press('Enter')
    await expect(text(page, 'New chat')).toBeVisible()
    // Choosing the page that's open also closes it
    await page.getByRole('link', { name: 'All tasks', exact: true }).click()
    await expect(text(page, 'New chat')).toBeHidden()
    await page.getByRole('button', { name: 'Menu', exact: true }).click()
    await expect(text(page, 'New chat')).toBeVisible()
  } finally {
    await page.setViewportSize({ width: 1200, height: 800 })
  }
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'Connect GitHub to choose repositories')).toBeVisible()
})
