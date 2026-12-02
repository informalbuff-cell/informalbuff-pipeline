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
  writeFileSync(join(root, 'pipeline/mac/local-write.py'), `import os, pathlib, sys\nassert os.environ['INGEST_API_KEY'] == 'test-only'\nassert 0 <= int(sys.argv[1]) < 13\npathlib.Path(__file__).with_name('called').touch()\nsys.exit(${workerExit})\n`)
  writeFileSync(join(root, 'bin/curl'), '#!/bin/bash\nwhile [ "$1" != "-o" ]; do shift; done\nprintf \'%s\' \'' + JSON.stringify(result) + '\' > "$2"\n', { mode: 0o755 })
  const run = () => spawnSync('bash', [join(root, 'pipeline/mac/runner.sh')], { env: { ...process.env, PATH: join(root, 'bin') + ':' + process.env.PATH }, encoding: 'utf8' })
  return { root, run, called: () => existsSync(join(root, 'pipeline/mac/called')) }
}

test('Mac runner sweeps then invokes only the local worker with exported credentials', t => {
  const f = fixture(t)
  const r = f.run()
  assert.equal(r.status, 0, r.stderr)
  assert.ok(f.called())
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
  assert.match(readFileSync(join(f.root, 'pipeline/state/mac-runner.log'), 'utf8'), /FAILED \(exit 2\)/)
})
test('Mac runner does not write after a failed feed sweep', t => {
  const f = fixture(t, { ok: false, error: 'unauthorized' })
  assert.notEqual(f.run().status, 0)
  assert.equal(f.called(), false)
})
