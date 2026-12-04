#!/usr/bin/env python3
"""Explicit nonpublishing A/B. Never relax guards, overlap website work or change cadence."""
import argparse, datetime, json, os, pathlib, signal, socket, subprocess, time
from model_readiness import inference_ready
ROOT=pathlib.Path(__file__).resolve().parents[2]
BENCH=ROOT/'local-news-bench'
LOCK=ROOT/'pipeline/state/mac-runner.lock'

def admission(next_run, now=None):
    now=now or datetime.datetime.now(datetime.timezone.utc)
    if next_run.tzinfo is None or (next_run-now).total_seconds()<1440:
        raise RuntimeError('requires at least24 minutes before verified next natural run')
    if LOCK.exists(): raise RuntimeError('website singleton occupied; never remove another owner lock')
    for port in (18765,18766,18767):
        with socket.socket() as sock:
            if sock.connect_ex(('127.0.0.1',port))==0: raise RuntimeError(f'worker port{port} occupied')

def stop(process):
    if process and process.poll() is None:
        os.killpg(process.pid,signal.SIGTERM)
        try:process.wait(timeout=15)
        except subprocess.TimeoutExpired:os.killpg(process.pid,signal.SIGKILL);process.wait()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--next-run',required=True);parser.add_argument('--check',action='store_true');args=parser.parse_args()
    next_run=datetime.datetime.fromisoformat(args.next_run)
    admission(next_run)
    subprocess.run(['node','--experimental-strip-types',str(ROOT/'pipeline/mac/concurrency-bench.mjs'),'--validate'],check=True,cwd=ROOT)
    if args.check:return
    # Re-admit after validation, then let the atomic mkdir arbitrate other callers.
    admission(next_run);LOCK.mkdir();(LOCK/'pid').write_text(str(os.getpid()))
    started=time.monotonic();deadline=started+1260;server=driver=None;rounds=[]
    env=os.environ.copy();env.update(HF_HOME=str(BENCH/'hf'),HF_HUB_OFFLINE='1',TMPDIR=str(BENCH/'tmp'),PYTHONDONTWRITEBYTECODE='1',BENCH_TIMEOUT='680',AI_FALLBACK='')
    env['PATH']=env.get('PATH','/usr/bin:/bin')+':/usr/sbin:/sbin'
    signal.signal(signal.SIGTERM,lambda *_:(_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        for concurrency in (1,2):
            if time.monotonic()+615>deadline:raise RuntimeError('global benchmark deadline prevents next full round')
            round_started=time.monotonic();round_deadline=min(round_started+600,deadline-15)
            output=ROOT/f'reports/concurrency-{concurrency}-20261204.json'
            with (ROOT/f'reports/concurrency-{concurrency}-20261204.log').open('a') as log:
                command=[str(BENCH/'.venv/bin/python'),'-u','guard.py','nice','-n','15',str(BENCH/'.venv/bin/python'),'-c','import mlx.core as mx; mx.set_cache_limit(512*1024**2); from mlx_vlm.server import main; main()','--host','127.0.0.1','--port','18767','--model',str(BENCH/'gemma-26b-offloaded'),'--expert-cache-gb','2','--prefill-step-size','128','--max-num-seqs',str(concurrency)]
                server=subprocess.Popen(command,cwd=BENCH,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                import urllib.request
                ready=False
                until=min(time.monotonic()+45,round_deadline)
                while time.monotonic()<until:
                    if server.poll() is not None:raise RuntimeError('guard/server startup failed; do not run next round')
                    try:
                        with urllib.request.urlopen('http://127.0.0.1:18767/health',timeout=1) as response:
                            ready=response.status==200 and inference_ready(json.load(response),str(BENCH/'gemma-26b-offloaded'))
                    except Exception:pass
                    if ready:break
                    time.sleep(1)
                if not ready:raise RuntimeError('server readiness timed out')
                driver=subprocess.Popen(['node','--experimental-strip-types',str(ROOT/'pipeline/mac/concurrency-bench.mjs'),str(concurrency),str(output)],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                while driver.poll() is None:
                    if server.poll() is not None:raise RuntimeError('guard/server exited mid-round; stop without retry')
                    if time.monotonic()>=round_deadline:raise RuntimeError('600second round deadline; stop without retry')
                    time.sleep(1)
                if driver.returncode!=0:raise RuntimeError('driver failed; stop without next round or retry')
                rounds.append({'concurrency':concurrency,'wallSeconds':time.monotonic()-round_started,'output':str(output)})
                stop(driver);driver=None;stop(server);server=None
    finally:
        stop(driver);stop(server)
        (ROOT/'reports/concurrency-ab-20261204.json').write_text(json.dumps({'rounds':rounds,'elapsedSeconds':time.monotonic()-started,'nonpublishing':True,'complete':len(rounds)==2},indent=2))
        (LOCK/'pid').unlink();LOCK.rmdir()

if __name__=='__main__':main()
