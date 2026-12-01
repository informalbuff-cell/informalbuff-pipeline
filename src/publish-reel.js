/**
 * One command: render the day's reel, host it, publish it to Instagram.
 * Runs from the reel workflow only, so it can never block the carousel push.
 */
import { existsSync, readFileSync } from 'node:fs'
import { postVideoToFacebookPage, publishReel, sendVideoToTelegram, uploadVideoToCloudinary } from './reel.js'
import { r2Configured, uploadToR2 } from './r2.js'
import { releaseHostingConfigured, uploadReelToGitHub } from './gh-release.js'
import { humanize } from './ig-copy.js'
import { undeliveredClaimedPlatforms } from './delivery-errors.js'

const SITE = process.env.SITE_URL || 'https://informalbuff.vercel.app'

const OUT = process.env.REEL_OUT || 'reel/out/reel.mp4'
const IG_USER_ID = process.env.IG_USER_ID
const TOKEN = process.env.META_PAGE_TOKEN
const DRY_RUN = process.env.DRY_RUN !== 'false'
const INGEST_KEY = process.env.INGEST_API_KEY
const IG_DAILY_BUDGET = 40 // Keep carousel + reel API-published items below the chosen 40-item target.

if (!existsSync(OUT)) {
  console.log(`no reel at ${OUT} — nothing to publish`)
  process.exit(0)
}

// The reel workflow fires four times a day; a morning reel must not say
// "evening". Derive the label from IST so the copy always matches the hour.
const istHour = Number(
  new Intl.DateTimeFormat('en-GB', { hour: 'numeric', hour12: false, timeZone: 'Asia/Kolkata' })
    .format(new Date()),
)
const partOfDay = istHour < 11 ? 'morning' : istHour < 16 ? 'afternoon' : istHour < 21 ? 'evening' : 'night'

// Say the real number: a two-story reel that promises three is a lie at the
// exact moment someone decides whether to trust the account.
let storyCount = 3
for (const f of ['last-bundle.json', '../last-bundle.json']) {
  if (!existsSync(f)) continue
  try {
    const saved = JSON.parse(readFileSync(f, 'utf8'))
    if (Array.isArray(saved.stories) && saved.stories.length) storyCount = saved.stories.length
    break
  } catch {}
}
const countWord = ['one', 'two', 'three', 'four'][storyCount - 1] || String(storyCount)

const caption = humanize(`The ${countWord} stories worth your ${partOfDay} - in 30 seconds.

Full briefs, sources and context → informalbuff.vercel.app

#news #india #tech #business #worldnews #informalbuff`)

let edition = partOfDay
try {
  if (existsSync('edition-published.json')) edition = JSON.parse(readFileSync('edition-published.json', 'utf8')).edition || edition
} catch {}
const istDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date())
const reelSlug = `reel-${edition}-${istDate}`

// Cover: the front-page card for this edition, built from the post's own slugs.
let coverUrl = process.env.REEL_COVER_URL || null
if (!coverUrl) {
  const many = process.env.REEL_COVER_SLUGS
  const lead = process.env.REEL_COVER_SLUG
  if (many) coverUrl = `${SITE}/api/cover?slugs=${many.split(',').map(encodeURIComponent).join(',')}`
  else if (lead) coverUrl = `${SITE}/api/cover?slug=${encodeURIComponent(lead)}`
}

if (DRY_RUN) {
  console.log('dry run — would publish:', OUT)
  console.log('caption:', caption.split('\n')[0])
  console.log('cover:', coverUrl || 'none')
  process.exit(0)
}

if (!INGEST_KEY) throw new Error('INGEST_API_KEY missing; refusing untracked reel publication')

async function outbox(action, platform, extra = {}) {
  const res = await fetch(`${SITE}/api/admin/social-publication`, {
    method: 'POST',
    headers: { 'content-type': 'application/json', 'x-ingest-key': INGEST_KEY },
    body: JSON.stringify({ action, slug: reelSlug, platform, format: 'reel', ...extra }),
  })
  const data = await res.json()
  if (!res.ok || !data.ok) throw new Error(`reel outbox ${action}/${platform}: ${data.error || res.status}`)
  return data
}

async function claim(platform) {
  const result = await outbox('reserve', platform)
  if (result.reserved) return true
  console.log(`${platform}: skipping; outbox state=${result.current?.status || 'unknown'}`)
  return false
}

async function complete(platform, id) {
  await outbox('complete', platform, { remoteId: String(id) })
}

async function markFailure(platform, error, uncertain = true) {
  // A network/process error may follow a successful remote publish. Mark it
  // unknown, not retryable, so an automatic rerun cannot create a duplicate.
  await outbox('fail', platform, { uncertain, error: String(error).slice(0, 450) })
    .catch((err) => console.error(`could not record ${platform} uncertainty: ${err.message}`))
}

