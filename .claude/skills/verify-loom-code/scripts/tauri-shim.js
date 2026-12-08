// Replaces the Tauri shell in a regular browser. The supervisor sends the requests, as
// Rust does in the app, so they aren't limited by CORS.
(() => {
  const requests = new Map()
  let nextId = 1

  const add = (value) => {
    requests.set(nextId, value)
    return nextId++
  }

  async function invoke(cmd, args, options) {
    switch (cmd) {
      case 'api_token':
        return window.__verifyToken()
      case 'api_url':
        return window.__verifyApiUrl()
      case 'plugin:window|set_theme':
        return window.__verifyWindowTheme(args.value)
      case 'plugin:http|fetch': {
        const config = JSON.parse(decodeURIComponent(options.headers['client-config']))
        return add({ ...config, body: new TextDecoder().decode(args) })
      }
      case 'plugin:http|fetch_send': {
        const request = requests.get(args.rid)
        requests.delete(args.rid)
        const { body, bodyId, ...response } = await window.__verifyFetch(request)
        return { ...response, rid: add({ body, bodyId }) }
      }
      // The last byte says whether the body has ended
      case 'plugin:http|fetch_read_body': {
        const response = requests.get(args.rid)
        if (!response) return [1]
        if (response.bodyId === undefined) {
          // A stubbed response, sent whole
          requests.delete(args.rid)
          return [...new TextEncoder().encode(response.body), 0]
        }
        const bytes = await window.__verifyFetchRead(response.bodyId)
        if (bytes) return [...bytes, 0]
        requests.delete(args.rid)
        return [1]
      }
      case 'plugin:http|fetch_cancel':
      case 'plugin:http|fetch_cancel_body': {
        const response = requests.get(args.rid)
        requests.delete(args.rid)
        if (response?.bodyId !== undefined) await window.__verifyFetchCancel(response.bodyId)
        return null
      }
      default:
        throw new Error(`The verification shim doesn't support ${cmd}`)
    }
  }

  window.__TAURI_INTERNALS__ = { invoke, metadata: { currentWindow: { label: 'main' } } }
})()
