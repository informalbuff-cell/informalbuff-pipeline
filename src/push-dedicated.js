#!/usr/bin/env node
/** One verified article per social post; asset preparation is parallel, network publishes are serialized. */
import { rmSync, writeFileSync } from 'node:fs'
import { SITE, INGEST_KEY, meta, telegram } from './config.js'
import { deliveryErrors, freshMetaStories } from './delivery-errors.js'
import { telegramPhotoAlbum } from './telegram-album.js'
import { hasStoryPhoto } from './story-photo.js'
import { publishedStory, definiteGraphFailure } from './instagram-reconcile.js'

const GRAPH = 'https://graph.facebook.com/v21.0'
const DRY_RUN = process.env.DRY_RUN !== 'false'
const edition = process.argv[2] || 'edition'
const MAX_STORIES = Math.min(10, Math.max(1, Number(process.env.MAX_STORIES_PER_SLOT || 10)))
const IG_DAILY_BUDGET = 40 // User's conservative target; Meta's app-level throttles can still be lower.
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms))
const log = (...args) => console.log(...args)

function jpg(url) { return url.includes('?') ? `${url}&ext=jpg` : `${url}?ext=jpg` }
function escaped(text = '') { return String(text).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;') }

class PlatformError extends Error {
  constructor(message, definite = true) { super(message); this.definite = definite }
}

async function graph(path, params, method = 'POST') {
  const body = new URLSearchParams({ ...params, access_token: meta.pageToken })
  const url = method === 'GET' ? `${GRAPH}/${path}?${body}` : `${GRAPH}/${path}`
  const res = await fetch(url, method === 'GET' ? undefined : { method, body })
  let data
  try { data = await res.json() } catch { throw new Error(`${path}: invalid Graph response`) }
  if (!res.ok || data.error) throw new PlatformError(`${path}: ${data.error?.message || res.status}`, definiteGraphFailure(path, res.status))
  return data
}

async function outbox(action, story, platform, extra = {}) {
  const res = await fetch(`${SITE}/api/admin/social-publication`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-ingest-key': INGEST_KEY },
    body: JSON.stringify({ action, slug: story.slug, platform, format: 'carousel', ...extra }),
  })
  const data = await res.json()
  if (!res.ok || !data.ok) throw new Error(`outbox ${action}: ${data.error || res.status}`)
  return data
}

async function claim(story, platform) {
  const r = await outbox('reserve', story, platform)
  if (r.reserved) return { claimed: true }
  const status = r.current?.status || 'unknown'
  return { claimed: false, status, id: r.current?.remote_id || null }
}

async function finish(story, platform, id, fresh = false) {
  await outbox('complete', story, platform, { remoteId: String(id) })
  return { ok: true, id: String(id), fresh }
}

async function failed(story, platform, error) {
  const uncertain = !(error instanceof PlatformError) || !error.definite
  await outbox('fail', story, platform, { error: String(error).slice(0, 450), uncertain }).catch((e) => log(`outbox failure-record failed: ${e.message}`))
  return { error: String(error).slice(0, 180), uncertain }
}

async function quotaUsage() {
  if (!meta.igEnabled) return null
  const result = await graph(`${meta.igUserId}/content_publishing_limit`, {}, 'GET')
  const usage = Number(result.data?.[0]?.quota_usage)
  if (!Number.isFinite(usage)) throw new Error('Instagram quota usage unavailable; refusing API publish')
  return usage
}

async function facebookMirrorSince(sinceMs) {
  const page = await graph(`${meta.pageId}/posts`, { limit: '6', fields: 'id,created_time,message' }, 'GET')
  return (page.data || []).find((post) => {
    const created = Date.parse(post.created_time || '')
    return Number.isFinite(created) && created >= sinceMs - 120_000 && !String(post.message || '').trim()
  }) || null
}

