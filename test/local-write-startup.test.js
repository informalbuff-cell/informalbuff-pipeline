import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

test('only an exited Gemma process gets one retry before publication', () => {
  const source = readFileSync(new URL('../mac/local-write.py', import.meta.url), 'utf8')
  assert.match(source, /for startup in range\(2\):[\s\S]*guard\.py[\s\S]*if startup or model\.poll\(\) is None:\s+raise[\s\S]*time\.sleep\(12\)\n    start\(/)
  assert.equal(source.match(/urlopen\(request,/g)?.length, 1)
  assert.ok(source.indexOf('time.sleep(12)') < source.indexOf('/api/cron/write?'))
})
