import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const FIXTURES = path.resolve(import.meta.dirname, '../../../.claude/skills/verify-capri/fixtures')

/** A new temporary folder, by the real path Capri stores. */
export const tempDir = () => fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(), 'capri-e2e-')))

/**
 * A copy of fixtures/skill-folder with its SKILL.fixture.md files given their real name. They
 * have another name so a Capri that indexes this repo's .claude/skills doesn't pick them up.
 */
export function skillFolder() {
  const dir = tempDir()
  fs.cpSync(path.join(FIXTURES, 'skill-folder'), dir, { recursive: true })
  for (const file of fs.readdirSync(dir, { recursive: true, encoding: 'utf8' })) {
    if (path.basename(file) === 'SKILL.fixture.md') {
      fs.renameSync(path.join(dir, file), path.join(dir, path.dirname(file), 'SKILL.md'))
    }
  }
  return dir
}