async function quotaUsage() {
  const res = await fetch(`https://graph.facebook.com/v21.0/${IG_USER_ID}/content_publishing_limit?fields=quota_usage,quota_total&access_token=${encodeURIComponent(TOKEN)}`)
  const data = await res.json()
  const usage = Number(data?.data?.[0]?.quota_usage)
  if (!res.ok || data.error || !Number.isFinite(usage)) throw new Error('Instagram publishing quota could not be verified')
  return usage
}

const configured = { instagram: Boolean(TOKEN && IG_USER_ID), facebook: Boolean(TOKEN && process.env.META_PAGE_ID), telegram: Boolean(process.env.TELEGRAM_BOT_TOKEN && process.env.TELEGRAM_CHANNEL) }
const claims = {}
for (const [platform, enabled] of Object.entries(configured)) {
  if (!enabled) continue
  if (platform === 'instagram') {
    try {
      const usage = await quotaUsage()
      console.log(`Instagram quota usage before reel: ${usage}/${IG_DAILY_BUDGET} conservative budget`)
      if (usage >= IG_DAILY_BUDGET) {
        console.log('Instagram reel skipped: conservative daily publishing budget reached')
        continue
      }
    } catch (error) {
      console.error(`Instagram reel fail-closed: ${error.message}`)
      continue
    }
  }
  claims[platform] = await claim(platform)
}

if (!Object.values(claims).some(Boolean)) {
  console.log('no unclaimed destinations for this reel; nothing to publish')
  process.exit(0)
}

// R2 first (no egress bill, 10GB free), Cloudinary as the fallback so a
// missing R2 configuration never stops a reel going out.
const stamp = new Date().toISOString().slice(0, 10)
const key = `reels/${stamp}-${Date.now()}.mp4`

// Free hosts first: GitHub release assets need no card and carry no egress
// bill, R2 is next, Cloudinary is the last resort because video eats credits.
let videoUrl
try {
  if (releaseHostingConfigured()) {
    videoUrl = await uploadReelToGitHub(OUT, `reel-${stamp}-${Date.now()}.mp4`)
    console.log('hosted on github release', videoUrl)
  } else if (r2Configured()) {
    videoUrl = await uploadToR2(OUT, key)
    console.log('hosted on r2', videoUrl)
  } else {
    videoUrl = await uploadVideoToCloudinary(OUT)
    console.log('hosted on cloudinary', videoUrl)
  }
} catch (error) {
  for (const [platform, claimed] of Object.entries(claims)) if (claimed) await markFailure(platform, error, false)
  throw error
}

// Each network is isolated: a Facebook or Telegram failure must not cost us
// the Instagram reel, and vice versa.
const result = { videoUrl, igReelId: null, fbVideoId: null, telegram: null }

if (claims.instagram) {
  try {
    result.igReelId = await publishReel({ igUserId: IG_USER_ID, token: TOKEN, videoUrl, caption, coverUrl, trial: false })
    await complete('instagram', result.igReelId)
    if (coverUrl) result.coverUrl = coverUrl
  } catch (err) {
    console.error(`instagram failed: ${String(err).slice(0, 160)}`)
    await markFailure('instagram', err)
  }
}

if (claims.facebook) {
  try {
    result.fbVideoId = await postVideoToFacebookPage({ pageId: process.env.META_PAGE_ID, token: TOKEN, videoUrl, description: caption })
    await complete('facebook', result.fbVideoId)
  } catch (err) {
    console.error(`facebook failed: ${String(err).slice(0, 160)}`)
    await markFailure('facebook', err)
  }
}

if (claims.telegram) {
  try {
    result.telegram = await sendVideoToTelegram({ token: process.env.TELEGRAM_BOT_TOKEN, chatId: process.env.TELEGRAM_CHANNEL, videoUrl, file: OUT, caption: `The ${countWord} stories worth your ${partOfDay} — in 30 seconds.` })
    await complete('telegram', result.telegram.messageId)
  } catch (err) {
    console.error(`telegram failed: ${String(err).slice(0, 160)}`)
    await markFailure('telegram', err)
  }
}

// Claimed destinations must all complete; a green run must not hide a partial reel delivery.
const failedDestinations = undeliveredClaimedPlatforms(claims, {
  instagram: result.igReelId,
  facebook: result.fbVideoId,
  telegram: result.telegram?.messageId,
})
if (failedDestinations.length) {
  console.error(`reel delivery failed: ${failedDestinations.join(', ')}`)
  process.exitCode = 1
}

console.log(JSON.stringify(result))
