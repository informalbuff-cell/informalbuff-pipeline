import test from 'node:test'
import assert from 'node:assert/strict'
import { hasStoryPhoto } from '../src/story-photo.js'

test('missing article photos are excluded before the batch asset gate', () => {
  for (const photo of [null, undefined, '', ' ', '/local.jpg', 'javascript:alert(1)']) {
    assert.equal(hasStoryPhoto({ photo }), false)
  }
  assert.equal(hasStoryPhoto({ photo: 'https://example.com/photo.jpg' }), true)
})
