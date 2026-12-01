export function telegramPhotoAlbum(items, caption) {
  if (items.length < 2 || items.length > 10) throw new RangeError('Telegram photo albums need 2–10 items')
  return items.map((_, index) => ({
    type: 'photo',
    media: `attach://photo${index}`,
    ...(index === 0 ? { caption, parse_mode: 'HTML' } : {}),
  }))
}
