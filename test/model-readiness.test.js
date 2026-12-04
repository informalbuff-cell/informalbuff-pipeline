import test from 'node:test'
import assert from 'node:assert/strict'
import {spawnSync} from 'node:child_process'
import {readFileSync} from 'node:fs'
test('model listing, preload, wrong weights and failed startup cannot admit inference',()=>{
 const code=`import sys
sys.path.insert(0,'mac')
from model_readiness import inference_ready
ready=dict(model_ready=True,preload_in_progress=False,preload_failures={},loaded_model='/expected')
assert inference_ready(ready,'/expected')
for patch in [dict(model_ready=False),dict(preload_in_progress=True),dict(loaded_model='/wrong'),dict(preload_failures={'load':'failed'}),dict(model_ready=1)]:
 assert not inference_ready(dict(ready,**patch),'/expected')
for p in [None,{},dict(data=[{'id':'/expected'}])]:assert not inference_ready(p,'/expected')
`
 const r=spawnSync('python3',['-c',code],{encoding:'utf8'});assert.equal(r.status,0,r.stderr)
 for(const file of ['mac/local-write.py','mac/concurrency-bench.py']){const s=readFileSync(file,'utf8');assert.ok(s.includes('/health'));assert.ok(s.includes('inference_ready('));assert.equal(s.includes('/v1/models'),false)}
})
