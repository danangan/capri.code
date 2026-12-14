// OpenAI-compatible stub. The user's message picks the scenario: [calc], [code], [slow],
// [fail], [api], [skill], [secrets], [tasks], [create-task] or a plain reply. A chat title request gets the first line of the
// chat's first message, so the chat keeps the title it started with. It never calls tools
// that run commands, so it never calls authenticated_curl, which needs the sandbox.
import http from 'node:http'

const MODELS = ['verify-model', 'verify-model-2']
const SLOW_MS = 120_000
const CODE_REPLY = `Stub reply: code. Call \`add\` with **two numbers**:

\`\`\`js
function add(a, b) {
  // A long line, which should scroll inside the block instead of making the whole page wider than the window
  return a + b;
}
\`\`\`

See [the docs](https://example.com/docs).`

const callTool = (name, args) => ({
  content: null,
  tool_calls: [
    {
      index: 0,
      id: `call_${name}`,
      type: 'function',
      function: { name, arguments: JSON.stringify(args) },
    },
  ],
})

const text = (content) =>
  typeof content === 'string' ? content : (content ?? []).map((part) => part.text ?? '').join('')

function answer(messages, toolNames) {
  if (messages[0]?.role === 'system' && text(messages[0].content).startsWith('You write titles for chats.')) {
    const transcript = text(messages.find((m) => m.role === 'user')?.content)
    return { scenario: 'title', content: transcript.match(/<user>\n(.*)/)?.[1] ?? '' }
  }
  const lastUser = messages.findLastIndex((m) => m.role === 'user')
  const prompt = JSON.stringify(messages[lastUser]?.content ?? '')
  const tool = messages.slice(lastUser + 1).find((m) => m.role === 'tool')
  if (prompt.includes('[skill]')) {
    if (!toolNames.includes('find_skills')) return { scenario: 'skill', content: 'Stub reply: no skills' }
    // The first reply searches, the second loads what it found, the third reports it
    // Tool results only carry the call's ID, so the name comes from the call
    const calls = messages.slice(lastUser + 1).flatMap((m) => m.tool_calls ?? [])
    const result = (name) =>
      messages.slice(lastUser + 1).find((m) => m.role === 'tool' && calls.some((c) => c.id === m.tool_call_id && c.function?.name === name))
    const found = result('find_skills')
    const loaded = result('load_skills')
    if (loaded) return { scenario: 'skill', content: `Stub reply: ${loaded.content}` }
    if (found) return { scenario: 'skill', ...callTool('load_skills', { skill_name: 'review-code' }) }
    return { scenario: 'skill', ...callTool('find_skills', { search: 'review' }) }
  }
  if (prompt.includes('[secrets]')) {
    if (!toolNames.includes('list_secrets')) return { scenario: 'secrets', content: 'Stub reply: no secrets' }
    if (tool) return { scenario: 'secrets', content: `Stub reply: secrets ${tool.content}` }
    return { scenario: 'secrets', ...callTool('list_secrets', {}) }
  }
  if (prompt.includes('[create-task]')) {
    // The chat's own task tools, which only a chat gets
    if (!toolNames.includes('create_task')) return { scenario: 'create-task', content: 'Stub reply: no task tools' }
    if (tool) return { scenario: 'create-task', content: `Stub reply: created ${tool.content}` }
    return {
      scenario: 'create-task',
      ...callTool('create_task', {
        instruction: 'Bump the patch versions of our npm dependencies',
        model: 'verify/verify-model',
        repos: ['example/repo'],
        title: 'Patch versions [create-task]',
        timeout_minutes: 20,
      }),
    }
  }
  if (prompt.includes('[tasks]')) {
    if (!toolNames.includes('list_tasks')) return { scenario: 'tasks', content: 'Stub reply: no task tools' }
    if (tool) return { scenario: 'tasks', content: `Stub reply: tasks ${tool.content}` }
    return { scenario: 'tasks', ...callTool('list_tasks', {}) }
  }
  if (prompt.includes('[fail]')) return { scenario: 'fail' }
  if (prompt.includes('[slow]')) return { scenario: 'slow', content: 'Stub reply: slow' }
  if (prompt.includes('[code]')) return { scenario: 'code', content: CODE_REPLY }
  if (prompt.includes('[api]')) {
    if (!toolNames.includes('discover_api_integrations')) return { scenario: 'api', content: 'Stub reply: no API integrations' }
    if (tool) return { scenario: 'api', content: `Stub reply: APIs ${tool.content}` }
    return { scenario: 'api', ...callTool('discover_api_integrations', {}) }
  }
  if (!prompt.includes('[calc]')) return { scenario: 'plain', content: 'Stub reply: ok' }
  if (tool) return { scenario: 'calc', content: `Stub reply: calculator returned ${tool.content}` }
  return { scenario: 'calc', ...callTool('calculator', { expression: '6*7' }) }
}

