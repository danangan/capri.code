import { Download } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { LATEST_RELEASE_API_URL, RELEASES_URL } from '../links'

type Arch = 'arm64' | 'x64'

interface Release {
  tag_name: string
  assets: { name: string; browser_download_url: string }[]
}

// Safari and Firefox report an Intel Mac on Apple Silicon too, so the GPU name is the
// fallback. Apple Silicon is assumed when neither says.
async function detectArch(): Promise<Arch> {
  const uaData = (
    navigator as Navigator & {
      userAgentData?: { getHighEntropyValues(hints: string[]): Promise<{ architecture?: string }> }
    }
  ).userAgentData
  try {
    const { architecture } = (await uaData?.getHighEntropyValues(['architecture'])) ?? {}
    if (architecture === 'arm') return 'arm64'
    if (architecture === 'x86') return 'x64'
  } catch {
    // Not allowed: fall through to the GPU
  }
  const gl = document.createElement('canvas').getContext('webgl')
  const info = gl?.getExtension('WEBGL_debug_renderer_info')
  const renderer = info ? String(gl?.getParameter(info.UNMASKED_RENDERER_WEBGL)) : ''
  if (/intel|amd|radeon|nvidia/i.test(renderer)) return 'x64'
  return 'arm64'
}

function dmgFor(release: Release, arch: Arch) {
  return release.assets.find((asset) => asset.name.endsWith(`-${arch}.dmg`))
}

// The button and the caption under it, which Hero lays out apart
export function useDownload() {
  const [arch, setArch] = useState<Arch | null>(null)
  const [release, setRelease] = useState<Release | null>(null)

  useEffect(() => {
    void detectArch().then(setArch)
    fetch(LATEST_RELEASE_API_URL)
      .then((response) => (response.ok ? (response.json() as Promise<Release>) : null))
      .then(setRelease)
      .catch(() => setRelease(null))
  }, [])

  const dmg = release && arch ? dmgFor(release, arch) : undefined
  const other = release && arch ? dmgFor(release, arch === 'arm64' ? 'x64' : 'arm64') : undefined

  const button = (
    <Button size="lg" asChild className="neon-glow">
      <a href={dmg?.browser_download_url ?? RELEASES_URL}>
        <Download />
        Download for macOS
      </a>
    </Button>
  )
  const caption =
    dmg && other ? (
      <>
        {release?.tag_name} for {arch === 'arm64' ? 'Apple Silicon' : 'Intel'}. On{' '}
        {arch === 'arm64' ? 'an Intel' : 'an Apple Silicon'} Mac?{' '}
        <a href={other.browser_download_url} className="text-foreground underline underline-offset-4">
          Get that one
        </a>
      </>
    ) : (
      'macOS only'
    )
  return { button, caption }
}
