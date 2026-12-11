/** How much of a long instruction the task page shows until the user expands it. */
export const PREVIEW_LINES = 6
export const PREVIEW_CHARS = 400

/** Whether the instruction is long enough that showing all of it would crowd the page. A
 *  trailing newline doesn't count, since it adds no line the user would read. */
export function isLongInstruction(text: string): boolean {
  const trimmed = text.trimEnd()
  return trimmed.split('\n').length > PREVIEW_LINES || trimmed.length > PREVIEW_CHARS
}

/** The start of a long instruction: its first lines, cut at a word boundary when it has to be
 *  cut further, ending in an ellipsis so it reads as unfinished rather than as the whole text. */
export function instructionPreview(text: string): string {
  const head = text.trimEnd().split('\n').slice(0, PREVIEW_LINES).join('\n')
  if (head.length <= PREVIEW_CHARS) return `${head}…`
  const cut = head.slice(0, PREVIEW_CHARS)
  const lastSpace = cut.lastIndexOf(' ')
  // A long unbroken word, such as a URL, is still better cut than shown whole
  return `${lastSpace > 0 ? cut.slice(0, lastSpace) : cut}…`
}
