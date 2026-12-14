/** Errors the backend's LLM client writes, in pkg/llm, which the provider settings can fix. */
export const isLlmServerError = (text: string) =>
  /\bthe LLM (provider|gateway)\b/i.test(text)
