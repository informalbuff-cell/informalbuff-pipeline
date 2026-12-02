import test from 'node:test'
import assert from 'node:assert/strict'
import { mkdtempSync, mkdirSync, writeFileSync, copyFileSync, readFileSync, existsSync, rmSync } from 'node:fs'
import { resolve, join } from 'node:path'
import { spawnSync } from 'node:child_process'

function fixture(t, result = { ok: true, databaseFailures: [] }, workerExit = 0) {
  const root = mkdtempSync(resolve('state/runner-test-'))
  t.after(() => rmSync(root, { recursive: true, force: true }))
  for (const dir of ['pipeline/mac', 'pipeline/state', 'news-portal', 'bin']) mkdirSync(join(root, dir), { recursive: true })
  copyFileSync('mac/runner.sh', join(root, 'pipeline/mac/runner.sh'))
  writeFileSync(join(root, 'news-portal/.env.ingest'), 'INGEST_API_KEY="test-only"\n')
  const exits = Array.isArray(workerExit) ? workerExit : [workerExit, workerExit, workerExit]
  writeFileSync(join(root, 'pipeline/mac/local-write.py'), `import json, os, pathlib, sys
assert os.environ['INGEST_API_KEY'] == 'test-only'
assert 0 <= int(sys.argv[1]) < 13
called = pathlib.Path(__file__).with_name('called')
history = json.loads(called.read_text()) if called.exists() else []
i = len(history)
assert sys.argv[2] == ','.join(str(100 + n) for n in range(i)), 'prior candidates not excluded'
history.append(int(sys.argv[1]))
called.write_text(json.dumps(history))
status = ${JSON.stringify(exits)}[i]
result = {'ok':True,'written':1 if status == 0 else 0,'results':[{'id':100+i}]}
pathlib.Path(sys.argv[3]).write_text(json.dumps(result))
sys.exit(status)
`)
  writeFileSync(join(root, 'bin/curl'), '#!/bin/bash\nwhile [ "$1" != "-o" ]; do shift; done\nprintf \'%s\' \'' + JSON.stringify(result) + '\' > "$2"\n', { mode: 0o755 })
  const run = () => spawnSync('bash', [join(root, 'pipeline/mac/runner.sh')], { env: { ...process.env, PATH: join(root, 'bin') + ':' + process.env.PATH }, encoding: 'utf8' })
  return { root, run, called: () => existsSync(join(root, 'pipeline/mac/called')), attempts: () => JSON.parse(readFileSync(join(root, 'pipeline/mac/called'), 'utf8')) }
}

test('Mac runner sweeps then invokes only the local worker with exported credentials', t => {
  const f = fixture(t)
  const r = f.run()
  assert.equal(r.status, 0, r.stderr)
  assert.ok(f.called())
  assert.equal(f.attempts().length, 1)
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
