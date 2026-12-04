import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const workflow = readFileSync(new URL('../.github/workflows/ingest.yml', import.meta.url), 'utf8')
const guard = readFileSync(new URL('../scripts/slot-guard.sh', import.meta.url), 'utf8')
const publisher = readFileSync(new URL('../src/push-dedicated.js', import.meta.url), 'utf8')

test('live edition clears a stale reel flag before any early exit and uses fresh stories', () => {
  const start = publisher.indexOf('async function main()')
  const clear = publisher.indexOf("if (!DRY_RUN) rmSync('edition-published.json', { force: true })", start)
  assert.ok(clear > start && clear < publisher.indexOf('if (!INGEST_KEY)', start))
  assert.ok(publisher.includes('const stories = freshMetaStories(outcomes).slice(0, 10)'))
  assert.ok(publisher.includes("if (existing) return await finish(story, 'instagram', existing.id)"))
  assert.ok(publisher.includes("finish(story, 'instagram', published.id, true)"))
})

test('scheduled publishing and missed-slot guard use the four agreed IST windows', () => {
  const slots = [
    ["0 0 * * *", '05:30 morning'],
    ["0 7 * * *", '12:30 afternoon'],
    ["0 12 * * *", '17:30 evening'],
    ["0 15 * * *", '20:30 night'],
  ]

  for (const [cron, guardSlot] of slots) {
    assert.ok(workflow.includes(`- cron: '${cron}'`), `workflow schedules ${cron}`)
    assert.ok(workflow.includes(`'${cron}') EDITION=`), `workflow maps ${cron} to an edition`)
    assert.ok(workflow.includes(`github.event.schedule == '${cron}'`), `workflow gates publishing on ${cron}`)
    assert.ok(guard.includes(`"${guardSlot}"`), `slot guard checks ${guardSlot}`)
  }
})

test('slot guard waits over 50 minutes and fails closed on unknown GitHub status', () => {
  assert.ok(guard.includes('"$AGE" -gt 50'))
  assert.ok(guard.includes('GitHub run status unavailable — not dispatching'))
  assert.ok(guard.includes('dispatch accepted (delivery not yet confirmed)'))
  assert.ok(guard.includes('"$CODE" = "204"'))
})


test('hourly workflow uses guarded writing without legacy publication or photo mutations', () => {
  assert.equal(workflow.includes('/api/cron/autopublish'), false)
  assert.equal(workflow.includes('/api/admin/backfill-images'), false)
  assert.equal(workflow.includes('/api/cron/publish'), false)
  assert.equal(workflow.includes('/api/admin/rewrite'), false)
  assert.match(workflow, /name: Write stories[^\n]*\n\s+if:[^\n]*vars\.CLOUD_WRITER_ENABLED == 'true'/)
  assert.ok(workflow.includes('/api/cron/write?limit=1&perDesk=1&deskOffset=$offset'))
  assert.ok(workflow.includes('node src/check-write-result.js write.json'))
  assert.ok(workflow.includes('node src/push-dedicated.js'))
  assert.ok(workflow.includes('node src/publish-reel.js'))
})
