import test from 'node:test'
import assert from 'node:assert/strict'
import { publishedStory, definiteGraphFailure } from '../src/instagram-reconcile.js'
test('publish errors remain uncertain even when Meta returns 4xx', () => {
  assert.equal(definiteGraphFailure('123/media_publish', 400), false)
  assert.equal(definiteGraphFailure('123/media', 400), true)
  assert.equal(definiteGraphFailure('123/media', 500), false)
})
test('reconcile only the exact article link on a carousel', () => {
  const post = { id: 'verified', media_type: 'CAROUSEL_ALBUM', caption: 'Headline\n\nFull report: https://example.com/article/a\n\n#news' }
  assert.equal(publishedStory([post], 'https://example.com/article/a'), post)
  assert.equal(publishedStory([post], 'https://example.com/article/ab'), undefined)
  assert.equal(publishedStory([{...post, media_type:'VIDEO'}], 'https://example.com/article/a'), undefined)
})
