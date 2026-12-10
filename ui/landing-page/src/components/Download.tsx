import { ChevronDown, Download } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { LATEST_RELEASE_API_URL, RELEASES_URL } from '../links'

type Arch = 'arm64' | 'x64'

interface Release {
  tag_name: string
  assets: { name: string; browser_download_url: string }[]
}

const ARCHES: { value: Arch; label: string; detail: string }[] = [
  { value: 'arm64', label: 'Apple Silicon', detail: 'M1, M2, M3, M4' },
  { value: 'x64', label: 'Intel', detail: 'Intel-based Mac' },
]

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

function DownloadOption({
  arch,
  release,
  recommended,
  onSelect,
}: {
  arch: (typeof ARCHES)[number]
  release: Release | null
  recommended: boolean
  onSelect: () => void
}) {
  const dmg = release ? dmgFor(release, arch.value) : undefined
  return (
    <a
      href={dmg?.browser_download_url ?? RELEASES_URL}
      onClick={onSelect}
      className="hover:bg-muted flex items-start gap-3 rounded-lg p-2.5 transition-colors"
    >
      <Download className="text-muted-foreground mt-0.5 size-4 shrink-0" />
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-2 text-sm font-medium">
          {arch.label}
          {recommended && (
            <span className="bg-highlight/15 text-highlight rounded-full px-1.5 py-0.5 text-[10px] font-semibold tracking-wide uppercase">
              Recommended
            </span>
          )}
        </span>
        <span className="text-muted-foreground block text-xs">
          {arch.detail} · .dmg
        </span>
      </span>
    </a>
  )
}

// The button and the caption under it, which Hero lays out apart
export function useDownload() {
  const [arch, setArch] = useState<Arch | null>(null)
  const [release, setRelease] = useState<Release | null>(null)
  const [open, setOpen] = useState(false)

  useEffect(() => {
    void detectArch().then(setArch)
    fetch(LATEST_RELEASE_API_URL)
      .then((response) => (response.ok ? (response.json() as Promise<Release>) : null))
      .then(setRelease)
      .catch(() => setRelease(null))
  }, [])

  const button = (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button size="lg" className="neon-glow">
          <Download />
          Download for macOS
          <ChevronDown className="size-4 opacity-70" />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-72 p-1.5">
        <div className="px-2 pt-1 pb-1.5">
          <p className="text-sm font-medium">Choose your Mac</p>
          <p className="text-muted-foreground text-xs">The DMG matches your Mac's chip.</p>
        </div>
        {ARCHES.map((option) => (
          <DownloadOption
            key={option.value}
            arch={option}
            release={release}
            recommended={arch === option.value}
            onSelect={() => setOpen(false)}
          />
        ))}
      </PopoverContent>
    </Popover>
  )
  const caption = release?.tag_name ? `${release.tag_name} · macOS only` : 'macOS only'
  return { button, caption }
}
