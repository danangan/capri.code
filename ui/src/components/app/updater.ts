import { check, type Update } from '@tauri-apps/plugin-updater'
import { checkHealth, claimUpdaterCheck } from '@/api'

const CHECK_TIMEOUT_MS = 30_000
let launchCheck: Promise<Update | null> | undefined
let updatesEnabled = true

export function setUpdatesEnabled(enabled: boolean) {
  updatesEnabled = enabled
}

/** One check per launch, shared when React mounts the effect twice in development. */
export function findUpdate() {
  launchCheck ??= (async () => {
    try {
      // A source build has no released version or updater archive to replace it with.
      if ((await checkHealth()).version === null) return null
      if (!(await claimUpdaterCheck()).check || !updatesEnabled) return null
      const available = await check({ timeout: CHECK_TIMEOUT_MS })
      if (!updatesEnabled) {
        await available?.close()
        return null
      }
      return available
    } catch (error) {
      // Updating is background work: a network or manifest failure must not block the app.
      console.warn('Could not check for an update', error)
      return null
    }
  })()
  return launchCheck
}

/** The app menu's Check for Updates: checks now, even if checks are off, and reports failures. */
export async function checkNow(): Promise<Update | null> {
  if ((await checkHealth()).version === null) {
    throw new Error('This copy of Capri was built from source, so it can’t update itself.')
  }
  return check({ timeout: CHECK_TIMEOUT_MS })
}

export function resetLaunchCheckForTest() {
  launchCheck = undefined
}
