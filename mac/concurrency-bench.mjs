// Nonpublishing driver: only the two saved sources and loopback inference are permitted.
import {registerHooks} from 'node:module'
import fs from 'node:fs'
import {performance} from 'node:perf_hooks'
registerHooks({resolve(s,c,n){return n(s==='./model-usage'?s+'.ts':s,c)}})
const root=new URL('../../',import.meta.url)
const fixtures=['idukki','nih'].map(name=>JSON.parse(fs.readFileSync(new URL(`reports/pilot-two-${name}-evidence.json`,root),'utf8'))[0])
for(const row of fixtures)if(!row.source_text || row.source_text.length>6000)throw Error('fixture source must be 1..6000 characters')
if(process.argv.includes('--validate')) {console.log(JSON.stringify(fixtures.map(x=>({slug:x.slug,sourceChars:x.source_text.length}))));process.exit(0)}
const concurrency=Number(process.argv[2]),output=process.argv[3]
if(![1,2].includes(concurrency)||!output)throw Error('expected concurrency1|2 and output path')
const base='http://127.0.0.1:18767/v1'
Object.assign(process.env,{AI_BASE_URL:base,AI_API_KEY:'local-only',AI_MODEL:new URL('local-news-bench/gemma-26b-offloaded',root).pathname,AI_FALLBACK:''})
const calls=[],original=globalThis.fetch
let active=0,peak=0
// A hard network boundary: no source fetching, DB, uploads or publication routes.
globalThis.fetch=async(url,init)=>{
 if(String(url)!==base+'/chat/completions')throw Error('benchmark blocks non-inference network')
 const request=JSON.parse(init.body),phase=request.response_format?.json_schema?.name==='complete_source_audit' || /Audit (?:the draft|EVERY assertion)/.test(request.messages?.[0]?.content||'')?'source-review':request.messages?.[1]?.content?.includes('\n\nFACTUAL_REPAIR:')?'factual-correction':'writer'
 const started=performance.now();active++;peak=Math.max(peak,active)
 try {const response=await original(url,init), data=await response.clone().json();calls.push({phase,seconds:(performance.now()-started)/1000,status:response.status,model:data.model,usage:data.usage??null,content:data.choices?.[0]?.message?.content??null,finishReason:data.choices?.[0]?.finish_reason??null});return response}finally{active--}
}
const {writeArticle}=await import(new URL('news-portal/src/lib/aiwriter.ts',root))
const {gateDraft}=await import(new URL('news-portal/src/lib/gate.ts',root))
const started=performance.now(),results=[]
function checkpoint(){fs.writeFileSync(output,JSON.stringify({concurrency,elapsedSeconds:(performance.now()-started)/1000,peakInFlight:peak,calls,results,nonpublishing:true,complete:results.length===fixtures.length},null,2))}
async function run(row){
 const begin=performance.now(),item={title:row.title,summary:'',source:'Saved source fixture',url:row.source_url,category:row.media.category,body:row.source_text}
 try {const draft=await writeArticle(item);results.push({slug:row.slug,seconds:(performance.now()-begin)/1000,draft,gate:gateDraft(draft,item,'original-illustration-fixture'),note:'No image rendered/uploaded. Gate image presence is a fixture; factual/length gates are real.'})}
 catch(error){results.push({slug:row.slug,seconds:(performance.now()-begin)/1000,error:String(error)})}
 finally{checkpoint()}
}
if(concurrency===1)for(const row of fixtures)await run(row)
else await Promise.all(fixtures.map(run))
const result={concurrency,elapsedSeconds:(performance.now()-started)/1000,peakInFlight:peak,calls,results,nonpublishing:true}
fs.writeFileSync(output,JSON.stringify(result,null,2))
console.log(JSON.stringify({concurrency,elapsedSeconds:result.elapsedSeconds,peakInFlight:peak,passed:results.filter(x=>x.gate?.pass).length}))
// A timed result with rejected drafts is not a passing throughput baseline.
if(results.length!==fixtures.length || results.some(x=>x.gate?.pass!==true))process.exitCode=2
