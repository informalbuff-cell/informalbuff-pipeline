import test from 'node:test'
import assert from 'node:assert/strict'
import { pruneExpiredAssets } from '../src/gh-release.js'

test('reel release cleanup deletes only assets older than three days', async () => {
  process.env.GH_TOKEN = 'test-token'
  const originalFetch = globalThis.fetch
  const deleted = []
  globalThis.fetch = async (url, init = {}) => {
    if (String(url).includes('/releases/9/assets?')) {
      return Response.json([
        { id: 11, created_at: '2026-11-26T00:00:00Z' },
        { id: 12, created_at: '2026-11-30T00:00:00Z' },
      ])
    }
    if (init.method === 'DELETE') {
      deleted.push(String(url).split('/').at(-1))
      return new Response(null, { status: 204 })
    }
    throw new Error(`unexpected request ${url}`)
  }

  try {
    await pruneExpiredAssets('example/news', { id: 9 }, Date.parse('2026-12-01T00:00:00Z'))
  } finally {
    globalThis.fetch = originalFetch
    delete process.env.GH_TOKEN
  }

  assert.deepEqual(deleted, ['11'])
})