export function startFakeLLM(log) {
  const server = http.createServer(async (req, res) => {
    let raw = ''
    for await (const chunk of req) raw += chunk
    const send = (status, body) => {
      res.writeHead(status, { 'Content-Type': 'application/json' })
      res.end(JSON.stringify(body))
    }
    const auth = req.headers.authorization
    // What the gateway adds for a provider's type
    const headers = Object.fromEntries(
      ['x-api-key', 'anthropic-version', 'x-opencode-session', 'user-agent']
        .filter((name) => req.headers[name] !== undefined)
        .map((name) => [name, req.headers[name]]),
    )
    // Anthropic's list asks for every page with ?limit
    if (req.method === 'GET' && new URL(req.url, 'http://stub').pathname === '/v1/models') {
      log({ path: req.url, auth, headers })
      return send(200, { object: 'list', data: MODELS.map((id, i) => ({
          id,
          object: 'model',
          // Like vLLM, for the first model only, so both cases can be checked
          ...(i === 0 && { max_model_len: 32768 }),
        })) })
    }
    if (req.method !== 'POST' || req.url !== '/v1/chat/completions') {
      log({ path: req.url, unsupported: true })
      return send(404, { error: { message: `Stub doesn't support ${req.method} ${req.url}` } })
    }

    const { messages, model, stream, stream_options: streamOptions, tools = [] } = JSON.parse(raw)
    const toolNames = tools.map((tool) => tool.function?.name)
    const { scenario, ...message } = answer(messages, toolNames)
    log({ path: req.url, auth, headers, model, scenario, stream: Boolean(stream), tools: toolNames })
    if (scenario === 'fail') return send(400, { error: { message: 'Stub LLM failure' } })
    if (scenario === 'slow') {
      await new Promise((resolve) => {
        const timer = setTimeout(resolve, SLOW_MS)
        res.on('close', () => {
          clearTimeout(timer)
          resolve()
        })
      })
      if (res.destroyed) return
    }

    const base = { id: 'chatcmpl-verify', created: Math.floor(Date.now() / 1000), model }
    const finish_reason = message.tool_calls ? 'tool_calls' : 'stop'
    if (!stream) {
      return send(200, {
        ...base,
        object: 'chat.completion',
        choices: [{ index: 0, message: { role: 'assistant', ...message }, finish_reason }],
        usage: { prompt_tokens: 10, completion_tokens: 5, total_tokens: 15 },
      })
    }
    res.writeHead(200, { 'Content-Type': 'text/event-stream' })
    for (const choice of [
      { index: 0, delta: { role: 'assistant', ...message }, finish_reason: null },
      { index: 0, delta: {}, finish_reason },
    ]) {
      res.write(
        `data: ${JSON.stringify({ ...base, object: 'chat.completion.chunk', choices: [choice] })}\n\n`,
      )
    }
    // As real servers do, only when asked. About 4 characters per token, so the context grows.
    if (streamOptions?.include_usage) {
      const prompt_tokens = Math.ceil(raw.length / 4)
      const usage = { prompt_tokens, completion_tokens: 5, total_tokens: prompt_tokens + 5 }
      res.write(`data: ${JSON.stringify({ ...base, object: 'chat.completion.chunk', choices: [], usage })}\n\n`)
    }
    res.end('data: [DONE]\n\n')
  })
  return new Promise((resolve, reject) => {
    server.on('error', reject)
    server.listen(0, '127.0.0.1', () => resolve(server))
  })
}
