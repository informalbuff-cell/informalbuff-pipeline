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
