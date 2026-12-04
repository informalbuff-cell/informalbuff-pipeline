import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, writeFileSync, copyFileSync, readFileSync, existsSync, rmSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { spawnSync } from 'node:child_process'

function fixture(t, result = { ok: true, databaseFailures: [] }, workerExit = 0, preparation = { ok: true, modelCalls: 0, published: 0, scanned: 0, ready: 0, results: [] }, preparationExit = 0) {
  const root = mkdtempSync(resolve('state/runner-test-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  for (const dir of ['pipeline/mac', 'pipeline/state', 'news-portal', 'bin']) mkdirSync(join(root, dir), { recursive: true })
  copyFileSync('mac/runner.sh', join(root, 'pipeline/mac/runner.sh'))
  writeFileSync(join(root, 'news-portal/.env.ingest'), 'INGEST_API_KEY="test-only"\n')
  const exits = Array.isArray(workerExit) ? workerExit : Array(6).fill(workerExit)
  writeFileSync(join(root, 'pipeline/mac/local-write.py'), `import json, os, pathlib, sys
assert os.environ['INGEST_API_KEY'] == 'test-only'
assert 0 <= int(sys.argv[1]) < 13
calls = pathlib.Path(__file__).resolve().parents[2] / 'bin/curl-calls'
assert calls.read_text().splitlines() == ['https://informalbuff.vercel.app/api/cron/ingest', 'https://informalbuff.vercel.app/api/cron/prepare'], 'ingest/prepare must precede model'
called = pathlib.Path(__file__).with_name('called')
history = json.loads(called.read_text()) if called.exists() else []
i = len(history)
assert sys.argv[2] == ','.join(str(100 + n) for n in range(i)), 'prior candidates not excluded'
history.append(int(sys.argv[1]))
called.write_text(json.dumps(history))
status = ${JSON.stringify(exits)}[i]
result = {'ok':True,'modelAttempts':1,'written':1 if status == 0 else 0,'results':[{'id':100+i,'status':'published' if status == 0 else 'rejected'}]}
pathlib.Path(sys.argv[3]).write_text(json.dumps(result))
sys.exit(status)
`)
  writeFileSync(join(root, 'bin/curl'), `#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
assert args[args.index('-H') + 1] == 'x-ingest-key: test-only'
url = args[-1]
calls = pathlib.Path(__file__).with_name('curl-calls')
with calls.open('a') as log: log.write(url + '\\n')
if url.endswith('/prepare'):
    assert args[args.index('--max-time') + 1] == '150'
    if ${preparationExit}: sys.exit(${preparationExit})
    payload = json.loads(${JSON.stringify(JSON.stringify(preparation))})
else:
    assert url.endswith('/ingest')
    payload = json.loads(${JSON.stringify(JSON.stringify(result))})
pathlib.Path(args[args.index('-o') + 1]).write_text(json.dumps(payload))
`, { mode: 0o755 })
  const run = (extraEnv = {}) => spawnSync('bash', [join(root, 'pipeline/mac/runner.sh')], { env: { ...process.env, NEWS_BATCH_TARGET: '1', ...extraEnv, PATH: join(root, 'bin') + ':' + process.env.PATH }, encoding: 'utf8' })
  return { root, run, summary: () => JSON.parse(readFileSync(join(root, 'pipeline/state/mac-batch-result.json'), 'utf8')), called: () => existsSync(join(root, 'pipeline/mac/called')), attempts: () => JSON.parse(readFileSync(join(root, 'pipeline/mac/called'), 'utf8')), calls: () => readFileSync(join(root, 'bin/curl-calls'), 'utf8').trim().split('\n') }
}

test('Mac runner authenticates ingest then preparation before invoking the local worker', t => {
  const f = fixture(t)
  const r = f.run()
  assert.equal(r.status, 0, r.stderr)
  assert.ok(f.called())
  assert.equal(f.attempts().length, 1)
  assert.deepEqual(f.calls().map(url => url.split('/').pop()), ['ingest', 'prepare'])
  assert.match(readFileSync(join(f.root, 'pipeline/state/mac-runner.log'), 'utf8'), /READY count is not a publication/)
  assert.equal(existsSync(join(f.root, 'pipeline/state/mac-runner.lock')), false)
})
test('Mac runner refuses overlap without removing the existing lock', t => {
  const f = fixture(t)
  mkdirSync(join(f.root, 'pipeline/state/mac-runner.lock'))
  assert.equal(f.run().status, 1)
  assert.equal(f.called(), false)
  assert.ok(existsSync(join(f.root, 'pipeline/state/mac-runner.lock')))
})
test('Mac runner reports local worker failure', t => {
  const f = fixture(t, { ok: true }, 2)
  assert.equal(f.run().status, 2)
  assert.equal(f.attempts().length, 3)
  assert.equal(new Set(f.attempts()).size, 3)
  assert.match(readFileSync(join(f.root, 'pipeline/state/mac-runner.log'), 'utf8'), /FAILED \(exit 2\)/)
})
test('Mac runner does not write after a failed feed sweep', t => {
  const f = fixture(t, { ok: false, error: 'unauthorized' })
  assert.notEqual(f.run().status, 0)
  assert.equal(f.called(), false)
})

test('Mac runner retries gate rejection on a distinct candidate then stops on publication', t => {
  const f = fixture(t, { ok: true }, [2, 0, 0])
  assert.equal(f.run().status, 0)
  assert.equal(f.attempts().length, 2)
  assert.equal(new Set(f.attempts()).size, 2)
  assert.equal(existsSync(join(f.root, 'pipeline/state/mac-runner.lock')), false)
})
test('Mac runner aborts infrastructure failure without replay', t => {
  const f = fixture(t, { ok: true }, [1, 0, 0])
  assert.equal(f.run().status, 1)
  assert.equal(f.attempts().length, 1)
})
test('Mac runner fails closed if a worker reselects an attempted candidate', t => {
  const f = fixture(t, { ok: true }, [2, 0, 0])
  const worker = join(f.root, 'pipeline/mac/local-write.py')
  writeFileSync(worker, readFileSync(worker, 'utf8').replace("'id':100+i", "'id':100"))
  assert.notEqual(f.run().status, 0)
  assert.equal(f.attempts().length, 2)
})
test('Mac runner does not claim success from exit zero with a zero-write receipt', t => {
  const f = fixture(t)
  const worker = join(f.root, 'pipeline/mac/local-write.py')
  writeFileSync(worker, readFileSync(worker, 'utf8').replace("'written':1 if status == 0 else 0", "'written':0"))
  assert.notEqual(f.run().status, 0)
  assert.equal(f.attempts().length, 1)
})


test('Mac runner does not start a model after preparation HTTP/auth failure', t => {
  const f = fixture(t, {ok:true}, 0, {}, 22)
  assert.notEqual(f.run().status, 0)
  assert.equal(f.called(), false)
  assert.deepEqual(f.calls().map(url => url.split('/').pop()), ['ingest', 'prepare'])
  assert.match(readFileSync(join(f.root, 'pipeline/state/mac-runner.log'), 'utf8'), /Preparation HTTP request failed; writer not started/)
  assert.equal(existsSync(join(f.root, 'pipeline/state/mac-runner.lock')), false)
})

test('Mac runner fails closed on invalid or side-effecting preparation receipts', t => {
  const valid = {ok:true,modelCalls:0,published:0,scanned:0,ready:0,results:[]}
  for (const patch of [{ok:false,error:'unauthorized'},{modelCalls:1},{published:1},{scanned:4},{ready:1},{results:[{}]},{modelCalls:null}]) {
    const f = fixture(t, {ok:true}, 0, {...valid,...patch})
    assert.notEqual(f.run().status, 0)
    assert.equal(f.called(), false)
    assert.match(readFileSync(join(f.root, 'pipeline/state/mac-runner.log'), 'utf8'), /Preparation receipt invalid; writer not started/)
    assert.equal(existsSync(join(f.root, 'pipeline/state/mac-runner.lock')), false)
  }
})


function fakeClock(f, value, afterFirstWorker = false) {
  writeFileSync(join(f.root, 'bin/date'), `#!/usr/bin/env python3
import os, pathlib, sys
started = pathlib.Path(__file__).with_name('clock-started')
called = pathlib.Path(__file__).resolve().parents[1] / 'pipeline/mac/called'
if sys.argv[1:] == ['+%s']:
    if not started.exists():
        started.write_text('1')
        print(0)
    elif ${afterFirstWorker ? 'True' : 'False'} and not called.exists(): print(1)
    else: print(${value})
else: os.execv('/bin/date', ['/bin/date', *sys.argv[1:]])
`, {mode:0o755})
}

test('batch target accepts only explicit 1 or 2 and invalid values never call services', t => {
  for (const target of ['', '0','3','02','2.0','invalid']) {
    const f=fixture(t)
    assert.notEqual(f.run({NEWS_BATCH_TARGET:target}).status,0)
    assert.equal(f.called(),false)
    assert.equal(f.summary().outcome,'invalid-target')
    assert.equal(existsSync(join(f.root,'bin/curl-calls')),false)
    assert.equal(existsSync(join(f.root,'pipeline/state/mac-runner.lock')),false)
  }
})

test('target two accumulates two confirmed distinct sequential publications', t => {
  const f=fixture(t,{ok:true},[0,0,0,0,0,0])
  const r=f.run({NEWS_BATCH_TARGET:'2'})
  assert.equal(r.status,0,r.stderr)
  assert.equal(f.attempts().length,2)
  assert.equal(f.summary().target,2)
  assert.equal(f.summary().targetMet,true)
  assert.equal(f.summary().confirmedWritten,2)
  assert.equal(f.summary().modelAttempts,2)
  assert.equal(f.summary().noModelAttempts,false)
  assert.equal(f.summary().elapsedSeconds,f.summary().finishedAtEpoch-f.summary().startedAtEpoch)
  assert.equal(existsSync(join(f.root,'pipeline/state/mac-runner.lock')),false)
})

test('target two reports a partial batch after six bounded distinct attempts', t => {
  const f=fixture(t,{ok:true},[0,2,2,2,2,2])
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,2)
  assert.equal(f.attempts().length,6)
  assert.equal(f.summary().confirmedWritten,1)
  assert.equal(f.summary().outcome,'partial')
  assert.equal(f.summary().targetMet,false)
})

test('target two reports zero writes rather than success after six attempts', t => {
  const f=fixture(t,{ok:true},2)
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,2)
  assert.equal(f.attempts().length,6)
  assert.equal(f.summary().confirmedWritten,0)
  assert.equal(f.summary().outcome,'zero-write')
})

