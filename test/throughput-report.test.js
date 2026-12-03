import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
const python = `import importlib.util, json
s=importlib.util.spec_from_file_location('report', 'mac/throughput-report.py')
m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
text='''2026-12-03 10:00:00 === Website run started ===
{"ok":true,"modelAttempts":1,"scanned":1}
2026-12-03 10:04:00 === Website run completed: confirmed 1/1 ===
{"target":1,"confirmedWritten":1,"attempts":1,"scanned":1,"outcome":"target-met","exitCode":0}
2026-12-03 11:00:00 === Website run started ===
2026-12-03 11:06:00 FAILED (exit 2)
{"target":1,"confirmedWritten":0,"attempts":3,"outcome":"zero-write","exitCode":2}
2026-12-03 12:00:00 === Website run started ===
'''
print(json.dumps(m.report(text)))
`
test('throughput evidence includes failed-run time and excludes unfinished runs and idle gaps',()=>{
 const r=spawnSync('python3',['-c',python],{encoding:'utf8'})
 assert.equal(r.status,0,r.stderr)
 const d=JSON.parse(r.stdout)
 assert.equal(d.completedRuns,2); assert.equal(d.confirmedWritten,1)
 assert.equal(d.activeSeconds,600)
 assert.equal(d.observedSecondsPerConfirmedArticle,600)
 assert.equal(d.hypotheticalContinuousSerialArticlesPerDay,144)
 assert.equal(d.runs[0].modelAttempts,1)
 assert.match(d.caveat,/not a capacity guarantee/)
})
