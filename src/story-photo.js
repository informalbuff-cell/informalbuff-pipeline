export function hasStoryPhoto(story) {
  return typeof story.photo === 'string' && /^https?:\/\/\S+$/.test(story.photo)
}
