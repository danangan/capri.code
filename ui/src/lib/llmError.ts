/** Errors the backend's LLM client writes, in pkg/llm, which the LLM server settings can fix. */
export const isLlmServerError = (text: string) =>
  /\bthe LLM server\b/i.test(text)
