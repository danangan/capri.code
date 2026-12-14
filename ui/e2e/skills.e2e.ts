import fs from 'node:fs'
import path from 'node:path'
import type { Page } from '@playwright/test'
import { skillFolder, tempDir } from './support/fixtures'
import { expect, overflows, setUpApp, test, text } from './support/test'

setUpApp()

const FIXTURES = skillFolder()
const EXTRA = tempDir()
test.afterAll(() => {
  fs.rmSync(FIXTURES, { recursive: true, force: true })
  fs.rmSync(EXTRA, { recursive: true, force: true })
})

async function addFolder(page: Page, folder: string) {
  await page.getByLabel('Folder', { exact: true }).fill(folder)
  await page.getByRole('button', { name: 'Add folder', exact: true }).click()
}

const skillMd = (name: string, description: string) => `---\nname: ${name}\ndescription: ${description}\n---\n\n${description}.\n`

test('opens empty', async ({ page }) => {
  await page.getByRole('link', { name: 'Skills', exact: true }).click()
  await expect(text(page, 'No skills yet.')).toBeVisible()
})

test('refuses a bad path', async ({ page, app }) => {
  await addFolder(page, 'relative/path')
  await expect(text(page, "Give the folder's full path")).toBeVisible()
  await addFolder(page, path.join(FIXTURES, 'missing'))
  await expect(text(page, "The folder can't be opened")).toBeVisible()
  expect(app.db('SELECT COUNT(*) AS n FROM skill_folders')).toEqual([{ n: 0 }])
})

test('adds the folder', async ({ page, app }) => {
  await addFolder(page, FIXTURES)
  for (const value of [
    'Use it for review-code',
    'Use it to write documentation',
    'A SKILL.md needs front matter',
    path.join(FIXTURES, 'broken/SKILL.md'),
    '2 skills',
    'Last seen',
  ]) {
    await expect(text(page, value)).toBeVisible()
  }
  const skills = app.db("SELECT name, last_seen_at != '' AS seen FROM skills ORDER BY name")
  expect(skills).toEqual([{ name: 'review-code', seen: 1 }, { name: 'write-docs', seen: 1 }])
  // The warning outlives the scan that found it
  expect(app.db('SELECT problems FROM skill_folders')[0].problems).toMatch(/broken\/SKILL\.md/)
})

test('searches the skills', async ({ page }) => {
  const search = page.getByLabel('Search skills', { exact: true })
  await search.fill('review')
  await expect(text(page, 'review-code')).toBeVisible()
  await expect(text(page, 'Use it to write documentation')).toBeHidden()
  await search.fill('nothing-like-this')
  await expect(text(page, 'No skills match your search.')).toBeVisible()
  await search.fill('')
})

test('uses it in a chat', async ({ page }) => {
  await page.getByRole('link', { name: 'New chat', exact: true }).click()
  await expect(text(page, 'verify-model (default)')).toBeVisible()
  await page.getByLabel('Message', { exact: true }).fill('Review this [skill]')
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  // find_skills, then load_skills, which lists the skill's other file
  await expect(text(page, 'Check the tests first')).toBeVisible({ timeout: 30_000 })
  await expect(text(page, 'references/checklist.md')).toBeVisible()
  await expect(text(page, '2 steps')).toBeVisible()
})

test('uses it in a task, which only finds it by searching', async ({ page, app }) => {
  const res = await app.api('POST', '/tasks', { instruction: 'Task with a skill [skill]', model: 'verify/verify-model' })
  expect(res.status, JSON.stringify(res.body)).toBeLessThan(300)
  await page.getByRole('link', { name: 'All tasks', exact: true }).click()
  await page.getByRole('main').getByRole('link').filter({ hasText: 'Task with a skill' }).click()
  await expect(text(page, 'Check the tests first')).toBeVisible({ timeout: 90_000 })
  const [prompt] = app.db(
    `SELECT log LIKE '%review-code%' AS listed, log LIKE '%find_skills%' AS has_find_skills FROM logs WHERE log LIKE '%"type":"system"%'`,
  )
  expect(prompt).toEqual({ listed: 0, has_find_skills: 1 })
})

test('indexes a fixed file on rescan', async ({ page, app }) => {
  fs.writeFileSync(path.join(FIXTURES, 'broken/SKILL.md'), skillMd('fixed-skill', 'Was left out'))
  await page.getByRole('link', { name: 'Skills', exact: true }).click()
  await page.getByRole('button', { name: 'Rescan folders', exact: true }).click()
  await expect(text(page, '3 skills')).toBeVisible()
  await expect(text(page, 'Was left out')).toBeVisible()
  await expect(text(page, 'A SKILL.md needs front matter')).toBeHidden()
  expect(app.db('SELECT problems FROM skill_folders')).toEqual([{ problems: '[]' }])
  // Now as fixed-skill's location
  await expect(text(page, path.join(FIXTURES, 'broken/SKILL.md'))).toBeVisible()
})

test('drops a deleted skill on rescan', async ({ page }) => {
  fs.mkdirSync(path.join(EXTRA, 'notes'))
  fs.writeFileSync(path.join(EXTRA, 'notes/SKILL.md'), skillMd('release-notes', 'Write release notes'))
  await addFolder(page, EXTRA)
  await expect(text(page, 'Write release notes')).toBeVisible()
  fs.rmSync(path.join(EXTRA, 'notes'), { recursive: true })
  await page.getByRole('button', { name: 'Rescan folders', exact: true }).click()
  await expect(text(page, 'Write release notes')).toBeHidden()
  await expect(text(page, '0 skills')).toBeVisible()
})

test('removes folders and keeps their files', async ({ page, app }) => {
  await page.getByRole('button', { name: `Remove ${EXTRA}`, exact: true }).click()
  await expect(text(page, EXTRA)).toBeHidden()
  await page.getByRole('button', { name: `Remove ${FIXTURES}`, exact: true }).click()
  await expect(text(page, 'No skills yet.')).toBeVisible()
  expect(app.db('SELECT (SELECT COUNT(*) FROM skills) AS skills, (SELECT COUNT(*) FROM skill_folders) AS folders')).toEqual([
    { skills: 0, folders: 0 },
  ])
  expect(fs.existsSync(path.join(FIXTURES, 'review/SKILL.md'))).toBe(true)
})

test('retries when the page cannot load', async ({ page, app }) => {
  await page.getByRole('link', { name: 'Settings', exact: true }).click()
  await expect(text(page, 'LLM providers')).toBeVisible()
  // In development, the page loads twice
  app.fail('GET', '/skills')
  app.fail('GET', '/skills')
  await page.getByRole('link', { name: 'Skills', exact: true }).click()
  await expect(text(page, 'Stub API failure')).toBeVisible()
  await page.getByRole('button', { name: 'Retry', exact: true }).click()
  await expect(text(page, 'No skills yet.')).toBeVisible()
})

test('fits a small window', async ({ page }) => {
  await addFolder(page, FIXTURES)
  await expect(text(page, 'Use it for review-code')).toBeVisible()
  await page.setViewportSize({ width: 480, height: 600 })
  expect(await overflows(page)).toBe(false)
  await page.setViewportSize({ width: 1200, height: 800 })
})