async function waitFor(id) {
  for (let i = 0; i < 30; i += 1) {
    const s = await graph(id, { fields: 'status_code' }, 'GET')
    if (s.status_code === 'FINISHED') return
    if (s.status_code === 'ERROR' || s.status_code === 'EXPIRED') throw new PlatformError(`IG container ${s.status_code}`)
    await sleep(2000)
  }
  throw new Error(`IG container ${id} timed out; publish outcome must be reconciled`)
}

async function instagramCarousel(story, images, caption) {
  const slots = await claim(story, 'instagram')
  if (!slots.claimed) return { ok: slots.status === 'published', skipped: slots.status }
  try {
    // Meta has returned a publish error even though the carousel went live.
    const recent = await graph(`${meta.igUserId}/media`, { fields: 'id,caption,media_type', limit: '100' }, 'GET')
    const existing = publishedStory(recent.data || [], story.url)
    if (existing) return await finish(story, 'instagram', existing.id)
    const children = []
    for (const image of images) {
      children.push((await graph(`${meta.igUserId}/media`, { image_url: jpg(image), is_carousel_item: 'true' })).id)
    }
    for (const id of children) await waitFor(id)
    const parent = await graph(`${meta.igUserId}/media`, { media_type: 'CAROUSEL', children: children.join(','), caption })
    await waitFor(parent.id)
    const published = await graph(`${meta.igUserId}/media_publish`, { creation_id: parent.id })
    return await finish(story, 'instagram', published.id, true)
  } catch (e) {
    return failed(story, 'instagram', e)
  }
}

async function facebookWithMirror(story, images, caption, instagramResult, instagramStartedAt) {
  const slots = await claim(story, 'facebook')
  if (!slots.claimed) return { ok: slots.status === 'published', skipped: slots.status }
  try {
    if (instagramResult?.ok && instagramResult.fresh) {
      // Linked Instagram accounts may cross-post to the Page automatically.
      // Allow the copy to arrive before creating a second Facebook post.
      await sleep(45_000)
      const mirror = await facebookMirrorSince(instagramStartedAt)
      if (mirror?.id) return await finish(story, 'facebook', mirror.id, true)
    }
    const media = []
    for (const image of images) media.push((await graph(`${meta.pageId}/photos`, { url: jpg(image), published: 'false' })).id)
    const post = await graph(`${meta.pageId}/feed`, { message: caption, attached_media: JSON.stringify(media.map((id) => ({ media_fbid: id }))) })
    return await finish(story, 'facebook', post.id, true)
  } catch (e) {
    return failed(story, 'facebook', e)
  }
}

async function telegramAlbum(story, images, caption) {
  const slots = await claim(story, 'telegram')
  if (!slots.claimed) return { ok: slots.status === 'published', skipped: slots.status }
  let uploadStarted = false
  try {
    const photos = await Promise.all(images.map(async (image, index) => {
      const response = await fetch(jpg(image), { signal: AbortSignal.timeout(20_000) })
      const contentType = (response.headers.get('content-type') || '').split(';', 1)[0]
      if (!response.ok || contentType !== 'image/jpeg') {
        await response.body?.cancel()
        throw new PlatformError(`telegram slide ${index + 1} download failed (${response.status}, ${contentType || 'no content-type'})`)
      }
      const bytes = Buffer.from(await response.arrayBuffer())
      if (bytes.length > 10 * 1024 * 1024) throw new PlatformError(`telegram slide ${index + 1} exceeds 10 MB upload limit`)
      return bytes
    }))
    const form = new FormData()
    form.set('chat_id', String(telegram.channel))
    form.set('media', JSON.stringify(telegramPhotoAlbum(photos, caption.slice(0, 950))))
    photos.forEach((photo, index) => {
      form.set(`photo${index}`, new Blob([photo], { type: 'image/jpeg' }), `slide-${index + 1}.jpg`)
    })
    uploadStarted = true
    const res = await fetch(`https://api.telegram.org/bot${telegram.token}/sendMediaGroup`, {
      method: 'POST', body: form, signal: AbortSignal.timeout(60_000),
    })
    const data = await res.json()
    if (!data.ok) throw new PlatformError(`telegram: ${data.description || res.status}`)
    const id = data.result?.[0]?.message_id
    if (!id) throw new Error('Telegram returned no message ID; reconcile before retrying')
    return await finish(story, 'telegram', id, true)
  } catch (e) {
    // Downloads cannot have published anything. Once the POST starts, do not replay network errors.
    return failed(story, 'telegram', uploadStarted ? e : new PlatformError(`telegram album preparation: ${String(e).slice(0, 150)}`))
  }
}

