/**
 * A label followed by three bouncing dots. Screen readers, and text searches, get the
 * label with an ellipsis.
 */
export function LoadingDots({ label }: { label: string }) {
  return (
    <>
      {label}
      <span className="sr-only">…</span>
      <span aria-hidden className="inline-flex pl-px">
        {[0, 1, 2].map((dot) => (
          <span
            key={dot}
            className="animate-loading-dot motion-reduce:animate-none"
            style={{ animationDelay: `${dot * 0.16}s` }}
          >
            .
          </span>
        ))}
      </span>
    </>
  )
}
