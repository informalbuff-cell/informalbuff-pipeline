import fs from 'node:fs'
import { pathToFileURL } from 'node:url'

export const OWNER_CHAT = '1078228851'
const HOUR = 3_600_000
const validAt = (value, now) => Number.isFinite(Date.parse(value)) && Date.parse(value) <= now + 60_000

/** Missing sampled receipts are unknown/stale, never evidence of zero writes. */
export function evaluateHealth({ homepage, status }, now = Date.now()) {
  const issues = []
  if (homepage.error || homepage.code !== 200 || !homepage.body?.includes('InformalBuff')) issues.push('website_unavailable_or_wrong_site')
  if (status.authConfigured === false) issues.push('editorial_auth_not_configured')
  else if (status.code === 401 || status.code === 403) issues.push('editorial_auth_failed')
  else if (status.error || status.code !== 200 || status.data?.ok !== true || !Array.isArray(status.data?.runs)) issues.push('editorial_status_unavailable')
  else {
    const writes = status.data.runs.filter(r => r.stage === 'write' && validAt(r.at, now))
    const latest = Math.max(-Infinity, ...writes.map(r => Date.parse(r.at)))
    const publications = status.data.runs.filter(r => validAt(r.at, now) &&
      ((r.stage === 'article' && r.outcome === 'published') || (r.stage === 'write' && r.outcome === 'published' && Number(r.detail?.written) > 0)))
    const publishedAt = Math.max(-Infinity, ...publications.map(r => Date.parse(r.at)))
    if (now - latest > 3 * HOUR) issues.push('writer_receipts_stale_or_unobserved')
    if (now - publishedAt > 3 * HOUR) issues.push('publication_stale_or_unobserved')
  }
  return { issues: issues.sort(), checkedAt: new Date(now).toISOString(), sample: 'up to 50 recorded events / 24h; absent history is unobserved' }
}

/** Claim notification in the artifact BEFORE sending; uncertain sends are never replayed. */
export function planAlert(previous, health) {
  if (previous && (previous.version !== 1 || typeof previous.fingerprint !== 'string' || !Number.isSafeInteger(previous.observations) || previous.observations < 0)) throw Error('Invalid health state; refusing notification')
  const fingerprint = health.issues.join('|')
  const observations = previous?.fingerprint === fingerprint ? previous.observations + 1 : 1
  let message = null
  let alertClaimed = fingerprint === previous?.fingerprint && previous?.alertClaimed === true
  if (fingerprint && observations >= 2 && !alertClaimed) {
    message = `InformalBuff website needs attention: ${health.issues.join(', ')}. Confirmed on two checks. Publication staleness may reflect editorial/source/photo holds, not infrastructure failure. No automatic publication retry was started.`
    alertClaimed = true
  } else if (!fingerprint && previous?.alertClaimed) {
    message = 'InformalBuff website health recovered: site and editorial endpoint respond, and recent durable writing/publication receipts are visible. This is not a full editorial or photo-rights audit.'
  }
  return { state: { version: 1, fingerprint, observations, alertClaimed, checkedAt: health.checkedAt }, plan: { ...health, message } }
}

export async function inspectSite(siteUrl, key, fetcher = fetch) {
  const base = new URL(siteUrl)
  if (base.protocol !== 'https:' || base.username || base.password) throw Error('HTTPS site URL required')
  const read = async (path, auth = false) => {
    try {
      const response = await fetcher(new URL(path, base), { redirect: 'error', signal: AbortSignal.timeout(20_000), headers: auth ? { 'x-ingest-key': key } : {} })
      const reader = response.body?.getReader()
      let body
      if (reader) {
        const chunks = []; let size = 0
        try {
          while (true) {
            const { done, value } = await reader.read()
            if (done) break
            size += value.byteLength
            if (size > 1_000_000) return { code: response.status, error: true }
            chunks.push(value)
          }
        } finally { await reader.cancel().catch(() => {}) }
        body = Buffer.concat(chunks).toString('utf8')
      } else body = await response.text()
      if (body.length > 1_000_000) return { code: response.status, error: true }
      let data
      if (auth) { try { data = JSON.parse(body) } catch {} }
      return { code: response.status, body: auth ? undefined : body, data }
    } catch { return { code: 0, error: true } }
  }
  return { homepage: await read('/'), status: { ...await read('/api/admin/editorial-status', true), authConfigured: Boolean(key) } }
}

export async function notifyOwner(token, message, fetcher = fetch) {
  if (!token || !message) throw Error('Notification credentials or plan missing')
  let response
  try {
    response = await fetcher(`https://api.telegram.org/bot${token}/sendMessage`, { method: 'POST', redirect: 'error', signal: AbortSignal.timeout(15_000), headers: { 'content-type': 'application/json' }, body: JSON.stringify({ chat_id: OWNER_CHAT, text: message, disable_web_page_preview: true }) })
    const data = await response.json()
    if (!response.ok || data.ok !== true || !data.result?.message_id) throw Error('No confirmed Telegram receipt')
    return data.result.message_id
  } catch { throw Error('Private health notification unconfirmed; persisted claim prevents blind resend. Check workflow and Telegram manually.') }
}

async function main() {
  const [action, dir = '.health-watch'] = process.argv.slice(2)
  const statePath = `${dir}/state.json`, planPath = `${dir}/plan.json`
  if (action === 'plan') {
    const previous = fs.existsSync(statePath) ? JSON.parse(fs.readFileSync(statePath, 'utf8')) : null
    const health = evaluateHealth(await inspectSite(process.env.SITE_URL || 'https://informalbuff.vercel.app', process.env.INGEST_API_KEY || ''))
    const { state, plan } = planAlert(previous, health)
    fs.mkdirSync(dir, { recursive: true }); fs.writeFileSync(statePath, JSON.stringify(state)); fs.writeFileSync(planPath, JSON.stringify(plan))
    console.log(JSON.stringify({ issues: plan.issues, notificationPlanned: Boolean(plan.message), checkedAt: plan.checkedAt }))
    if (process.env.GITHUB_STEP_SUMMARY) fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, `## Website health observation\n${plan.issues.length ? plan.issues.join('\n\n') : 'Recent website and durable writer/publication checks passed.'}\n\n${plan.sample}. A successful workflow means the check ran, not a full quality/uptime guarantee.\n`)
  } else if (action === 'notify') {
    if (process.env.HEALTH_STATE_PERSISTED !== 'true') throw Error('State not confirmed persisted; refusing notification')
    const plan = JSON.parse(fs.readFileSync(planPath, 'utf8'))
    if (plan.message) console.log(`Private alert confirmed: message ${await notifyOwner(process.env.TELEGRAM_BOT_TOKEN, plan.message)}`)
    else console.log('No new health notification (healthy, first observation, or previously claimed incident).')
  } else throw Error('Expected plan or notify')
}
if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) main().catch(error => { console.error(error.message); process.exitCode = 1 })
