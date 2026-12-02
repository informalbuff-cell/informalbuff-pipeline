import test from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'

test('writer distinguishes editorial rejection or empty queue from an operational failure', () => {
  const script = fileURLToPath(new URL('../src/check-write-result.js', import.meta.url))
  for (const [body, status] of [
    ['{"ok":true,"results":[]}', 0],
    ['{"ok":true,"results":[{"status":"rejected"}]}', 0],
    ['{"ok":true,"results":[{"status":"error"}]}', 1],
    ['{"ok":false,"results":[]}', 1],
    ['', 1],
  ]) {
    assert.equal(spawnSync(process.execPath, [script, '/dev/stdin'], {input: body}).status, status)
  }
})
