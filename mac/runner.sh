#!/bin/bash
# Website-only worker; GitHub Actions remains the sole social edition owner.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PIPELINE="$ROOT/pipeline"
LOG="$PIPELINE/state/mac-runner.log"
LOCK="$PIPELINE/state/mac-runner.lock"
mkdir -p "$PIPELINE/state"
say() { printf '%s %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG"; }
# A stale lock deliberately blocks writes until an operator checks its owner.
if ! mkdir "$LOCK" 2>/dev/null; then say 'Worker already running or stale lock requires inspection'; exit 1; fi
printf '%s\n' "$$" > "$LOCK/pid"
cleanup() { status=$?; trap - EXIT; if [ "$status" -ne 0 ]; then say "FAILED (exit $status)"; fi; rm -f "$LOCK/pid" "$LOCK/sweep.json" "$LOCK/prepare.json" "$LOCK/attempt.json"; rmdir "$LOCK"; exit "$status"; }
trap cleanup EXIT
worker_pid=""
stop() { trap - INT TERM; if [ -n "$worker_pid" ]; then kill -TERM "$worker_pid" 2>/dev/null || true; wait "$worker_pid" 2>/dev/null || true; fi; exit 143; }
trap stop INT TERM
say '=== Website run started ==='
INGEST_API_KEY=$(python3 - "$ROOT/news-portal/.env.ingest" <<'PY'
import pathlib, sys
key = next(line.split('=', 1)[1].strip().strip(chr(34) + chr(39)) for line in pathlib.Path(sys.argv[1]).read_text().splitlines() if line.startswith('INGEST_API_KEY='))
assert key, 'INGEST_API_KEY missing'
print(key)
PY
)
export INGEST_API_KEY
say 'Sweeping feeds...'
curl -fsS --max-time 90 -o "$LOCK/sweep.json" -H "x-ingest-key: $INGEST_API_KEY" 'https://informalbuff.vercel.app/api/cron/ingest'
python3 - "$LOCK/sweep.json" >> "$LOG" <<'PY'
import json, sys
result = json.load(open(sys.argv[1]))
assert result.get('ok') is True and not result.get('databaseFailures'), 'Feed sweep failed'
print(json.dumps({k: result.get(k) for k in ('ok', 'fetched', 'inserted', 'failures', 'databaseFailures')}))
PY
say 'Preparing bounded source/media queue (no model calls)...'
if ! curl -fsS --max-time 150 -o "$LOCK/prepare.json" -H "x-ingest-key: $INGEST_API_KEY" 'https://informalbuff.vercel.app/api/cron/prepare'; then
  say 'Preparation HTTP request failed; writer not started'
  exit 1
fi
if ! python3 - "$LOCK/prepare.json" >> "$LOG" 2>&1 <<'PYVALIDATE'
import json, sys
result = json.load(open(sys.argv[1]))
assert result.get('ok') is True, 'Preparation failed'
assert type(result.get('modelCalls')) is int and result['modelCalls'] == 0, 'Preparation unexpectedly invoked a model'
assert type(result.get('published')) is int and result['published'] == 0, 'Preparation unexpectedly published an article'
assert type(result.get('scanned')) is int and 0 <= result['scanned'] <= 3, 'Preparation scan bound invalid'
assert type(result.get('ready')) is int and 0 <= result['ready'] <= result['scanned'], 'Preparation ready count invalid'
assert isinstance(result.get('results'), list) and len(result['results']) == result['scanned'], 'Preparation result count invalid'
print(json.dumps({k: result[k] for k in ('ok', 'scanned', 'ready', 'modelCalls', 'published')}))
PYVALIDATE
then
  say 'Preparation receipt invalid; writer not started'
  exit 1
fi
say 'Preparation complete; READY count is not a publication or throughput receipt'
# A gate rejection is not an infrastructure failure: try another candidate,
# at most three times, stopping after the first verified publication.
offset=$(( $(date -u +%H | sed 's/^0//') % 13 ))
excluded=""
for attempt in 1 2 3; do
  desk_offset=$(( (offset + attempt - 1) % 13 ))
  say "Writing with local Gemma (attempt $attempt/3, desk offset $desk_offset)..."
  python3 "$PIPELINE/mac/local-write.py" "$desk_offset" "$excluded" "$LOCK/attempt.json" >> "$LOG" 2>&1 &
  worker_pid=$!
  status=0
  wait "$worker_pid" || status=$?
  worker_pid=""
  # Startup, HTTP and uncertain infrastructure errors must not be replayed.
  if [ "$status" -ne 0 ] && [ "$status" -ne 2 ]; then exit "$status"; fi
  excluded=$(python3 - "$LOCK/attempt.json" "$excluded" "$status" <<'PY'
import json, sys
result = json.load(open(sys.argv[1]))
assert result.get('ok') is True, 'Invalid write receipt'
assert (int(result.get('written', 0)) > 0) == (sys.argv[3] == '0'), 'Worker status/receipt mismatch'
ids = [x for x in sys.argv[2].split(',') if x]
for item in result.get('results', []):
    candidate = str(item['id'])
    assert candidate.isdecimal() and int(candidate) > 0, 'Invalid candidate receipt'
    assert candidate not in ids, 'Worker reselected an attempted candidate'
    ids.append(candidate)
print(','.join(ids))
PY
)
  if [ "$status" -eq 0 ]; then say "=== Website run completed (attempt $attempt/3) ==="; exit 0; fi
  say "No article published on attempt $attempt/3; editorial/photo gates retained"
done
say 'No article published after three distinct-candidate attempts'
exit 2
