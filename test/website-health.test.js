import test from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import { evaluateHealth, planAlert, inspectSite, notifyOwner, OWNER_CHAT } from '../src/website-health.js'
const now = Date.parse('2026-12-03T08:00:00Z')
const at = ago => new Date(now-ago*3_600_000).toISOString()
const good = { homepage: { code: 200, body: 'InformalBuff' }, status: { code: 200, data: { ok: true, runs: [{stage:'write',outcome:'published',detail:{written:1},at:at(1)}] } } }
test('health is based on observed durable receipts, not zero or invented successes', () => {
 assert.deepEqual(evaluateHealth(good,now).issues,[])
 const zero = structuredClone(good); zero.status.data.runs=[{stage:'write',outcome:'zero-write',detail:{written:0},at:at(0.5)}]
 assert.deepEqual(evaluateHealth(zero,now).issues,['publication_stale_or_unobserved'])
 const missing=structuredClone(good);missing.status.data.runs=[]
 assert.deepEqual(evaluateHealth(missing,now).issues,['publication_stale_or_unobserved','writer_receipts_stale_or_unobserved'])
 const stale=structuredClone(good);stale.status.data.runs[0].at=at(4)
 assert.equal(evaluateHealth(stale,now).issues.length,2)
 const auth=structuredClone(good);auth.status.code=401;assert.ok(evaluateHealth(auth,now).issues.includes('editorial_auth_failed'))
 const broken=structuredClone(good);broken.homepage.code=503;broken.status.error=true;assert.equal(evaluateHealth(broken,now).issues.length,2)
})
test('two observations, persisted claims, duplicate suppression and recovery', () => {
 const bad=evaluateHealth({...good,homepage:{code:503}},now)
 const first=planAlert(null,bad);assert.equal(first.plan.message,null)
 const second=planAlert(first.state,bad);assert.ok(second.plan.message);assert.equal(second.state.alertClaimed,true)
 assert.equal(planAlert(second.state,bad).plan.message,null)
 const recovery=planAlert(second.state,evaluateHealth(good,now));assert.match(recovery.plan.message,/recovered/)
 assert.equal(planAlert(recovery.state,evaluateHealth(good,now)).plan.message,null)
 const transient=planAlert(first.state,evaluateHealth(good,now));assert.equal(transient.plan.message,null)
 assert.throws(()=>planAlert({version:9},bad))
})
test('all network is mocked; bounded authenticated checks and owner-only sends', async () => {
 const reads=[]
 const checked=await inspectSite('https://site.test','test-key',async(url,opts)=>{reads.push([String(url),opts]);return {status:200,text:async()=>String(url).endsWith('editorial-status')?JSON.stringify(good.status.data):'InformalBuff'}})
 assert.equal(reads[0][1].headers['x-ingest-key'],undefined);assert.equal(reads[1][1].headers['x-ingest-key'],'test-key')
 assert.equal(reads[1][1].redirect,'error');assert.deepEqual(evaluateHealth(checked,now).issues,[])
 const missingKey = await inspectSite('https://site.test','',async()=>({status:401,text:async()=>''}))
 assert.ok(evaluateHealth(missingKey,now).issues.includes('editorial_auth_not_configured'))
 const large = await inspectSite('https://site.test','test',async()=>new Response('x'.repeat(1_000_001)))
 assert.equal(large.homepage.error,true)
 assert.equal(OWNER_CHAT,'1078228851')
 const id=await notifyOwner('test-token','private status',async(url,opts)=>{assert.equal(JSON.parse(opts.body).chat_id,OWNER_CHAT);return{ok:true,json:async()=>({ok:true,result:{message_id:1}})}});assert.equal(id,1)
 await assert.rejects(notifyOwner('test-token','private status',async()=>{throw Error('network with secret')}),/unconfirmed/)
})
test('workflow restores and persists before notification; no public channel or write permission', () => {
 const w=fs.readFileSync('.github/workflows/website-health.yml','utf8')
 assert.ok(w.indexOf('actions/download-artifact')<w.indexOf('node src/website-health.js plan'))
 assert.ok(w.indexOf('actions/upload-artifact')<w.indexOf('node src/website-health.js notify'))
 assert.ok(!w.includes('TELEGRAM_CHANNEL'));assert.ok(!w.includes('contents: write'));assert.ok(w.includes('17,47 * * * *'))
})
