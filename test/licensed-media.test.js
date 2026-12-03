import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { getArticle, rssSocialEligible } from '../src/site.js'

test('RSS recap and reel fallback exclude explicitly restricted reviewed photos', () => {
  assert.equal(rssSocialEligible('<ib:socialEligible>false</ib:socialEligible>'), false)
  assert.equal(rssSocialEligible('<ib:socialEligible> true </ib:socialEligible>'), true)
  assert.equal(rssSocialEligible('<title>Legacy source item</title>'), true)
  for (const path of ['../src/push-bundles.js','../reel/render.mjs']) {
    assert.ok(readFileSync(new URL(path, import.meta.url), 'utf8').includes('rssSocialEligible(m[1])'))
  }
})

test('legacy article consumer will not hand restricted Commons photos to posting', async () => {
  const original = globalThis.fetch
  try {
    globalThis.fetch = async () => Response.json({ article: { slug: 'reviewed', social_eligible: false } })
    assert.equal(await getArticle('reviewed'), null)
    globalThis.fetch = async () => Response.json({ article: { slug: 'legacy', social_eligible: true } })
    assert.equal((await getArticle('legacy')).slug, 'legacy')
  } finally { globalThis.fetch = original }
})