async function preflight(urls) {
  // Bounded concurrency: warm every slide in the whole batch before publishing
  // any post, without opening 50 simultaneous serverless requests.
  const queue = [...urls]
  const failures = []
  await Promise.all(Array.from({ length: Math.min(8, queue.length) }, async () => {
    while (queue.length) {
      const item = queue.shift()
      if (!item) continue
      const { url, label } = item
      try {
        const res = await fetch(jpg(url), { signal: AbortSignal.timeout(20_000) })
        const type = res.headers.get('content-type') || ''
        await res.body?.cancel()
        if (!res.ok || type !== 'image/jpeg') failures.push(`${label} (${res.status}, ${type || 'no image type'})`)
      } catch (error) {
        failures.push(`${label} (${String(error).slice(0, 100)})`)
      }
    }
  }))
  if (failures.length) throw new Error(failures.slice(0, 12).join('; '))
}

async function main() {
  // An early return or failed rerun must not inherit a previous edition's reel flag.
  if (!DRY_RUN) rmSync('edition-published.json', { force: true })
  if (!INGEST_KEY) throw new Error('INGEST_API_KEY missing')
  if (!DRY_RUN && !meta.igEnabled && !meta.enabled && !telegram.enabled) throw new Error('no destination credentials configured')
  const url = `${SITE}/api/bundle?mixed=1&limit=${MAX_STORIES}&platform=instagram&edition=${encodeURIComponent(edition)}`
  const response = await fetch(url, { headers: { 'x-ingest-key': INGEST_KEY } })
  const bundle = await response.json()
  if (!response.ok || !bundle.ok) throw new Error(`bundle unavailable: ${bundle.error || response.status}`)

  const unique = []
  const seen = new Set()
  for (const story of bundle.stories || []) {
    // An article awaiting a photo must not block every photo-ready story.
    if (!hasStoryPhoto(story)) { log(`skipping ${story.slug}: no article photo`); continue }
    const titleKey = (story.title || '').toLocaleLowerCase().normalize('NFKC').replace(/[^\p{L}\p{N}]+/gu, ' ').trim().slice(0, 90)
    if (!story.slug || !titleKey || seen.has(story.slug) || [...unique].some((x) => x.titleKey === titleKey)) continue
    seen.add(story.slug)
    unique.push({ ...story, titleKey })
    if (unique.length >= MAX_STORIES) break
  }
  if (!unique.length) { log('no new distinct stories; no social post or reel generated'); return }

  let usage = null
  if (!DRY_RUN && meta.igEnabled) {
    try { usage = await quotaUsage() }
    catch (e) { log(`Instagram is fail-closed this slot: ${e.message}`) }
  }
  const room = DRY_RUN || !meta.igEnabled || usage === null
    ? (DRY_RUN ? MAX_STORIES : 0)
    : Math.max(0, Math.min(MAX_STORIES, IG_DAILY_BUDGET - usage - 1)) // reserve one published post for the reel
  const eligible = unique.slice(0, MAX_STORIES)
  const outcomes = []
  let igThrottled = false
  let fbThrottled = false
  let tgThrottled = false
  const throttled = (result) => /rate limit|limit reached|too many|8000[12]|application request limit/i.test(result?.error || '')

  const prepared = eligible.map((story) => {
    const slides = Array.from({ length: 5 }, (_, i) => `${SITE}/api/story-slide?slug=${encodeURIComponent(story.slug)}&slide=${i + 1}`)
    const caption = `${story.title}\n\n${story.excerpt || ''}\n\nFull report: ${story.url}\n\n#news #informalbuff`.trim()
    const tgCaption = `<b>${escaped(story.title)}</b>\n\n${escaped(story.excerpt || '')}\n\n<a href="${story.url}">Read full report</a>`
    return { story, slides, caption, tgCaption }
  })

  try {
    await preflight(prepared.flatMap(({ story, slides }) => slides.map((url, i) => ({ url, label: `${story.slug} slide ${i + 1}` }))))
  } catch (e) {
    throw new Error(`batch asset gate: ${e.message}; no platform post was sent`)
  }

  for (const { story, slides: images, caption, tgCaption } of prepared) {

    if (DRY_RUN) {
      outcomes.push({ slug: story.slug, title: story.title, slides: images.length, dryRun: true })
      continue
    }

    const result = { slug: story.slug, title: story.title }
    let instagramStartedAt = Date.now()
    if (meta.igEnabled && !igThrottled && room > outcomes.filter((x) => x.instagram?.ok).length) {
      instagramStartedAt = Date.now()
      result.instagram = await instagramCarousel(story, images, caption)
      if (throttled(result.instagram)) igThrottled = true
    } else if (meta.igEnabled) result.instagram = { ok: false, skipped: igThrottled ? 'rate limit; stopped IG for this slot' : usage === null ? 'quota unavailable' : 'daily budget exhausted' }
    if (meta.enabled && !fbThrottled) {
      result.facebook = await facebookWithMirror(story, images, `${caption}\n\n#InformalBuff`, result.instagram, instagramStartedAt)
      if (throttled(result.facebook)) fbThrottled = true
    } else if (meta.enabled) result.facebook = { ok: false, skipped: 'rate limit; stopped Facebook for this slot' }
    if (telegram.enabled && !tgThrottled) {
      result.telegram = await telegramAlbum(story, images, tgCaption)
      if (throttled(result.telegram)) tgThrottled = true
    } else if (telegram.enabled) result.telegram = { ok: false, skipped: 'rate limit; stopped Telegram for this slot' }

    const required = [meta.igEnabled ? result.instagram : null, meta.enabled ? result.facebook : null, telegram.enabled ? result.telegram : null].filter(Boolean)
    if (required.length && required.every((x) => x.ok)) {
      await fetch(`${SITE}/api/admin/mark-pushed`, {
        method: 'POST', headers: { 'content-type': 'application/json', 'x-ingest-key': INGEST_KEY },
        body: JSON.stringify({ slugs: [story.slug] }),
      }).then((r) => { if (!r.ok) throw new Error(`mark-pushed ${r.status}`) })
    }
    outcomes.push(result)
    await sleep(2500)
  }

  if (DRY_RUN) {
    log(JSON.stringify({ dryRun: true, picked: outcomes.length, stories: outcomes }))
    return
  }

  const stories = freshMetaStories(outcomes).slice(0, 10)
  if (stories.length) {
    writeFileSync('last-bundle.json', JSON.stringify({ edition, at: new Date().toISOString(), stories: stories.map((x) => ({ slug: x.slug, title: x.title })) }))
    writeFileSync('edition-published.json', JSON.stringify({ at: new Date().toISOString(), edition, count: stories.length }))
  }
  log(JSON.stringify({ edition, instagramUsageBefore: usage, conservativeDailyCap: IG_DAILY_BUDGET, carouselSlotCount: room, results: outcomes }))
  const errors = deliveryErrors(outcomes, {
    instagram: meta.igEnabled,
    facebook: meta.enabled,
    telegram: telegram.enabled,
  })
  if (errors.length) {
    console.error(`platform deliveries failed: ${errors.map((x) => `${x.platform}/${x.slug}`).join(', ')}`)
    process.exitCode = 1
  }
}

main().catch((error) => { console.error(`dedicated push failed: ${error.message}`); process.exitCode = 1 })
