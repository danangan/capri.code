import { beforeEach, describe, expect, it, vi } from 'vitest'

const invoke = vi.fn()
const fetchMock = vi.fn()

vi.mock('@tauri-apps/api/core', () => ({ invoke }))
vi.mock('@tauri-apps/plugin-http', () => ({ fetch: fetchMock }))

function okJson(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('api client', () => {
  beforeEach(() => {
    vi.resetModules()
    invoke.mockReset()
    fetchMock.mockReset()
  })

  it('caches successful api_url and token lookups', async () => {
    invoke.mockImplementation((cmd: string) => {
      if (cmd === 'api_url') return Promise.resolve('http://localhost:1234')
      if (cmd === 'api_token') return Promise.resolve('tok')
      return Promise.reject(new Error(`unexpected ${cmd}`))
    })
    fetchMock.mockImplementation(() => Promise.resolve(okJson({ ok: true })))

    const { request } = await import('./client')
    await request('/a')
    await request('/b')

    expect(invoke.mock.calls.filter((c) => c[0] === 'api_url')).toHaveLength(1)
    expect(invoke.mock.calls.filter((c) => c[0] === 'api_token')).toHaveLength(1)
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('retries api_url after a transient invoke failure', async () => {
    let apiUrlCalls = 0
    invoke.mockImplementation((cmd: string) => {
      if (cmd === 'api_url') {
        apiUrlCalls += 1
        if (apiUrlCalls === 1) return Promise.reject(new Error('backend not ready'))
        return Promise.resolve('http://localhost:1234')
      }
      if (cmd === 'api_token') return Promise.resolve('tok')
      return Promise.reject(new Error(`unexpected ${cmd}`))
    })
    fetchMock.mockImplementation(() => Promise.resolve(okJson({ ok: true })))

    const { request } = await import('./client')
    await expect(request('/x')).rejects.toThrow('backend not ready')

    await expect(request('/x')).resolves.toEqual({ ok: true })
    expect(apiUrlCalls).toBe(2)
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('retries api_token after a transient invoke failure', async () => {
    let tokenCalls = 0
    invoke.mockImplementation((cmd: string) => {
      if (cmd === 'api_url') return Promise.resolve('http://localhost:1234')
      if (cmd === 'api_token') {
        tokenCalls += 1
        if (tokenCalls === 1) return Promise.reject(new Error('token unavailable'))
        return Promise.resolve('tok')
      }
      return Promise.reject(new Error(`unexpected ${cmd}`))
    })
    fetchMock.mockImplementation(() => Promise.resolve(okJson({ ok: true })))

    const { request } = await import('./client')
    await expect(request('/x')).rejects.toThrow('token unavailable')

    await expect(request('/x')).resolves.toEqual({ ok: true })
    expect(tokenCalls).toBe(2)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe('Bearer tok')
  })

  it('treats a success without a body as no value', async () => {
    invoke.mockImplementation((cmd: string) => {
      if (cmd === 'api_url') return Promise.resolve('http://localhost:1234')
      if (cmd === 'api_token') return Promise.resolve('tok')
      return Promise.reject(new Error(`unexpected ${cmd}`))
    })
    // Adding a provider answers 201 with no body, which WebKit's json() rejects
    fetchMock.mockImplementation(() => Promise.resolve(new Response(null, { status: 201 })))

    const { request } = await import('./client')
    await expect(request('/config/providers', { method: 'POST' })).resolves.toBeUndefined()
  })

  it('retries api_url for checkHealth after a transient invoke failure', async () => {
    let apiUrlCalls = 0
    invoke.mockImplementation((cmd: string) => {
      if (cmd === 'api_url') {
        apiUrlCalls += 1
        if (apiUrlCalls === 1) return Promise.reject(new Error('backend not ready'))
        return Promise.resolve('http://localhost:1234')
      }
      return Promise.reject(new Error(`unexpected ${cmd}`))
    })
    fetchMock.mockImplementation(() => Promise.resolve(okJson({ version: '1.2.3' })))

    const { checkHealth } = await import('./client')
    await expect(checkHealth()).rejects.toThrow('backend not ready')

    await expect(checkHealth()).resolves.toEqual({ version: '1.2.3' })
    expect(apiUrlCalls).toBe(2)
  })
})
