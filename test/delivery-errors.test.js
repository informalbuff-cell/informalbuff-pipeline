import test from 'node:test'
import assert from 'node:assert/strict'
import { deliveryErrors, freshMetaStories, undeliveredClaimedPlatforms } from '../src/delivery-errors.js'

test('only a fresh Meta publication can hand a story to the edition reel', () => {
  const outcomes = [
    { slug: 'old', instagram: { ok: false, skipped: 'unknown' }, facebook: { ok: true, skipped: 'published' } },
    { slug: 'reconciled', instagram: { ok: true, id: 'old-ig', fresh: false } },
    { slug: 'telegram-only', telegram: { ok: true, id: 'tg', fresh: true } },
    { slug: 'new-ig', instagram: { ok: true, id: 'ig', fresh: true }, facebook: { error: 'failed' } },
    { slug: 'new-fb', instagram: { ok: false, skipped: 'unknown' }, facebook: { ok: true, id: 'fb', fresh: true } },
    { slug: 'no-id', instagram: { ok: true, fresh: true } },
  ]
  assert.deepEqual(freshMetaStories(outcomes).map((x) => x.slug), ['new-ig', 'new-fb'])
  assert.deepEqual(freshMetaStories([]), [])
})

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

test('a reel run fails for any claimed platform without a receipt', () => {
  assert.deepEqual(undeliveredClaimedPlatforms(
    { instagram: true, facebook: true, telegram: true },
    { instagram: 'ig-id', facebook: null, telegram: 'tg-id' },
  ), ['facebook'])
  assert.deepEqual(undeliveredClaimedPlatforms(
    { instagram: false, facebook: false, telegram: false },
    {},
  ), [])
})
