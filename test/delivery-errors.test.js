import test from 'node:test'
import assert from 'node:assert/strict'
import { deliveryErrors } from '../src/delivery-errors.js'

test('configured platform delivery failures make the run fail, while intentional skips do not', () => {
  const errors = deliveryErrors([
    { slug: 'story-a', instagram: { ok: true }, facebook: { error: 'Graph failed' }, telegram: { skipped: 'not configured' } },
    { slug: 'story-b', instagram: { skipped: 'daily budget exhausted' }, facebook: { ok: true }, telegram: { error: 'send failed' } },
  ], { instagram: true, facebook: true, telegram: true })

  assert.deepEqual(errors, [
    { slug: 'story-a', platform: 'facebook', error: 'Graph failed' },
    { slug: 'story-b', platform: 'telegram', error: 'send failed' },
  ])
  assert.deepEqual(deliveryErrors([{ slug: 'story-a', telegram: { error: 'ignored' } }], { telegram: false }), [])
})
