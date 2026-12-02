export function publishedStory(media, url) {
  return media.find((post) => post.id && post.media_type === 'CAROUSEL_ALBUM' &&
    String(post.caption || '').split('\n').some((line) => line.trim() === `Full report: ${url}`))
}

export function definiteGraphFailure(path, status) {
  return status < 500 && !path.endsWith('/media_publish')
}
