import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {readFileSync} from 'node:fs'

test('nonpublishing benchmark validates saved fixtures without starting models',()=>{
 const result=spawnSync(process.execPath,['--experimental-strip-types','mac/concurrency-bench.mjs','--validate'],{encoding:'utf8'})
 assert.equal(result.status,0,result.stderr)
 const rows=JSON.parse(result.stdout)
 assert.equal(rows.length,2)
 assert.ok(rows.every(x=>x.sourceChars>0&&x.sourceChars<=6000))
})
test('benchmark refuses short windows, occupied locks and ports without inference',()=>{
 const python=`import datetime, importlib.util, unittest.mock as m, sys
sys.path.insert(0,"mac")
spec=importlib.util.spec_from_file_location('bench','mac/concurrency-bench.py');b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
now=datetime.datetime(2026,12,4,tzinfo=datetime.timezone.utc)
with m.patch.object(b,'LOCK') as lock, m.patch.object(b.socket,'socket') as socket:
 lock.exists.return_value=False; socket.return_value.__enter__.return_value.connect_ex.return_value=1
 for gap in (-1,0,1439):
  try:b.admission(now+datetime.timedelta(seconds=gap),now)
  except RuntimeError:pass
  else:raise AssertionError('short window admitted')
 b.admission(now+datetime.timedelta(seconds=1440),now)
 lock.exists.return_value=True
 try:b.admission(now+datetime.timedelta(seconds=2000),now)
 except RuntimeError:pass
 else:raise AssertionError('existing lock admitted')
 lock.exists.return_value=False;socket.return_value.__enter__.return_value.connect_ex.return_value=0
 try:b.admission(now+datetime.timedelta(seconds=2000),now)
 except RuntimeError:pass
 else:raise AssertionError('occupied worker port admitted')
 try:b.admission(datetime.datetime(2026,12,4),now)
 except RuntimeError:pass
 else:raise AssertionError('naive timestamp admitted')
`
 const result=spawnSync('python3',['-c',python],{encoding:'utf8'})
 assert.equal(result.status,0,result.stderr)
})
test('benchmark pins existing safety limits and blocks publication network paths',()=>{
 const wrapper=readFileSync('mac/concurrency-bench.py','utf8'),driver=readFileSync('mac/concurrency-bench.mjs','utf8')
 for(const text of ["BENCH_TIMEOUT='680'","round_started+600","started+1260","'--expert-cache-gb','2'","'--prefill-step-size','128'","'--max-num-seqs',str(concurrency)","'guard.py'","finally:"])assert.ok(wrapper.includes(text),text)
 assert.ok(driver.includes("if(String(url)!==base+'/chat/completions')throw Error"))
 assert.ok(driver.includes("AI_FALLBACK:''"))
 assert.equal(driver.includes('/api/cron/write'),false)
})

test('benchmark checkpoints each settled fixture and identifies targeted correction costs',()=>{const s=readFileSync('mac/concurrency-bench.mjs','utf8');assert.ok(s.includes('finally{checkpoint()}'));assert.ok(s.includes("?'factual-correction':'writer'"));assert.ok(s.includes('complete:results.length===fixtures.length'))})

test('failing editorial gates prevent moving to the concurrent round',()=>{
 const driver=readFileSync('mac/concurrency-bench.mjs','utf8')
 assert.ok(driver.includes('results.some(x=>x.gate?.pass!==true))process.exitCode=2'))
})
