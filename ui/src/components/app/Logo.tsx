import { cn } from '@/lib/utils'

const BOLT = 'M300 56 L128 288 H236 L204 456 L384 216 H276 L316 56 Z'

/** The capri bolt, matching the app icon: magenta, with a cyan echo. */
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 512 512" className={cn('size-8 shrink-0', className)} aria-hidden>
      <path d={BOLT} fill="#2EE6D6" opacity="0.55" transform="translate(-12 8)" />
      <path d={BOLT} fill="#FF3D9A" stroke="#FF3D9A" strokeWidth="10" strokeLinejoin="round" />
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