test('target two stops immediately after infrastructure failure and retains prior confirmation', t => {
  const f=fixture(t,{ok:true},[0,1,0,0,0,0])
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,1)
  assert.equal(f.attempts().length,2)
  assert.equal(f.summary().confirmedWritten,1)
  assert.equal(f.summary().unconfirmedOutcome,true)
  assert.equal(f.summary().noModelAttempts,false)
  assert.equal(f.summary().targetMet,false)
})

test('deadline does not start a full worker without 800 seconds of remaining run budget', t => {
  const f=fixture(t)
  fakeClock(f,1900)
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,2)
  assert.equal(f.called(),false)
  assert.equal(f.summary().attempts,0)
  assert.equal(f.summary().outcome,'deadline-zero')
  assert.equal(existsSync(join(f.root,'pipeline/state/mac-runner.lock')),false)
})

test('deadline preserves a confirmed partial batch without starting another generation', t => {
  const f=fixture(t)
  fakeClock(f,1900,true)
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,2)
  assert.equal(f.attempts().length,1)
  assert.equal(f.summary().confirmedWritten,1)
  assert.equal(f.summary().outcome,'deadline-partial')
})

test('hard deadline terminates only its in-flight worker and marks publication uncertain', t => {
  const f=fixture(t)
  const worker=join(f.root,'pipeline/mac/local-write.py')
  writeFileSync(worker,readFileSync(worker,'utf8').replace('status = ', 'import time; time.sleep(10)\nstatus = '))
  fakeClock(f,2640,true)
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,1)
  assert.equal(f.attempts().length,1)
  assert.equal(f.summary().outcome,'uncertain-deadline')
  assert.equal(f.summary().unconfirmedOutcome,true)
  assert.equal(existsSync(join(f.root,'pipeline/state/mac-runner.lock')),false)
})


