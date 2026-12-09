import { cn } from '@/lib/utils'

const BOLT = 'M300 56 L128 288 H236 L204 456 L384 216 H276 L316 56 Z'

/** The capri bolt, matching the app icon: magenta, with a cyan echo and a cut. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 512 512" className={cn('size-8 shrink-0', className)} aria-hidden>
      <rect width="512" height="512" rx="112" fill="#0B0A10" />
      <g opacity="0.07" fill="#FF3D9A">
        {[120, 180, 330, 390].map((y) => (
          <rect key={y} y={y} width="512" height="3" />
        ))}
      </g>
      <path d={BOLT} fill="#2EE6D6" opacity="0.55" transform="translate(-12 8)" />
      <path d={BOLT} fill="#FF3D9A" stroke="#FF3D9A" strokeWidth="10" strokeLinejoin="round" />
      <rect x="150" y="262" width="150" height="10" fill="#0B0A10" />
    </svg>
  )
}

/** The mark and the "capri" wordmark. */
export function Logo({ className }: { className?: string }) {
  return (
    <span className={cn('flex items-center gap-2.5', className)}>
      <LogoMark />
      <span className="font-heading text-base font-bold tracking-tight">
        capri<span className="text-brand">_</span>
      </span>
    </span>
  )
}
