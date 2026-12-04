#!/usr/bin/env python3
"""One bounded local Gemma write into the existing cloud article database."""
import datetime, json, os, pathlib, signal, socket, subprocess, sys, time, urllib.request
from model_readiness import inference_ready

ROOT = pathlib.Path(__file__).resolve().parents[2]
BENCH = ROOT / "local-news-bench"
SITE = ROOT / "news-portal"
offset = int(sys.argv[1]) if len(sys.argv) > 1 else 0
assert 0 <= offset < 13, "desk offset must be 0..12"
excluded = sys.argv[2] if len(sys.argv) > 2 else ""
assert not excluded or (len(excluded.split(",")) <= 54 and all(x.isdecimal() and int(x) > 0 for x in excluded.split(","))), "invalid excluded candidate IDs"
result_path = pathlib.Path(sys.argv[3]) if len(sys.argv) > 3 else BENCH / "local-write-result.json"
for port in (18765, 18766):
    with socket.socket() as s:
        assert s.connect_ex(("127.0.0.1", port)) != 0, f"port {port} already occupied"
key = next(line.split("=", 1)[1].strip().strip('"') for line in (SITE / ".env.ingest").read_text().splitlines() if line.startswith("INGEST_API_KEY="))
env = os.environ.copy()
# launchd omits sbin; the safety guard needs macOS sysctl.
env["PATH"] = env.get("PATH", "/usr/bin:/bin") + ":/usr/sbin:/sbin"
env.update(HF_HOME=str(BENCH / "hf"), HF_HUB_OFFLINE="1", TMPDIR=str(BENCH / "tmp"), PYTHONDONTWRITEBYTECODE="1", BENCH_TIMEOUT="680",
    INGEST_API_KEY=key, AI_BASE_URL="http://127.0.0.1:18765/v1", AI_API_KEY="local-only", AI_MODEL=str(BENCH / "gemma-26b-offloaded"), AI_FALLBACK="",
    NODE_OPTIONS="--require=" + str(ROOT / "pipeline/mac/neon-dns.cjs"))
jobs = []
logs = []
signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
def start(args, cwd, name):
    log = open(BENCH / name, "a")
    log.write(f"\n=== Worker attempt {datetime.datetime.now(datetime.timezone.utc).isoformat()} pid={os.getpid()} desk={offset} ===\n")
    log.flush()
    logs.append(log)
    p = subprocess.Popen(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    jobs.append(p)
    return p
def ready(url, model=False):
    deadline = time.monotonic() + 45
    while time.monotonic() < deadline:
        if any(p.poll() is not None for p in jobs): raise RuntimeError("worker exited during startup; inspect local worker logs")
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200 and (not model or inference_ready(json.load(r), env["AI_MODEL"])): return
        except Exception: time.sleep(1)
    raise RuntimeError("worker readiness timed out")
try:
    # Only retry startup: no article request has been sent yet. The replacement
    # process runs the full memory/swap guard again.
    for startup in range(2):
        model = start([str(BENCH / ".venv/bin/python"), "-u", "guard.py", "nice", "-n", "15", str(BENCH / ".venv/bin/python"), "-c",
            "import mlx.core as mx; mx.set_cache_limit(512*1024**2); from mlx_vlm.server import main; main()",
            "--host", "127.0.0.1", "--port", "18765", "--model", env["AI_MODEL"], "--expert-cache-gb", "2", "--prefill-step-size", "128"], BENCH, "local-write-model.log")
        try:
            ready("http://127.0.0.1:18765/health", model=True)
            break
        except RuntimeError:
            if startup or model.poll() is None:
                raise
            jobs.remove(model)
            print("Gemma exited before any write request; cooling down for one guarded startup retry", flush=True)
            time.sleep(12)
    start([str(SITE / "node_modules/.bin/next"), "dev", "--hostname", "127.0.0.1", "--port", "18766"], SITE, "local-write-site.log")
    # Avoid rendering the homepage/database just to check readiness.
    ready("http://127.0.0.1:18766/robots.txt")
    request = urllib.request.Request(f"http://127.0.0.1:18766/api/cron/write?limit=1&perDesk=1&deskOffset={offset}&excludeIds={excluded}", headers={"x-ingest-key": key})
    with urllib.request.urlopen(request, timeout=640) as r: result = json.load(r)
    (BENCH / "local-write-result.json").write_text(json.dumps(result, indent=2))
    if result_path != BENCH / "local-write-result.json": result_path.write_text(json.dumps(result, indent=2))
    print(json.dumps(result), flush=True)
    if not result.get("written"): sys.exit(2)
finally:
    for p in reversed(jobs):
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            try: p.wait(timeout=15)
            except subprocess.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()
    for log in logs: log.close()