test('batch keeps every scanned candidate excluded up to the 54-ID bound', t => {
  const f=fixture(t,{ok:true},2)
  const worker=join(f.root,'pipeline/mac/local-write.py')
  const original=readFileSync(worker,'utf8')
  const expanded=original.replace('str(100 + n) for n in range(i)', 'str(100 + n) for n in range(i*9)').replace("[{'id':100+i,'status':'published' if status == 0 else 'rejected'}]", "[{'id':100+i*9+n,'status':'rejected'} for n in range(9)]")
  assert.notEqual(expanded,original)
  writeFileSync(worker,expanded)
  assert.equal(f.run({NEWS_BATCH_TARGET:'2'}).status,2)
  assert.equal(f.attempts().length,6)
  assert.equal(f.summary().scanned,54)
  assert.equal(f.summary().outcome,'zero-write')
})


test('zero-model readiness holds are distinguished from slow generation', t => {
  const f=fixture(t,{ok:true},2)
  const worker=join(f.root,'pipeline/mac/local-write.py')
  writeFileSync(worker,readFileSync(worker,'utf8').replace("'modelAttempts':1", "'modelAttempts':0"))
  assert.equal(f.run().status,2)
  assert.equal(f.summary().modelAttempts,0)
  assert.equal(f.summary().noModelAttempts,true)
  assert.equal(f.summary().outcome,'zero-write')
})

test('invalid model-attempt telemetry stops without replay', t => {
  for (const value of ['None', 'True', '-1', '2']) {
    const f=fixture(t)
    const worker=join(f.root,'pipeline/mac/local-write.py')
    writeFileSync(worker,readFileSync(worker,'utf8').replace("'modelAttempts':1", "'modelAttempts':"+value))
    assert.notEqual(f.run().status,0)
    assert.equal(f.attempts().length,1)
    assert.equal(f.summary().unconfirmedOutcome,true)
  }
})

test('default publishes past two without a batch deadline, then stops after a full desk rotation without progress', t => {
  const f=fixture(t,{ok:true},[0,0,0,...Array(13).fill(2)])
  fakeClock(f,1900)
  const r=f.run({NEWS_BATCH_TARGET:undefined})
  assert.equal(r.status,0,r.stderr)
  assert.equal(f.summary().target,0)
  assert.equal(f.summary().confirmedWritten,3)
  assert.equal(f.summary().attempts,16)
  assert.equal(f.summary().outcome,'no-progress')
})
