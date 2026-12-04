import test from 'node:test'
import assert from 'node:assert/strict'
import { telegramPhotoAlbum } from '../src/telegram-album.js'

test('Telegram photo album uses multipart attachments and captions only the first slide', () => {
  assert.deepEqual(telegramPhotoAlbum([1, 2, 3], '<b>Story</b>'), [
    { type: 'photo', media: 'attach://photo0', caption: '<b>Story</b>', parse_mode: 'HTML' },
    { type: 'photo', media: 'attach://photo1' },
    { type: 'photo', media: 'attach://photo2' },
  ])
})

test('Telegram photo album rejects sizes outside the Bot API range', () => {
  assert.throws(() => telegramPhotoAlbum([1], 'caption'), RangeError)
  assert.throws(() => telegramPhotoAlbum(Array(11).fill(1), 'caption'), RangeError)
})

test('Telegram separates safe pre-upload failures from uncertain send failures', async () => {
  const { readFileSync } = await import('node:fs')
  const text = readFileSync(new URL('../src/push-dedicated.js', import.meta.url), 'utf8')
  const album = text.slice(text.indexOf('async function telegramAlbum'), text.indexOf('async function preflight'))
  assert.match(album, /let uploadStarted = false/)
  assert.match(album, /uploadStarted = true\s+const res = await fetch/)
  assert.match(album, /uploadStarted \? e : new PlatformError/)
  assert.equal(album.match(/sendMediaGroup/g).length, 1)
})
