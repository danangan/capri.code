/** 950, 12.3k, 1.2M */
export function formatTokens(tokens: number): string {
  if (tokens < 1000) return String(tokens)
  if (tokens < 1_000_000) return `${trim(tokens / 1000)}k`
  return `${trim(tokens / 1_000_000)}M`
}

const trim = (value: number) => (value >= 100 ? value.toFixed(0) : value.toFixed(1).replace(/\.0$/, ''))

/** The agent summarizes older messages once the conversation fills this much of the window. */
export const SUMMARIZE_AT = 0.5
